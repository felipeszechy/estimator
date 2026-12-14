# 0001 Technology Stack

Status: Accepted, 14 December 2026

## Decision

- Calculation core in Python 3.12 or later: Polars and NumPy for vectorised calculation, pint for units, Pydantic for the domain model, Lark for the rule language.
- Local API with FastAPI on 127.0.0.1, protected by a per-session token, with WebSocket updates.
- Interface in React and TypeScript (Vite), with Glide Data Grid for the grid, ECharts for charts and React Flow for traces, opened in Chrome or Edge app mode.
- One SQLite file per project (`.estimator`) plus a shared reference database; DuckDB for history analysis.
- Packaged as a single Windows executable with PyInstaller; users install nothing else.

## Consequences

The core can be tested without the interface. The interface never touches data directly; every change goes through the core, which records it in the audit trail.
