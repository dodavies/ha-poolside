"""Run with python -m unittest discover -s tests -v (Home Assistant installed)."""
import asyncio
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.exceptions import Unauthorized
from custom_components.poolside import PoolsideStore, websocket_snapshot, websocket_mutate
from custom_components.poolside.const import DEFAULT_SETTINGS
from custom_components.poolside.model import validate_reading, validate_settings, merge_backup, recommendations, reading_sort_key
from custom_components.poolside.config_flow import PoolsideConfigFlow
from custom_components.poolside.sensor import PoolsideSensor, DESCRIPTIONS

TODAY = date(2026, 12, 7)

def reading(**kwargs):
    return validate_reading({"date": TODAY.isoformat(), "ph": 7.3, "alkalinity": 100,
                             "chlorine": 3, "cya": 30, **kwargs}, TODAY)

class ModelTests(unittest.TestCase):
    def setUp(self):
        self.settings = {**DEFAULT_SETTINGS, "targets_confirmed": True}

    def test_required_values_and_numeric_ranges(self):
        for key, value in (("ph", None), ("ph", True), ("ph", "nan"),
                           ("ph", 15), ("chlorine", -1), ("alkalinity", "inf"),
                           ("runtime", 25), ("cya", -1)):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                reading(**{key: value})

    def test_date_validation(self):
        for value in ("2026-12-08", "2026-02-30", "20261207", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reading(date=value)

    def test_test_time_and_stage_are_validated(self):
        for values in ({"time":"25:00"},{"time":"8:30"},{"time":False},{"time":"12:99"},{"stage":"unknown"}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                reading(**values)
        self.assertEqual(reading(time="08:30",stage="before")["time"],"08:30")

    def test_latest_timed_test_drives_recommendations(self):
        before=reading(time="08:00",stage="before",ph=8)
        after=reading(time="14:00",stage="after",ph=7.3)
        cards=recommendations([after,before],self.settings,TODAY)
        self.assertFalse(any(c["product"]=="ph" for c in cards))
        self.assertTrue(any(c["title"]=="pH and alkalinity are within your targets" for c in cards))

    def test_multi_reading_backup_round_trip(self):
        before=reading(time="08:00",stage="before",ph=7.8)
        after=reading(time="14:00",stage="after",ph=7.3)
        payload={"format":"poolside","version":2,"readings":[after,before]}
        rows,added=merge_backup(payload,[],TODAY,"now")
        self.assertEqual(added,2)
        self.assertEqual([r["id"] for r in rows],[before["id"],after["id"]])
        again,added=merge_backup(payload,rows,TODAY,"now")
        self.assertEqual(added,0)
        self.assertEqual(len(again),2)
        self.assertEqual([r["time"] for r in again],["08:00","14:00"])

    def test_legacy_backup_without_time_can_be_imported(self):
        legacy=reading()
        for key in ("time","stage","created_at"):
            legacy.pop(key,None)
        rows,added=merge_backup({"format":"poolside","version":1,"readings":[legacy]},[],TODAY,"now")
        self.assertEqual(added,1)
        self.assertIsNone(rows[0]["time"])
        self.assertEqual(rows[0]["id"],legacy["id"])
        rows,added=merge_backup({"format":"poolside","version":1,"readings":[legacy]},rows,TODAY,"now")
        self.assertEqual(added,0)

    def test_settings_are_validated(self):
        for values in ({"ph_min":8,"ph_max":7}, {"targets_confirmed":"false"},
                       {"liquid_label_confirmed":True}, {"pool_volume_litres":0},
                       {"unknown":1}, {"name":""}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_settings(values)

    def test_defaults_do_not_offer_treatment(self):
        cards = recommendations([reading(ph=8,alkalinity=30,chlorine=0)],DEFAULT_SETTINGS,TODAY)
        self.assertEqual(len(cards),1)
        self.assertIn("target",cards[0]["title"])
        self.assertIsNone(cards[0]["product"])

    def test_no_advice_from_stale_test(self):
        cards = recommendations([reading(date="2026-12-06")], self.settings, TODAY)
        self.assertEqual(len(cards), 1)
        self.assertIn("fresh", cards[0]["title"])

    def test_low_alkalinity_and_high_ph_not_independently_dosed(self):
        cards = recommendations([reading(ph=8,alkalinity=40)], self.settings, TODAY)
        self.assertTrue(any(c["product"]=="alkalinity" for c in cards))
        self.assertFalse(any(c["product"]=="ph" for c in cards))
        self.assertTrue(any("joint review" in c["title"] for c in cards))

    def test_no_missing_product_invented_for_low_ph(self):
        cards=recommendations([reading(ph=6.8)],self.settings,TODAY)
        self.assertTrue(any("Do not add pH Minus" in c["detail"] for c in cards))
        self.assertFalse(any(c["product"]=="ph" for c in cards))

    def test_no_dose_without_verified_strength(self):
        cards=recommendations([reading(chlorine=1)],self.settings,TODAY)
        self.assertFalse(any(c["amount"] for c in cards))
        self.assertTrue(any(c["product"]=="liquid" for c in cards))

    def test_chlorine_estimate_units(self):
        settings={**self.settings,"liquid_label_confirmed":True,"liquid_chlorine_g_per_litre":150}
        cards=recommendations([reading(chlorine=1)],settings,TODAY)
        amount=next(c["amount"] for c in cards if c["amount"])
        # 1 mg/L * 75,000 L = 75 g; at 150 g/L, this is 0.5 L.
        self.assertEqual(amount,{"litres":0.5,"target_ppm":2.0})

    def test_cya_and_ph_gate_chlorine_estimate(self):
        settings={**self.settings,"liquid_label_confirmed":True,"liquid_chlorine_g_per_litre":150}
        for row in (reading(chlorine=1,cya=None), reading(chlorine=1,ph=8)):
            cards=recommendations([row],settings,TODAY)
            self.assertFalse(any(c["product"]=="liquid" for c in cards))

    def test_recent_cya_can_come_from_prior_test(self):
        cards=recommendations([reading(date="2026-12-01"),reading(cya=None,chlorine=1)],self.settings,TODAY)
        self.assertTrue(any(c["product"]=="liquid" for c in cards))
        cards=recommendations([reading(date="2026-10-01"),reading(cya=None,chlorine=1)],self.settings,TODAY)
        self.assertFalse(any(c["product"]=="liquid" for c in cards))

    def test_high_chlorine_blocks_ph_correction(self):
        cards=recommendations([reading(chlorine=15,ph=8)],self.settings,TODAY)
        self.assertEqual(len(cards),1)
        self.assertIn("Verify",cards[0]["title"])
        self.assertFalse(any(c["product"] or c["amount"] for c in cards))

    def test_shock_never_has_an_automatic_dose(self):
        for chlorine in (0, 1, 3, 20):
            cards=recommendations([reading(chlorine=chlorine)],self.settings,TODAY)
            self.assertFalse(any(c["product"]=="shock" and c["amount"] for c in cards))

    def test_import_merge_keeps_existing_ids(self):
        existing=reading()
        rows,added=merge_backup({"format":"poolside","version":1,"readings":[existing,reading(date="2026-12-06")]},[existing],TODAY,"now")
        self.assertEqual(added,1)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[-1]["id"],existing["id"])

    def test_import_rejects_conflicts_and_duplicates(self):
        existing=reading()
        for rows in ([{**existing,"ph":7.6}],[existing,existing]):
            with self.assertRaises(ValueError):
                merge_backup({"format":"poolside","version":1,"readings":rows},[existing],TODAY,"now")
        self.assertEqual(existing["ph"],7.3)


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=TemporaryDirectory()
        self.hass=HomeAssistant(self.temp.name)
        self.hass.config.time_zone="Europe/London"
        dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/London"))
        self.entry=SimpleNamespace(data={"name":"Poolside","pool_volume_litres":75000,"electrolyser":"Desjoyaux JD Sel"},entry_id="test_pool")
        self.manager=PoolsideStore(self.hass,self.entry)
        await self.manager.load()
        self.today=dt_util.now().date().isoformat()
        self.payload={"date":self.today,"ph":7.3,"alkalinity":100,"chlorine":3,"cya":30}
        self.hass.data["poolside"]={"manager":self.manager}

    async def asyncTearDown(self):
        await self.hass.async_stop()
        self.temp.cleanup()

    async def test_store_persists_across_manager_reload(self):
        await self.manager.mutate("save",self.payload,0)
        other=PoolsideStore(self.hass,self.entry)
        await other.load()
        self.assertEqual(other.data["readings"][0]["ph"],7.3)
        self.assertEqual(other.data["revision"],1)
        self.assertTrue(Path(self.temp.name,".storage","poolside.records").exists())

    async def test_multiple_tests_per_day_and_unknown_edit(self):
        await self.manager.mutate("save",{**self.payload,"time":"08:00","stage":"before"},0)
        result=await self.manager.mutate("save",{**self.payload,"time":"14:00","stage":"after","chlorine":4},1)
        self.assertEqual(len(result["readings"]),2)
        self.assertEqual([r["stage"] for r in result["readings"]],["before","after"])
        with self.assertRaises(ValueError):
            await self.manager.mutate("save",{**self.payload,"id":"unknown"},2)

    async def test_same_minute_tests_are_distinct(self):
        await self.manager.mutate("save",{**self.payload,"time":"08:00"},0)
        result=await self.manager.mutate("save",{**self.payload,"time":"08:00"},1)
        self.assertEqual(len(result["readings"]),2)
        self.assertNotEqual(result["readings"][0]["id"],result["readings"][1]["id"])

    async def test_earlier_edit_does_not_replace_latest_sensor_reading(self):
        before=await self.manager.mutate("save",{**self.payload,"time":"08:00","stage":"before","ph":7.8},0)
        old=before["readings"][0]
        await self.manager.mutate("save",{**self.payload,"time":"14:00","stage":"after","ph":7.3},1)
        result=await self.manager.mutate("save",{**old,"notes":"Corrected earlier note"},2)
        self.assertEqual(result["readings"][-1]["stage"],"after")
        sensor=PoolsideSensor(self.manager,self.entry,DESCRIPTIONS[0])
        self.assertEqual(sensor.native_value,7.3)
        self.assertEqual(sensor.extra_state_attributes["reading_time"],"14:00")
        self.assertEqual(next(r for r in result["readings"] if r["id"]==old["id"])["created_at"],old["created_at"])

    async def test_date_only_storage_is_preserved(self):
        legacy={**reading(date=self.today),"id":"legacy"}
        for key in ("time","stage","created_at"):
            legacy.pop(key,None)
        self.manager.data["readings"]=[legacy]
        await self.manager.store.async_save(self.manager.data)
        other=PoolsideStore(self.hass,self.entry)
        await other.load()
        self.assertEqual(other.data["readings"][0],legacy)
        result=await other.mutate("save",{**self.payload,"time":"14:00","stage":"after"},0)
        self.assertEqual(len(result["readings"]),2)
        self.assertEqual(result["readings"][0]["id"],"legacy")

    async def test_edit_then_delete(self):
        result=await self.manager.mutate("save",self.payload,0)
        row=result["readings"][0]
        result=await self.manager.mutate("save",{**row,"ph":7.4},1)
        self.assertEqual(result["readings"][0]["ph"],7.4)
        result=await self.manager.mutate("delete",{"id":row["id"]},2)
        self.assertEqual(result["readings"],[])

    async def test_failed_write_does_not_change_memory(self):
        before=deepcopy(self.manager.data)
        self.manager.store.async_save=AsyncMock(side_effect=OSError("disk full"))
        with self.assertRaises(OSError):
            await self.manager.mutate("save",self.payload,0)
        self.assertEqual(self.manager.data,before)

    async def test_concurrent_edits_detect_revision_conflict(self):
        results=await asyncio.gather(self.manager.mutate("save",self.payload,0),self.manager.mutate("settings",DEFAULT_SETTINGS,0),return_exceptions=True)
        self.assertEqual(sum(isinstance(r,ValueError) for r in results),1)
        self.assertEqual(self.manager.data["revision"],1)

    async def test_import_is_all_or_nothing(self):
        before=deepcopy(self.manager.data)
        backup={"format":"poolside","version":1,"readings":[self.payload,{**self.payload,"date":"2026-01-01","ph":999}]}
        with self.assertRaises(ValueError):
            await self.manager.mutate("import",backup,0)
        self.assertEqual(self.manager.data,before)

    async def test_sensor_uses_latest_test_not_last_edit(self):
        result=await self.manager.mutate("save",self.payload,0)
        older={**self.payload,"date":(dt_util.now().date()-timedelta(days=1)).isoformat(),"ph":7.8}
        await self.manager.mutate("save",older,1)
        sensor=PoolsideSensor(self.manager,self.entry,DESCRIPTIONS[0])
        self.assertEqual(sensor.native_value,7.3)
        self.assertEqual(sensor.extra_state_attributes["reading_date"],self.today)
        self.assertIsNone(sensor.state_class)  # no misleading sample-and-hold statistics

    async def test_websocket_requires_administrator(self):
        connection=MagicMock()
        connection.user=SimpleNamespace(is_admin=False)
        for command in (websocket_snapshot,websocket_mutate):
            with self.assertRaises(Unauthorized):
                command(self.hass,connection,{"id":1})

    async def test_actual_websocket_schemas_accept_expected_messages(self):
        self.assertEqual(websocket_snapshot._ws_command,"poolside/get")
        msg=websocket_mutate._ws_schema({"id":1,"type":"poolside/mutate","operation":"save","payload":self.payload,"revision":0})
        self.assertEqual(msg["revision"],0)
        with self.assertRaises(Exception):
            websocket_mutate._ws_schema({"id":1,"type":"poolside/mutate","operation":"anything","payload":{},"revision":0})

    async def test_config_form_serializes_for_home_assistant_ui(self):
        import json
        from homeassistant.helpers.data_entry_flow import _BaseFlowManagerView
        flow=PoolsideConfigFlow()
        flow.hass=self.hass
        flow._abort_if_unique_id_configured=MagicMock()
        flow.async_set_unique_id=AsyncMock()
        result=await flow.async_step_user()
        # Exercise the exact conversion used by the HTTP config-flow endpoint.
        rendered=_BaseFlowManagerView(None)._prepare_result_json(result)
        json.dumps(rendered)
        self.assertEqual([f["name"] for f in rendered["data_schema"]],
                         ["name","pool_volume_litres","electrolyser"])

    async def test_blank_name_returns_form_error_instead_of_setup_failure(self):
        flow=PoolsideConfigFlow()
        flow.hass=self.hass
        flow._abort_if_unique_id_configured=MagicMock()
        flow.async_set_unique_id=AsyncMock()
        result=await flow.async_step_user({"name":"  ","pool_volume_litres":75000,"electrolyser":"JD Sel"})
        self.assertEqual(result["errors"],{"base":"invalid_pool"})

    async def test_actual_config_flow_form(self):
        flow=PoolsideConfigFlow()
        flow.hass=self.hass
        flow._abort_if_unique_id_configured=MagicMock()
        flow.async_set_unique_id=AsyncMock()
        result=await flow.async_step_user()
        self.assertEqual(result["step_id"],"user")
        parsed=result["data_schema"]({"name":"Poolside","pool_volume_litres":75000,"electrolyser":"JD Sel"})
        created=await flow.async_step_user(parsed)
        self.assertEqual(created["title"],"Poolside")
