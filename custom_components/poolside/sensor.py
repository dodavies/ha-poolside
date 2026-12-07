"""Expose latest manual results for dashboards and user-created automations."""
from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .const import DOMAIN, SIGNAL_UPDATED
from .model import reading_sort_key

DESCRIPTIONS = (
    SensorEntityDescription(key="ph", name="pH", icon="mdi:ph"),
    SensorEntityDescription(key="alkalinity", name="Total alkalinity", native_unit_of_measurement="ppm", icon="mdi:flask-outline"),
    SensorEntityDescription(key="chlorine", name="Free chlorine", native_unit_of_measurement="ppm", icon="mdi:water-outline"),
    SensorEntityDescription(key="cya", name="Stabiliser CYA", native_unit_of_measurement="ppm", icon="mdi:shield-sun-outline"),
    SensorEntityDescription(key="salt", name="Salt", native_unit_of_measurement="ppm", icon="mdi:shaker-outline"),
)


async def async_setup_entry(hass, entry, async_add_entities):
    manager = hass.data[DOMAIN]["manager"]
    async_add_entities(PoolsideSensor(manager, entry, description) for description in DESCRIPTIONS)


class PoolsideSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, manager, entry, description):
        self.manager = manager
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)}, "name": "Poolside",
            "manufacturer": "Poolside", "model": "Manual pool water log",
        }

    @property
    def _reading(self):
        rows = [r for r in self.manager.data["readings"] if r.get(self.entity_description.key) is not None]
        return max(rows, key=reading_sort_key) if rows else None

    @property
    def native_value(self):
        row = self._reading
        return row[self.entity_description.key] if row else None

    @property
    def extra_state_attributes(self):
        row = self._reading
        return {"reading_date": row["date"] if row else None, "reading_time": row.get("time") if row else None, "test_stage": row.get("stage", "routine") if row else None, "source": "Manual test", "history": "Poolside dated log"}

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self._updated))

    @callback
    def _updated(self):
        self.async_write_ha_state()
