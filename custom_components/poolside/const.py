"""Poolside constants."""
DOMAIN = "poolside"
VERSION = "1.1.0"
SIGNAL_UPDATED = "poolside_updated"
DEFAULT_SETTINGS = {
    "name": "Poolside", "pool_volume_litres": 75000,
    "electrolyser": "Desjoyaux JD Sel", "targets_confirmed": False,
    "ph_min": 7.2, "ph_max": 7.4, "alkalinity_min": 80.0,
    "alkalinity_max": 120.0, "chlorine_min": 2.0, "chlorine_max": 4.0,
    "liquid_chlorine_g_per_litre": None, "liquid_label_confirmed": False,
}
