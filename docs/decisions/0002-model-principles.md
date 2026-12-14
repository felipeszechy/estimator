# 0002 Model Principles

Status: Accepted, 14 December 2026

1. Model entities, not cells. Collections have no fixed limits (blocks, periods, fleets, items).
2. A rule is written once per column or entity and applies to every row.
3. References are typed and by key, never by position. No OFFSET or INDIRECT equivalents.
4. The dependency graph is static and known before calculation.
5. Units are checked when rules compile; incompatible operations are refused.
6. Errors propagate to totals and show their origin; nothing silently becomes zero.
7. Overrides are objects with value, reason, author and date, with the calculated value kept alongside.
8. Every cost lands in the Cost Fact table at one grain; every report aggregates from it.
9. Time comes from Calendar Segments: weekly, monthly, quarterly or annual, mixed, with negative pre-project periods.
10. Every user-facing word is British English.
