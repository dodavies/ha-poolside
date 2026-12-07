"""Validation and conservative pool guidance; no Home Assistant dependency."""
from datetime import date, datetime, timezone
from math import isfinite
from uuid import uuid4
from .const import DEFAULT_SETTINGS

FIELDS = {"ph": (0, 14), "alkalinity": (0, 1000), "chlorine": (0, 100),
          "cya": (0, 500), "salt": (0, 20000), "temperature": (-5, 60),
          "output": (0, 100), "runtime": (0, 24)}
PRODUCTS = {
    "alkalinity": {"name": "JD TAC Alkalinity Increaser", "url": "https://www.desjoyauxdirect.co.uk/products/tac-alkalinity-increaser"},
    "ph": {"name": "pH Minus Reducer", "url": "https://www.desjoyauxdirect.co.uk/products/ph-minus-reducer"},
    "shock": {"name": "Chlorine Shock Granules", "url": "https://www.desjoyauxdirect.co.uk/products/chlorine-shock-granules-5kg"},
}

def number(value, name, low, high):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number")
    try:
        result = float(value)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{name} must be a number") from err
    if not isfinite(result) or not low <= result <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return result


def clean_date(value, today):
    if not isinstance(value, str):
        raise ValueError("Date must be YYYY-MM-DD")
    try:
        result = date.fromisoformat(value)
    except ValueError as err:
        raise ValueError("Date must be YYYY-MM-DD") from err
    if result.isoformat() != value or result > today:
        raise ValueError("Choose a valid date, today or earlier")
    return value


def reading_sort_key(row):
    """Sort by test time, not by the time an older test was edited.

    Legacy date-only readings precede timed tests on the same date; their time
    remains explicitly unknown. Creation time breaks ties for repeat tests.
    """
    return (row["date"], row.get("time") or "", row.get("created_at") or "", row["id"])


def clean_time(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value) != 5:
        raise ValueError("Test time must be HH:MM")
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError as err:
        raise ValueError("Test time must be HH:MM") from err
    if parsed.strftime("%H:%M") != value:
        raise ValueError("Test time must be HH:MM")
    return value


def validate_reading(data, today, *, record_id=None, now=None):
    if not isinstance(data, dict):
        raise ValueError("Reading must be an object")
    record_id = record_id or str(uuid4())
    if not isinstance(record_id, str) or len(record_id) > 100:
        raise ValueError("Invalid reading ID")
    timestamp = now or datetime.now().astimezone().isoformat()
    result = {"id": record_id, "date": clean_date(data.get("date"), today),
              "time": clean_time(data.get("time")), "stage": data.get("stage", "routine")}
    if result["stage"] not in ("routine", "before", "after"):
        raise ValueError("Choose routine, before chemicals or after chemicals")
    created = data.get("created_at") or timestamp
    # Imported creation dates only break same-minute ties; never infer a test time.
    if data.get("created_at"):
        try:
            parsed = datetime.fromisoformat(created)
            if parsed.tzinfo is None:
                raise ValueError("Creation time must include a timezone")
            created = parsed.astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError) as err:
            raise ValueError("Invalid creation timestamp in backup") from err
    result["created_at"] = created
    for key, (low, high) in FIELDS.items():
        value = data.get(key)
        if key in ("ph", "alkalinity", "chlorine") and value in (None, ""):
            raise ValueError(f"{key} is required")
        result[key] = None if value in (None, "") else number(value, key, low, high)
    for key in ("notes", "treatment"):
        value = data.get(key, "")
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError(f"{key} must be text of at most 2000 characters")
        result[key] = value
    result["updated_at"] = timestamp
    return result


def validate_settings(data):
    if not isinstance(data, dict) or set(data) - set(DEFAULT_SETTINGS):
        raise ValueError("Unknown pool settings")
    result = dict(DEFAULT_SETTINGS)
    result.update(data)
    for key in ("name", "electrolyser"):
        if not isinstance(result[key], str) or not 1 <= len(result[key].strip()) <= 100:
            raise ValueError(f"{key} must contain 1–100 characters")
        result[key] = result[key].strip()
    result["pool_volume_litres"] = number(result["pool_volume_litres"], "Pool volume", 100, 10000000)
    for key in ("targets_confirmed", "liquid_label_confirmed"):
        if not isinstance(result[key], bool):
            raise ValueError(f"{key} must be true or false")
    for prefix, low, high in (("ph", 0, 14), ("alkalinity", 0, 1000), ("chlorine", 0, 100)):
        for edge in ("min", "max"):
            key = f"{prefix}_{edge}"
            result[key] = number(result[key], key, low, high)
        if result[f"{prefix}_min"] >= result[f"{prefix}_max"]:
            raise ValueError(f"{prefix}: minimum must be below maximum")
    strength = result["liquid_chlorine_g_per_litre"]
    result["liquid_chlorine_g_per_litre"] = None if strength in (None, "") else number(strength, "Available chlorine g/L", 1, 300)
    if result["liquid_label_confirmed"] and result["liquid_chlorine_g_per_litre"] is None:
        raise ValueError("Enter verified available chlorine in g/L first")
    return result


def merge_backup(payload, existing, today, now):
    """Merge by stable record ID; preserve every test on a day and old backups."""
    if not isinstance(payload, dict) or payload.get("format") != "poolside" or payload.get("version") not in (1, 2):
        raise ValueError("Not a supported Poolside backup")
    raw = payload.get("readings")
    if not isinstance(raw, list) or len(raw) > 20000:
        raise ValueError("Backup must contain at most 20,000 readings")
    merged = {r["id"]: dict(r) for r in existing}
    seen = set()
    fields = ("date", "time", "stage", *FIELDS, "notes", "treatment")
    def fingerprint(row):
        return tuple(row.get(k, "routine" if k == "stage" else None) for k in fields)
    added = 0
    for row in raw:
        clean = validate_reading(row, today, record_id=row.get("id") if isinstance(row, dict) else None, now=now)
        record_id = clean["id"]
        if record_id in seen:
            raise ValueError(f"Duplicate reading ID in backup: {record_id}")
        seen.add(record_id)
        if record_id in merged:
            if fingerprint(clean) != fingerprint(merged[record_id]):
                raise ValueError(f"Different values already exist for reading {clean['date']}; resolve the backup conflict")
        elif not row.get("id") and any(fingerprint(clean) == fingerprint(r) for r in merged.values()):
            # Backups without IDs are deduplicated by complete test content.
            continue
        else:
            merged[record_id] = clean
            added += 1
    if len(merged) > 20000:
        raise ValueError("Reading limit reached")
    return sorted(merged.values(), key=reading_sort_key), added


def recommendations(readings, settings, today):
    """Advice only: no hardware actions and no automatic shock doses."""
    cards = []
    def add(level, title, detail, product=None, amount=None):
        cards.append({"level": level, "title": title, "detail": detail,
                      "product": product, "amount": amount})
    if not readings:
        add("info", "Log your first water test", "Enter pH, total alkalinity and free chlorine to get started.")
        return cards
    latest = max(readings, key=reading_sort_key)
    if latest["date"] != today.isoformat():
        add("warning", "A fresh test is needed", "Your latest test is not from today. Retest before choosing a treatment; historic readings are for reference.")
        return cards
    if not settings["targets_confirmed"]:
        add("info", "Review your target ranges", "Open Pool settings and confirm targets with your pool supplier for this JD Sel model and stabiliser level. Shown defaults are a starting point, not a treatment instruction.")
        return cards
    ph, alk, chlorine = (latest[k] for k in ("ph", "alkalinity", "chlorine"))
    if chlorine > 10:
        add("warning", "Verify this high chlorine result before treatment", "Do not add chlorine or shock. High chlorine can interfere with some pH tests. Follow your test kit and product instructions, review JD Sel production, and obtain a reliable retest before pH or alkalinity correction. Follow label guidance for swimming re-entry.")
        return cards
    alk_low = alk < settings["alkalinity_min"]
    if alk_low:
        add("warning", "Alkalinity is below your target", "JD TAC+ raises total alkalinity. Confirm the dose on your tub, then follow its circulation and retest instructions. A gram calculation is unavailable until the product dosing instructions are verified.", "alkalinity")
    elif alk > settings["alkalinity_max"]:
        add("warning", "Alkalinity is above your target", "Do not add TAC+. Review pH and obtain a combined pH/alkalinity correction plan from your pool supplier; do not use a simple pH-only dose.")
    if ph > settings["ph_max"]:
        if alk_low:
            add("warning", "High pH and low alkalinity need joint review", "pH Minus can also lower alkalinity. Get a correction plan that considers both readings before adding it.")
        else:
            add("warning", "pH is above your target", "pH Minus lowers pH. Use the dose on your tub for your measured pH and alkalinity, then retest as directed. No gram estimate is available without the verified dosing instructions.", "ph")
    elif ph < settings["ph_min"]:
        add("warning", "pH is below your target", "Do not add pH Minus. These products do not include a dedicated pH increaser; review the correction with your supplier.")
    recent_cya = [r for r in readings if r.get("cya") is not None and 0 <= (today - date.fromisoformat(r["date"])).days <= 30]
    cya = max(recent_cya, key=reading_sort_key) if recent_cya else None
    if cya is None:
        add("info", "Record a current stabiliser / CYA test", "A CYA reading from the last 30 days is needed before chlorine treatment guidance. Confirm your chlorine targets are suitable for that CYA level.")
    if chlorine < settings["chlorine_min"]:
        detail = "Check JD Sel output, filtration runtime, flow, salt reading and controller warnings against its manual. Keep swimmers out while free chlorine is below the appropriate minimum; do not rely on the electrolyser alone for rapid correction."
        add("warning", "Free chlorine is below your target", detail)
        ph_in_range = settings["ph_min"] <= ph <= settings["ph_max"]
        if cya is not None and ph_in_range:
            amount = None
            detail = "Liquid chlorine may provide supplemental chlorine. Follow its label and account for ongoing electrolyser production; retest before any repeat dose."
            if settings["liquid_label_confirmed"] and settings["liquid_chlorine_g_per_litre"]:
                litres = (settings["chlorine_min"] - chlorine) * settings["pool_volume_litres"] / (1000 * settings["liquid_chlorine_g_per_litre"])
                amount = {"litres": round(litres, 3), "target_ppm": settings["chlorine_min"]}
                detail += " This theoretical amount only reaches your lower configured target and excludes chlorine demand, product ageing and concurrent production. It is not a guarantee of safe water."
            else:
                detail += " Quantity is unavailable until the label's available chlorine (g/L) and dosing suitability are confirmed in settings."
            add("warning", "Review a liquid chlorine top-up", detail, "liquid", amount)
    elif chlorine > settings["chlorine_max"]:
        add("warning", "Free chlorine is above your target", "Do not add liquid chlorine or shock. Review JD Sel production against its manual and retest; follow product guidance for swimming re-entry.")
    elif cya is not None:
        add("ok", "Free chlorine is within your configured range", "No additional chlorine is suggested by this reading. This is not a complete assessment of water safety.")
    if settings["ph_min"] <= ph <= settings["ph_max"] and settings["alkalinity_min"] <= alk <= settings["alkalinity_max"]:
        add("ok", "pH and alkalinity are within your targets", "No pH Minus or TAC+ addition is suggested by these readings.")
    add("info", "Shock treatment is a separate decision", "Do not shock solely because chlorine is low. Your Desjoyaux shock is stabilised and also adds CYA. Follow the container label and supplier advice for a specific treatment need.", "shock")
    return cards
