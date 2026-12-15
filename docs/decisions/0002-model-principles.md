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
11. The model is never stale. Any change to an input, a reference, an override, a parameter or a reference table updates everything that depends on it before any value is shown, exported or issued, exactly as a spreadsheet in automatic mode. Reads recalculate pending changes first; the interface shows a value only once it is current; tests prove after random edits that incremental results equal a full recalculation; and the Check before Issue repeats that proof on the whole project.

## Quality attributes

Every module, screen and rule is judged against these, and each has a check in CI or in the application:

| Attribute | How it is enforced |
|---|---|
| Modular | Each domain module (Material, Equipment, Drill and Blast, Labour, Other Costs, Pricing) is a separate package with its own rules and tests; modules talk only through typed interfaces |
| Structured | Entities and fields come from the domain catalogue; nothing is defined outside it |
| Scalable | No fixed collection sizes; calculation is vectorised; performance tests run on a large synthetic project |
| Efficient | Static dependency graph with incremental recalculation; a recalculation time budget is tested |
| Modern and attractive | One design system (tokens, components, icons); every screen built from it |
| Navigable | Every value links to its trace, its source and the screens that use it |
| Auditable | Every change, override and import is recorded with author, time and reason |
| Responsive | Screens are tested at desktop and narrow widths |
| Checked | Checks are rules with severity; blocking checks stop an issue; CI checks units, spelling and tests |
