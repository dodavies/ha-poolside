# Changelog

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
