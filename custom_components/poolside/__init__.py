"""Poolside: durable manual water readings and a local Home Assistant panel."""
import asyncio
from copy import deepcopy
from pathlib import Path

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DEFAULT_SETTINGS, DOMAIN, SIGNAL_UPDATED, VERSION
from .model import PRODUCTS, merge_backup, recommendations, reading_sort_key, validate_reading, validate_settings

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]


class PoolsideStore:
    """Serialize writes, and publish changes only after a successful disk save."""

    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.store = Store(hass, 1, f"{DOMAIN}.records")
        self.lock = asyncio.Lock()
        self.data = {"settings": dict(DEFAULT_SETTINGS), "readings": [], "revision": 0}

    async def load(self):
        saved = await self.store.async_load()
        if saved is not None:
            # Never silently replace a malformed existing log with an empty one.
            if not isinstance(saved, dict) or not isinstance(saved.get("readings"), list):
                raise HomeAssistantError("Poolside storage is invalid; restore a backup")
            self.data = saved
            self.data["settings"] = validate_settings(saved["settings"])
            self.data.setdefault("revision", 0)
            self.data["readings"].sort(key=reading_sort_key)
        else:
            settings = dict(DEFAULT_SETTINGS)
            settings.update(self.entry.data)
            self.data["settings"] = validate_settings(settings)
            await self.store.async_save(self.data)

    def snapshot(self):
        result = deepcopy(self.data)
        result["today"] = dt_util.now().date().isoformat()
        result["local_time"] = dt_util.now().strftime("%H:%M")
        result["timezone"] = self.hass.config.time_zone
        result["recommendations"] = recommendations(result["readings"], result["settings"], dt_util.now().date())
        result["products"] = PRODUCTS
        result["version"] = VERSION
        return result

    async def mutate(self, operation, payload, expected_revision):
        async with self.lock:
            if expected_revision != self.data["revision"]:
                raise ValueError("The log changed in another window. Refresh before saving.")
            updated = deepcopy(self.data)
            today, now = dt_util.now().date(), dt_util.utcnow().isoformat()
            rows = updated["readings"]
            if operation == "save":
                record_id = payload.get("id")
                previous = next((r for r in rows if r["id"] == record_id), None)
                if record_id and previous is None:
                    raise ValueError("This reading no longer exists; refresh the log")
                prepared = dict(payload)
                if previous:
                    prepared["created_at"] = previous.get("created_at")
                    prepared.setdefault("time", previous.get("time"))
                elif not prepared.get("time"):
                    # An already-open older panel can still save a second test.
                    prepared["time"] = dt_util.now().strftime("%H:%M")
                row = validate_reading(prepared, today, record_id=record_id, now=now)
                if not previous and len(rows) >= 20000:
                    raise ValueError("Reading limit reached. Export a backup before archiving old records.")
                updated["readings"] = [r for r in rows if r["id"] != row["id"]] + [row]
                updated["readings"].sort(key=reading_sort_key)
            elif operation == "delete":
                if not any(r["id"] == payload.get("id") for r in rows):
                    raise ValueError("Reading not found")
                updated["readings"] = [r for r in rows if r["id"] != payload["id"]]
            elif operation == "settings":
                updated["settings"] = validate_settings(payload)
            elif operation == "import":
                updated["readings"], _ = merge_backup(payload, rows, today, now)
            else:
                raise ValueError("Unsupported operation")
            updated["revision"] += 1
            await self.store.async_save(updated)
            self.data = updated
            async_dispatcher_send(self.hass, SIGNAL_UPDATED)
            self.hass.bus.async_fire(SIGNAL_UPDATED)
            return self.snapshot()


async def async_setup(hass: HomeAssistant, config):
    """Register static assets and authenticated commands once per HA process."""
    if DOMAIN in hass.data:
        return True
    hass.data[DOMAIN] = {}
    await hass.http.async_register_static_paths([
        StaticPathConfig("/poolside_static", str(Path(__file__).parent / "frontend"), False)
    ])
    websocket_api.async_register_command(hass, websocket_snapshot)
    websocket_api.async_register_command(hass, websocket_mutate)
    return True


async def async_setup_entry(hass, entry):
    manager = PoolsideStore(hass, entry)
    await manager.load()
    hass.data[DOMAIN]["manager"] = manager
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        await panel_custom.async_register_panel(
            hass, frontend_url_path=DOMAIN, webcomponent_name="poolside-panel",
            sidebar_title="Poolside", sidebar_icon="mdi:pool",
            module_url=f"/poolside_static/poolside-panel.js?v={VERSION}", require_admin=True,
        )
    except Exception:
        await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        hass.data[DOMAIN].pop("manager", None)
        raise
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        frontend.async_remove_panel(hass, DOMAIN)
        hass.data[DOMAIN].pop("manager", None)
        return True
    return False


@websocket_api.websocket_command({"type": "poolside/get"})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_snapshot(hass, connection, msg):
    manager = hass.data.get(DOMAIN, {}).get("manager")
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Poolside is not loaded")
        return
    connection.send_result(msg["id"], manager.snapshot())


@websocket_api.websocket_command({
    "type": "poolside/mutate",
    vol.Required("operation"): vol.In(["save", "delete", "settings", "import"]),
    vol.Required("payload"): dict,
    vol.Required("revision"): vol.All(int, vol.Range(min=0)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_mutate(hass, connection, msg):
    manager = hass.data.get(DOMAIN, {}).get("manager")
    if manager is None:
        connection.send_error(msg["id"], "not_loaded", "Poolside is not loaded")
        return
    try:
        result = await manager.mutate(msg["operation"], msg["payload"], msg["revision"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_input", str(err))
        return
    connection.send_result(msg["id"], result)
