# Poolside

A local Home Assistant integration for your swimming pool's daily water tests, with an aqua dashboard, dated history and cautious treatment guidance. Built for manual entry; no subscription or external database.

I should point out this was mostly written by CODEX

## Install through Marketplace

Requires Home Assistant **2026.12.0 or later** and an administrator account.

1. Open **Settings → Marketplace → Add from link**.
2. Enter **https://github.com/dodavies/ha-poolside** and install Poolside as an integration. A GitHub connection may be required for custom repositories.
3. Follow Home Assistant's reload/restart prompt if one is shown.
4. Open **Settings → Devices & services → Add integration**, search for **Poolside**, and complete setup.
5. Open **Poolside** in the sidebar. The initial estimate is **75,000 litres**, with **Desjoyaux JD Sel** as the electrolyser model. You can change these values.

For an older HACS interface, use **HACS → menu → Custom repositories**, add the same URL with category **Integration**, then download and complete steps 3–5. This package's minimum Home Assistant version still applies.

Manual fallback: copy `custom_components/poolside` into `/config/custom_components/poolside`, restart Home Assistant, then add the integration from Devices & services. No `configuration.yaml` changes or separate dashboard resources are needed.

## Everyday use

The dashboard tagline is **Pool Management by the Don** named after one of my dogs Donny the Minature Poodle.

- Enter **pH**, **total alkalinity (ppm)** and **free chlorine (ppm)**. Free chlorine is different from total chlorine.
- Optionally record stabiliser/CYA, salt (ppm), temperature, JD Sel output percentage and daily filtration runtime.
- Add notes and record the product, amount and time of any treatment.
- Save as many tests per day as needed. Set the **Test time** and choose **Before chemicals**, **After chemicals** or **Routine test**. Use **Edit** in the log to correct a test, its date, time or label. Backdating is supported; future dates are rejected. Tests are ordered by their test date/time, so editing an earlier test does not replace a later result. Times use the Home Assistant timezone. Existing date-only records keep their values and show **Time not recorded**; add the real time by editing the record if you know it.
- Switch between **Week**, **Month** and **Year**, then use Previous/Next to browse history. Week shows seven days ending on its selected date; Month and Year use calendar periods. All three measurements have separate numeric scales and plot each timed test, including several tests on the same day. Missing test days are gaps, not invented values. Legacy tests with no recorded time are plotted at the beginning of their date as an explicitly unknown-time entry.
- Use **Backup** to download a JSON copy of all readings and settings, or **Export CSV** for a spreadsheet. Exports include all records, not just the selected period.
- **Import backup** validates the entire file, merges records by their stable IDs, skips matching existing readings and rejects different values for the same record without changing anything. It does not overwrite your current settings; use the exported settings as a reference if restoring to another system. Limit: 10 MB per import and 20,000 records total.

Records live in Home Assistant's `.storage/poolside.records`. They survive restarts and are independent of Recorder purging. Include your configuration directory in Home Assistant backups. Removing the integration retains this log so it can be recovered by adding Poolside again. Do not manually edit `.storage` while Home Assistant is running.

## Treatment guidance

**This is a logging and guidance tool, not an automatic dosing controller or a swimming-safety certification.** It never switches the pump, controls JD Sel output or adds chemicals. JD Sel readings/settings are entered manually; no direct JD Sel hardware connection is included.

In **Pool settings**, review the target ranges with your pool supplier for the exact electrolyser, pool and current stabiliser/CYA level. Defaults are provisional and suggestions remain disabled until you confirm your targets. Revisit your chlorine targets when CYA changes. In-date product labels and the test kit instructions take priority.

Once targets are confirmed, guidance considers today's test:

| Situation | Guidance |
| --- | --- |
| Low total alkalinity | Review JD TAC+ Alkalinity Increaser; no gram estimate without verified label dosing data. |
| High pH | Review pH Minus, accounting for alkalinity; no gram estimate without verified label dosing data. |
| High pH and low alkalinity | Request a combined correction plan rather than independent chemical instructions. |
| Low pH or high alkalinity | Explain the issue and suggest supplier review; do not force a product recommendation. |
| Low free chlorine | Review JD Sel output, filtration runtime, flow, salt and warnings. Consider a label-approved liquid chlorine top-up only with suitable pH and a CYA reading in the past 30 days. |
| High free chlorine | No chlorine addition suggested; review production and label re-entry guidance. |
| Old test or unconfirmed targets | Request a fresh test or target review, without chemical instructions. |
| Free chlorine above 10 ppm | Request reliable retesting before further treatment; some pH tests are affected by high chlorine. |

The chlorine shock product is **stabilised** and intended for **occasional treatment**. Poolside does not recommend shock solely from low free chlorine and does not calculate a shock dose.

Optional liquid chlorine estimates require the label's verified **available chlorine in grams per litre (g/L)** and your confirmation that the label permits this use. Do not type a percentage into the g/L field. The calculation estimates only the amount needed to reach the lower configured chlorine target:

`litres of product = (target ppm − measured ppm) × pool volume in litres ÷ (1000 × available chlorine g/L)`

It excludes chlorine demand, product ageing and simultaneous electrolyser production. Retest before repeating treatment. Never mix chemicals, especially chlorine and pH Minus; follow each product's application, circulation and re-entry instructions.

Product references:

- [JD TAC Alkalinity Increaser](https://www.desjoyauxdirect.co.uk/products/tac-alkalinity-increaser)
- [pH Minus Reducer](https://www.desjoyauxdirect.co.uk/products/ph-minus-reducer)
- [Chlorine Shock Granules](https://www.desjoyauxdirect.co.uk/products/chlorine-shock-granules-5kg)
- [CDC: home pool treatment and testing](https://www.cdc.gov/healthy-swimming/about/home-pool-and-hot-tub-water-treatment-and-testing.html/)
- [CDC: chemical handling](https://www.cdc.gov/healthy-swimming/media/pdfs/Pool-Chemical-Safety-USE-poster-p.pdf)

## Entities and access

Five sensors expose the latest manually recorded pH, total alkalinity, free chlorine, CYA and salt, each with `reading_date`, `reading_time` and `test_stage` attributes. Latest means the most recent test date/time, not the most recently edited record. CYA and salt use the latest day on which that measurement was actually entered. Check this date in any automation you create: these are tests, not continuously live measurements. Entity IDs depend on your registry; the default names begin with `sensor.poolside_`.

These sensors intentionally do not produce long-term averaged measurement statistics from held manual values. Exact daily history is stored and graphed by Poolside itself. The sidebar and its read/write API are administrator-only; normal Home Assistant entity permissions apply to the sensors. No API tokens are embedded in the frontend. The panel uses the current Home Assistant login, serves its scripts locally and includes no remote scripts, fonts or analytics.

## Development and validation

The frontend is a dependency-free web component served by the integration. No JavaScript build step is required. Python runtime dependencies come from Home Assistant.

```sh
python -m pip install uv
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python 'homeassistant==2026.12.0' 'home-assistant-frontend==20261125.4'
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python tests/lifecycle.py
node --check custom_components/poolside/frontend/poolside-panel.js
```

Tests cover validation, date/time handling, multiple daily tests, legacy data and backup compatibility, safety gates, dose-unit calculations, backup conflicts, all-or-nothing writes, disk persistence, concurrency, entity values, administrator checks and actual Home Assistant config-flow/WebSocket schemas. An isolated Home Assistant 2026.12.0 lifecycle check also verifies setup, sidebar registration, all five sensors, two tests on a single day, latest-reading updates and unload/reload persistence. Browser QA uses disposable example readings, not your live pool data.

## Troubleshooting

- **Poolside does not appear in Add integration:** verify `custom_components/poolside/manifest.json` exists, then restart Home Assistant and refresh the browser.
- **Sidebar missing:** ensure the integration is loaded and you are signed in as an administrator. Check Settings → System → Logs for Poolside errors.
- **Another-window conflict:** a saved version changed after you began editing. Copy any unsaved text, cancel the entry and reopen it from the refreshed log before saving again.
- **No amount suggested:** target confirmation, a current test, recent CYA, appropriate pH and verified product data are required. Missing label data is not inferred from a product name.
- **Output displayed in amps rather than percent:** leave the optional output % field empty and record the controller setting in Notes.

Poolside is an independent custom integration, not affiliated with Desjoyaux or Home Assistant.
