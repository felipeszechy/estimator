# 0007. Review of the logic of every calculation

Status: proposed, for review.

Every rule was read against what it is meant to do and checked on the demonstration project.

## Changed

| # | Finding | Change |
|---|---|---|
| 1 | Average trucks and loaders operating divided by scheduled hours, while units required in the equipment schedule use operating hours at the utilisation, so the two disagreed | Available hours per unit are scheduled hours × utilisation |
| 2 | Support equipment was counted on site by its hours at the model's monthly hours: two light vehicles working 200 hours a month each on a 400-hour model showed one unit on site, understating fixed ownership, mobilisation and capital | Support units count as given; only other work is converted from hours |
| 3 | Capital expenditure counted a machine again each time it was mobilised (with "When Not Required" demobilisation) | Capital follows the most units ever on site |
| 4 | Drill wear parts used the drill's indirect weathering, while loader and truck wear follow the rock | Drill wear follows the weathering of the pattern or pre-split design |
| 5 | The FIFO flag did nothing: residential people were charged travel and counted round trips | Travel and round trips only for FIFO positions |
| 6 | The camp flag did nothing | Camp mandays by position and period, to size the camp and check its cost |
| 7 | An establishment cost in a period the calendar does not have, or an indirect, labour or support item active in no period, was left out without warning | Check K17 (blocking) lists them |
| 8 | Help text for pay type, equipment condition and roster factor did not match the model | Corrected |
| 9 | Headcount from equipment hours ignored leave: mandays, flights and camp did not count the relief people needed to cover leave | Equipment headcount is multiplied by (1 + leave loading) |
| 10 | A position with no work days (workday factor 0) showed a leave loading of −100 percent | Leave loading is 0 when the workday factor is 0 |
| 11 | Indirects were monthly sums only, so camp, messing and per-person items did not follow manning | Each indirect item has a basis: Per Month, Per Manday, Per Camp Manday or Per Person per Month, with a unit rate |
| 12 | The demonstration project charged light vehicles twice, as an indirect item and as support equipment | The indirect item is removed; check K19 (warning) flags an indirect that names support equipment |
| 13 | The demonstration project gave the support truck an operator factor of 1.0, below 1 ÷ utilisation, so operators did not cover the hours | Blank operator factor means 1 ÷ utilisation; check K18 (warning) flags a factor below it |
| 15 | Mechanical availability was one figure for the whole project, though excavators, trucks, drills and support equipment differ | Each equipment model has its own Mechanical Availability (blank uses the project default), which drives its utilisation, operating hours per month, units required and operator factor; average trucks and loaders use each fleet's own utilisation; check K13 covers every model |
| 14 | The demonstration project's EX250 ownership override (760 per hour) was about four times its calculated rate | Override set to 140 with its reason |

Items 1 to 8 do not change the demonstration project's total. Items 9 to 14 do: see the release notes for the new totals.

## Left for a decision

| # | Point | Note |
|---|---|---|
| A | Dayworks factor 1.00 | The reference model uses 1.64 on full cost |
| B | One margin for every cost | The reference model has separate fixed, variable and establishment margins |
| D | Salaried leave loading assumes a five-day week | For staff on a FIFO roster the leave share may be lower |
| E | Pre-split wall area per hole uses the vertical bench height | Correct if the wall area is measured as a vertical projection; for inclined holes measured along the face, holes per square metre is slightly high |
| F | Machines stay on site to the end of the project by default | Correct for most tenders, but idle months pay fixed ownership and minimum hours; choose "When Not Required" where machines can leave |
