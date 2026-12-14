# 0005. Equipment schedule, utilisation, manning from equipment hours and file format 3

Status: proposed, for review.

## Context

The reference spreadsheets carry an Equipment Schedule, a Manning Schedule, a Diesel Schedule, ancillary and support equipment, detailed plant costs, shift losses, drill strings, pre-split, miscellaneous work, dayworks tables, a responsibility matrix and notes. The initial product covered load and haul, drill and blast, labour, indirects and establishment only.

## Decisions

| # | Decision | Why | Alternative |
|---|---|---|---|
| 1 | Every "something by period" table (equipment, fleet, pattern, labour, support, miscellaneous) is generated from its items and the calendar, and rows are added up into it through references filled in from other rows | Nothing can be left out of a schedule; one rule serves every row | Schedules built by reports after the calculation |
| 2 | The rule language gains running totals, running maximum and previous value by group, in period order | Units on site, mobilisations and cumulative diesel need the previous period, as the spreadsheets do | Special code for each schedule |
| 3 | Units on site stay until the end of the project unless the equipment model says to demobilise when not required | The usual tender assumption; it can be changed per model | Always following the hours |
| 4 | Ownership is charged per hour worked or per machine on site per month, chosen per model; hours below a minimum are charged at the ownership rate | Both appear in the reference models | One method only |
| 5 | Maintenance is split into minor repairs, major repairs, attachments and oil; wear parts and tyres depend on weathering; support work uses a weathering chosen per model | Matches the plant sheets and makes the rock type count | One maintenance rate |
| 6 | Operators and maintainers by period follow equipment hours; their cost stays in the equipment rate and only rounding up to whole people is charged again | No labour is counted twice; the Manning Schedule shows everyone on site | Charging all manning separately and excluding labour from equipment rates |
| 7 | Ancillary equipment is charged per loader hour on each block; support equipment and miscellaneous work are their own costs with their own Schedule of Rates sources | Each cost has one home and can be recovered once | Spreading them as an indirect percentage |
| 8 | Some inputs (allowances, leave, maintenance parts, accessories, pre-split) count a blank as zero; every other blank input is still an error | These are often genuinely nil; decision 0004/7 still holds for the rest | Requiring a zero to be typed |
| 9 | File format 3: the old maintenance rate becomes the minor repairs rate and the old tyre rate applies to every weathering, so every block cost is unchanged; the audit trail records the upgrade | Old projects open and give the same answer | Asking the user to re-enter rates |
| 10 | References typed into the grid must name an existing row, and rebuild the model; references filled in from other rows cannot be typed | A typing error can never silently drop a cost | Accepting any text |
| 11 | Haulage simulation results update the blocks only after a preview listing every change, unmatched rows and blocks without a result | No silent guessing when names differ between tools | Importing without a preview |
| 12 | Schedules read the current model; an export writes values, not formulas | A schedule can never disagree with the estimate | Exporting live formulas |
