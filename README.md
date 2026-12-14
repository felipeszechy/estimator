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

## Running it

From the repository root, for development:

```
pip install -e "core[dev]"
cd ui && npm ci && npm run build && cd ..
estimator            # opens Estimator in Edge or Chrome app mode
```

`npm run dev` in `ui/` serves the interface with live reload; start the core with `estimator --no-browser --port 8765` and open the address it prints, replacing the port with Vite's.

The Windows executable is built by the **Windows executable** workflow (`core/packaging/estimator.spec`) and attached to each run as `Estimator-windows.zip`. See the [User Guide](docs/user-guide.md).

## Checks that run on every change

`ruff check core tools`, `pytest core/tests` (engine, never-stale guarantee with randomised edits, golden reference, pricing, checks, project file, API, sensitivity, performance), `python tools/check_spelling.py` and `npm run build` (type check).

## Status

Initial product, version 0.1.0: every module of the plan is in place for review. Decisions taken while building it are in `docs/decisions/0004-initial-product.md`.
