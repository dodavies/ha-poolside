"""Set up one Poolside log from the Home Assistant UI."""
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant import config_entries
from .const import DOMAIN
from .model import validate_settings


class PoolsideConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            try:
                checked = validate_settings(user_input)
            except ValueError:
                errors["base"] = "invalid_pool"
            else:
                data = {key: checked[key] for key in ("name", "pool_volume_litres", "electrolyser")}
                return self.async_create_entry(title=data["name"], data=data)
        return self.async_show_form(step_id="user", errors=errors, data_schema=vol.Schema({
            vol.Required("name", default="Poolside"): str,
            vol.Required("pool_volume_litres", default=75000): vol.All(vol.Coerce(float), vol.Range(min=100, max=10000000)),
            vol.Required("electrolyser", default="Desjoyaux JD Sel"): str,
        }))
