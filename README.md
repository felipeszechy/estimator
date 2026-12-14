# Estimator

Offline Windows desktop application for open-pit mining estimates: load and haul, drill and blast, special works and dayworks. It replaces spreadsheet models with a typed domain model, a rule engine with unit checks, full audit trail, version comparison and sensitivity analysis.

All user-facing text is in British English (see `docs/domain/glossary_en_GB.csv` and `docs/domain/spelling_en_GB.csv`).

## Repository layout

| Folder | Contents |
|---|---|
| `core/` | Python 3.12 calculation core: domain model, rule engine, SQLite storage, local API |
| `ui/` | React and TypeScript interface, served locally and opened in Chrome or Edge app mode |
| `rules/` | Named calculation rules; `rules/legacy/` maps the reference spreadsheet's rules to the catalogue |
| `docs/domain/` | Domain catalogue (entities and fields), glossary and spelling list |
| `docs/decisions/` | Decision log, one record per decision |
| `tools/` | Developer tools, including the British English spelling check |

## Data policy

Real project files (`.xlsb`, `.xlsx`, `.estimator`, client schedules, quotes) never enter this repository. Golden tests read reference workbooks from a local folder outside the repository, set by the `ESTIMATOR_REFERENCE_DIR` environment variable.

## Status

Phase 0, Foundation: domain catalogue, rule inventory, glossary and prototypes under review.
