"""Optional full integration lifecycle check; install the matching HA frontend first."""
import asyncio
import logging
from pathlib import Path
import shutil
from types import MappingProxyType
from tempfile import TemporaryDirectory
from homeassistant import bootstrap, config_entries, loader
from homeassistant.core import HomeAssistant

logging.basicConfig(level=logging.WARNING)
ROOT=Path(__file__).resolve().parents[1]
TEMP=TemporaryDirectory(prefix='poolside-test-')
CONFIG=Path(TEMP.name)
shutil.copytree(ROOT/'custom_components',CONFIG/'custom_components',dirs_exist_ok=True)

async def main():
    hass=HomeAssistant(str(CONFIG))
    try:
        loader.async_setup(hass)
        result=await bootstrap.async_from_config_dict({
            'homeassistant':{'name':'Poolside Test','latitude':0,'longitude':0,'elevation':0,'unit_system':'metric','time_zone':'Europe/London','country':'GB'},
            'http':{'server_host':'127.0.0.1','server_port':8766},
            'frontend':{},'config':{},
        },hass)
        assert result is not None,'bootstrap failed'
        # Test the actual browser-facing flow, not just direct config-entry setup.
        import json
        from homeassistant.helpers.data_entry_flow import _BaseFlowManagerView
        form=await hass.config_entries.flow.async_init('poolside',context={'source':'user'})
        assert form['type']=='form', form
        json.dumps(_BaseFlowManagerView(hass.config_entries.flow)._prepare_result_json(form))
        created=await hass.config_entries.flow.async_configure(form['flow_id'],{
            'name':'Poolside','pool_volume_litres':75000,'electrolyser':'Desjoyaux JD Sel'})
        assert created['type']=='create_entry', created
        entry=created['result']
        assert entry.state == config_entries.ConfigEntryState.LOADED, f"Integration setup failed: {entry.state}"
        await hass.async_block_till_done()
        from homeassistant.components.frontend import DATA_PANELS
        assert 'poolside' in hass.data[DATA_PANELS], 'Sidebar panel missing'
        entities=hass.states.async_entity_ids('sensor')
        assert len([e for e in entities if 'poolside' in e])==5,entities
        print('PASS: actual HA 2026.12.0 loads the integration, registers sidebar and five sensors')
        manager=hass.data['poolside']['manager']
        from homeassistant.util import dt as dt_util
        await manager.mutate('save',{'date':dt_util.now().date().isoformat(),'ph':7.3,'alkalinity':100,'chlorine':3,'time':'08:00','stage':'before'},0)
        await hass.async_block_till_done()
        assert hass.states.get('sensor.poolside_ph').state=='7.3',hass.states.get('sensor.poolside_ph')
        print('PASS: saving a reading updates live sensor state')
        await manager.mutate('save',{'date':dt_util.now().date().isoformat(),'ph':7.4,'alkalinity':100,'chlorine':4,'time':'14:00','stage':'after'},1)
        await hass.async_block_till_done()
        assert hass.states.get('sensor.poolside_ph').state=='7.4'
        assert len(manager.data['readings'])==2
        print('PASS: two tests on the same day are preserved and the later test updates sensors')
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert 'poolside' not in hass.data[DATA_PANELS]
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert [r['ph'] for r in hass.data['poolside']['manager'].data['readings']]==[7.3,7.4]
        print('PASS: unload/reload removes and restores panel, preserves readings')
    finally:
        await hass.async_stop()
        TEMP.cleanup()

asyncio.run(main())
