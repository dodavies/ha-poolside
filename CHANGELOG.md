# Changelog

## 1.1.0

- Support multiple tests per day, with test time and Before chemicals / After chemicals / Routine labels.
- Plot every test and choose latest sensor values and treatment guidance by test date/time.
- Preserve date-only records with an explicit unknown time; allow adding a time when editing.
- Export times and labels in CSV and version 2 JSON backups; keep importing version 1 backups.
- Merge backups by record ID so multiple tests on a day are never collapsed.
- Change the dashboard tagline to "Pool Management by the Don".

## 1.0.1

- Fix an HTTP 500 when opening the setup form: move text cleanup out of the browser-facing schema.
- Validate blank pool/model names during submission and show a form error.
- Add regression coverage for Home Assistant's actual HTTP form serialization and end-to-end config flow.

## 1.0.0

- Add a Poolside sidebar panel with daily manual pH, total alkalinity and free chlorine tests.
- Keep exact dated records independently of Home Assistant Recorder retention.
- Add weekly, monthly and yearly charts, backdating, editing and treatment notes.
- Add optional salt, CYA, temperature, electrolyser output and filtration runtime records.
- Add configurable, explicitly confirmed targets and conservative treatment suggestions.
- Add optional verified-strength liquid chlorine estimates; no automatic shock, pH Minus or TAC+ doses.
- Add JSON backup/merge import, CSV export and five Home Assistant sensors.
- Package for Marketplace / HACS installation.
