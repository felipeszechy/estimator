# 0006. Method corrections from the reference comparison and file format 4

Status: proposed, for review.

## Context

The equipment rates, drill string, pre-split, miscellaneous work, markups, dayworks and equipment schedule were compared cell by cell with the reference tender model. The maintenance rate and the model cost less labour match on 74 of 75 equipment rows; the remaining row is a spreadsheet error (correction C11). Ownership in the reference model is typed, so it could only be checked for method. The differences below were taken into the rules.

## Decisions

| # | Decision | Why | Alternative |
|---|---|---|---|
| 1 | The monthly interest rate is the effective rate, (1 + annual rate)^(1/12) - 1, in the ownership annuity | The reference model does this and it is the correct conversion; the residual value correction C1 is kept | Annual rate divided by 12 |
| 2 | Depreciation period comes from the hours left to the final meter reading when both readings are given, else from the months typed | A used machine is depreciated over its remaining life | Months only |
| 3 | A markup set chooses its margin basis: "On Cost" multiplies cost by (1 + margin), "On Sell" divides by (1 - margin). New projects use "On Cost", as the reference model does; projects saved before format 4 keep "On Sell", so their price is unchanged | Both conventions are used in tenders | One basis only |
| 4 | Drill string components carry a life and a resharpening cost for each weathering; patterns and pre-split choose the cost from their own weathering | Bit and rod life differ strongly between oxide and fresh rock | One life for every rock |
| 5 | Pre-split hole length is (bench height + subdrill) / sin(hole angle) | Pre-split holes are often inclined; the reference model uses the angle | Vertical holes only |
| 6 | A block may add other cycle time (queueing, dump delays, as given by a haulage simulation) to the truck cycle | Explains the extra 0.5 minute seen in some reference blocks without changing the travel times | Folding it into spot time |
| 7 | Miscellaneous work has a productivity per activity and a number of units per piece of equipment in the team | Matches how the reference model prices clearing and other team work | Productivity per piece of equipment |
| 8 | Operator and maintainer cost is zero when no role is chosen, instead of an error | Support equipment such as lighting plants has no operator | Requiring a dummy role |
| 9 | Units on site are a calculated result; a fixed number of units, as typed in the reference schedule, is an override on that cell with a reason, so it is visible on the audit trail | One mechanism for every exception | A separate input column |
| 10 | The dayworks factor stays at 1.00 until it is confirmed; the reference model uses 1.64 on full cost | Not a method question; it is a commercial choice per client | Copying 1.64 |
| 11 | Separate fixed, variable and establishment margins are optional on the markup set (December 2026); blank ones use the general margin, so older projects price as before | Matches the reference model's VarMarkUp, FixMarkUp and establishment markup | One margin only |
| 12 | File format 4: margin basis "On Sell" for old projects, one drill string life becomes the life for every weathering, and old miscellaneous productivities per equipment become units per equipment with an activity productivity of 1, so the hours are unchanged. The only change in an old project's total comes from the effective interest rate, which the audit trail records | Old projects open with a known, explained difference | Keeping the nominal rate for old projects |
| 13 | The Mine Plan shows blocks (physical) and the schedule (time) in one table, filtered and grouped by block attribute, with the time-based results by period beside them; scheduled volume is typed there directly | Some costs follow the blocks and others follow time; reading them together, without the split between the Input and Schedule sheets of the spreadsheets, is how an estimator checks a plan | Separate Block and Block Quantity tables only |
| 14 | Each fleet has a rounding threshold for trucks per block: a truck is added only when the fraction is above it; blank or 0 rounds every fraction up, as before | The reference model uses a threshold (0.3 from version 4 on); with the default nothing changes in existing projects | Always rounding up |
| 15 | Passes per truck (C9) are a whole number: of the passes that keep every bucket full within the truck limit and one pass more, the count that loads more bank volume per minute of spotting and loading; trucks required (C10) keep both the loader and truck efficiencies. Chosen by Felipe on 16 December 2026 | The first C9 always rounded up, charging a whole pass for a sliver of bucket and raising loader hours by 2 to 19 percent on the twelve reference models; the spreadsheets use fractional passes | Fractional passes as in the spreadsheets; always rounding up |
| 16 | A block with nothing blasted (free dig) needs no blast pattern: its drilling and blasting quantities and costs are 0 | Mineral sands and other free-dig projects have no pattern, and every result was an error | Requiring a dummy pattern |
| 17 | Each block can give its own truck fuel burn (for example from a haulage simulation), charged on the block's truck hours; blank uses the truck model's | The reference model takes truck fuel per block from its haul-time columns (FBR by truck slot); on the Atlas model this alone was 333,000 of diesel | One fuel burn per truck model |
| 18 | A model can cap its units on site, and a third demobilisation setting keeps machines while any later period needs them, then sends them away | This is how the reference model sizes and releases its fleet (cumulative mobilised less demobilised, with a typed cap); without it the Atlas mobilisation was 108,000 lower | Only "End of Project" and "When Not Required" |

## Checks against the reference model

- Equipment rates: maintenance and cost less labour equal on 74 of 75 rows.
- Utilisation, standard month hours (with two 12 hour shifts), diesel (hours times fuel burn) and units required (hours / (monthly hours times months)) follow the same method.
- Drilling cost: redrill adds machine time only, and the string (and drilling labour per metre) is per metre of hole, as in the reference model (changed December 2026; the demonstration total fell by about AUD 27,000).
- Blasting and pre-split crew labour is carried in manning, not in the cost per hole, so it is counted once.

## Second comparison (December 2026, Mungari v08)

- Haul increments, offsite compounding (overhead, then insurance, then contingency), charge weight, hole volume, powder factor and the design ratios match.
- Equivalent flat haul: the reference averages travel times over truck types and multiplies by fleet-weighted speeds; Estimator uses each block's own truck, (loaded time × flat loaded speed + unloaded time × flat unloaded speed) / 2. Typical difference about 2%. Estimator's form is kept because it follows the block's real truck.
- Haul increment rates: the reference divides by the larger of the bank volume and the loose volume divided by the wet tonnes per bcm, which mixes units; Estimator divides by the truck's maximum bank volume.
- Travel times: the reference takes them from the haulage simulation only; Estimator also derives them from the speeds when they are blank.
- Taken over: stemming priced by the tonne from a catalogue, project default losses (3% explosive and 25% stemming in the reference), consumables per hole, the penetration rate between a lower and a higher rate with a slide and a multiplier, blasting sell without explosive (accessories and stemming), drill and blast sold at the variable margin, the diesel inside the explosive shown under fuel, and the cost matrix by element and area closing on sell per wet tonne.
- Blast crew: as in the reference, a position can take a blasting role. Shotfirers are a set headcount while there is blasting; the production charging crew is the holes per day over the holes one person charges, less the shotfirers on shift, over the workday factor; the pre-split crew likewise; each is costed by headcount and monthly cost. A per-hole charging labour (also for pre-split designs) remains for crews priced by the hole; use one or the other.
- Dig rate: a typed rate in wet tonnes per operating hour, for a fleet or a block, replaces the passes as in the reference's DROverride: the truck loads full and the load time is what the rate takes, less the spot. Trucks still follow C10.
- Different on purpose: the matrix splits each machine by its own hours (idle cost under Standby), where the reference spreads production indirects by direct cost.
