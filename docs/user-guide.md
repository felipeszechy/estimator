# Estimator User Guide

Estimator prices open-pit mining work (load and haul, drill and blast, labour, overheads, mobilisation) against a client's Schedule of Rates. Every value is recalculated the moment anything changes, every number can be traced back to its inputs, and every change is recorded.

## Starting

1. Unzip `Estimator-windows.zip` anywhere, for example `C:\Estimator`.
2. Double-click `Estimator.exe`. Nothing needs to be installed: Python, the calculation engine and the interface are inside the file.
3. Estimator opens in its own window (Microsoft Edge or Google Chrome in app mode). It runs only on your computer and never sends data anywhere.
4. Close the window to stop Estimator. It stops by itself within a minute.

On the start page you can open a project, create an empty project or create the **Granite Ridge** sample, which has invented data for exploring every feature. A file name without a folder is saved in `Documents\Estimator`.

A new project's Overview lists the steps to set it up, in order: project and calendar, equipment and labour, materials, fleets, drill and blast, blocks, schedule and overheads. Each step shows how many rows it has and opens where it is entered; the list goes once every step has data.

After every change a message says what it did to the price, for example *sell +AUD 0.31 m (+0.27%), now AUD 114.22 m*. Esc closes any window without saving. Estimator opens maximised, on the screen used last.

## Projects and the shared folder

A project is one `.estimator` file. Keep it in the company's shared folder. When someone opens a project, Estimator writes a small `.lock` file next to it; anyone else who opens it then gets a message saying who has it open, and can open it read-only. A lock older than twelve hours, or left by a closed session on the same computer, is ignored.

## The screens

| Screen | What it is for |
|---|---|
| **Overview** | Totals, cost by period with scheduled volume, cost breakdown, checks and the Schedule of Rates at a glance. |
| **Project and Calendar** | Name, client, currency and the calendar. |
| **Model View** | One grid by area: each schedule item with its schedule by period, its physicals and the calculations on them, and the time-based calculations under the periods. |
| **Database** | Every table of the model as it is stored, like a spreadsheet: inputs are white, calculated values blue, overrides amber, errors red. |
| **Fleets** | Each fleet's loader and truck, hours, cost, and trucks required against trucks assigned for every block. Equipment hourly rates. Import of haulage simulation results. |
| **Schedules** | Equipment, Manning, Diesel, Support Equipment and Miscellaneous Work schedules by period, and the Dayworks Rates. Export to Excel. |
| **Rate Builder** | The client's Schedule of Rates priced from the estimate, cost recovery and Excel export. |
| **Checks** | The checks that must pass before an estimate is issued. |
| **Sensitivity** | Tornado, spider and Monte Carlo analysis on any input. |
| **Versions** | Saved versions, review and issue, comparison and restoring. |
| **Audit Trail** | Every change, who made it, when and why. |

The top bar always shows whether every value is current, the time the last recalculation took, the sell value and whether the estimate is ready to issue.

## Working in the Database view

- Choose a table on the left. Use **Inputs** or **Calculated** to show only those columns, **Columns** to pick the columns one by one (with a search, All, None and only), and **Find a key** to filter rows. A jump to a hidden column or row shows it again.
- Select a cell and type to change an input; press Enter to confirm or Escape to cancel. F2 or Enter edits the cell; Backspace clears it and starts editing.
- The grid works like Excel:

  | Keys | Does |
  |---|---|
  | Arrows, Tab, Shift+Tab | Move one cell |
  | Ctrl+arrows | Jump to the edge of the filled cells, or to the next filled cell |
  | Home, End, Ctrl+Home, Ctrl+End | First or last column; first or last cell of the table |
  | Page Up, Page Down (Alt for across) | Move a screen |
  | Shift with any of these, or drag with the mouse, or Shift+click | Select a range |
  | Click a column heading or a row key | Select the column or the row |
  | Ctrl+A, Ctrl+Space, Shift+Space | Select the table, the column, the row |
  | Ctrl+C, Ctrl+X, Ctrl+V | Copy, cut and paste one cell or a range, to and from Excel; one value pasted on a range fills it |
  | Ctrl+Enter while editing | Fill the selected range with what was typed |
  | Delete | Clear the inputs in the range (on a calculated cell, remove its override) |
  | Ctrl+Page Up, Ctrl+Page Down, Ctrl+Tab | Previous or next table |
  | Ctrl+Shift++, Ctrl+- | Add a row; delete the selected rows |
  | Ctrl+Z, Ctrl+Y (or Ctrl+Shift+Z) | Undo and redo, on any page; also the arrows at the top right |

  A paste, fill or clear is checked as a whole: if any value is refused (a value outside a list, a reference that does not exist, text in a number column), nothing changes and the message says which cells. Calculated cells under a paste are left as they are. The bar under the grid shows the count, sum and average of a selected range.

  Undo and redo cover typed values, pastes, fills, clears, overrides, added and deleted rows, imports, the calendar, project settings and the Schedule of Rates, up to the last 200 steps since the project was opened. Each undo is a change of its own on the audit trail. Restoring a version clears them.
- The bar above the grid shows the cell's reference and, for a calculated cell, its rule.
- The panel on the right shows how the selected value is calculated. The rule is laid out with the result on its first line and each argument of a long function on its own line, and every value it reads is shown beside its name. Hover a name to see its label, value, unit and the cell it comes from; click it to go to that cell. Every jump is remembered: **Back** at the top of the panel, the **←** button at the left of the bar above the grid, or Alt+← returns to the cell you came from, and the trail beside **Back** lets you jump to any earlier step. Back puts the grid exactly as it was: the same cell selected and the grid scrolled the same way. When there is no earlier cell, the same button returns to the page you came from (for example the Model View), again with the same cell, filters and scroll. Each page keeps how you left it while the project is open, also when you come back to it from the menu. Cells in the same row that feed the selected cell have a green outline. **Used by** lists the rules that read this field, and how many fields a change here recalculates.
- **History of this row** lists every change to the row.
- A calculated value can be replaced by an **override**: press Enter on it (or double-click), give the new value and a reason. The calculated value is kept and shown next to it. Press Delete on the cell, or use **Remove override**, to go back.
- **Add row** and **Delete row** work on tables you fill in yourself. A row that is still used elsewhere (a fleet with blocks, for example) cannot be deleted.
- **Import** reads rows from Excel or CSV. The first row names the columns, by field name or label, and must include **Key**. You can update matching rows and add new ones, or replace the table. A preview shows what will change before anything does. **Export** saves any table to Excel.

The tables are grouped as in the estimating spreadsheets: Project Settings (with Shift Losses), Calendar, Resources (Labour, Equipment Model, Material Type), Load and Haul (Fleet, Fleet Ancillary Equipment), Drill and Blast (Blast Pattern, Drill String, Drill String Component, Pre-split Design), Mining Schedule, Support and Other Work (Support Equipment and Miscellaneous Activities), Overheads, and Tender Schedules (Dayworks Items, Responsibility Matrix, Notes).

While you type a reference (a fleet, a labour position, an equipment model), the keys of that table are offered. A reference to a row that does not exist is refused.

Generated tables (Labour by Period, Equipment by Period, Fleet by Period and the others ending "by Period") combine items with periods; they are rebuilt automatically whenever items or periods change. Their grey reference columns, such as Operator Period, are filled in from other rows and cannot be typed.

- A cell with a list shows a **▾** when it is selected or under the mouse, as in Excel: click it, press Alt+↓, double-click or start typing to open the list. Category columns such as Department, Scope or Group list the values already in use; a new one is accepted after you confirm it.
- A cell that refers to another table (a position, fleet, material, pattern...) or has a fixed list opens a list of every allowed value, with its code and name; type part of the code or name to narrow it, then use the arrows and Enter or click. A value that is not in the list is never accepted. For a reference you can create the missing row where it belongs: Estimator asks for its key and name, adds it to its table and chooses it; fill in its inputs there.
- Hover over any column heading, in any table of the app, to see what the column is, its unit and kind, the formula of a calculated column and what uses it. The text comes from docs/domain/field_help.csv, which can be edited.

## How equipment, labour and utilisation work together

- **Utilisation** is the scheduled hours less mechanical availability and the time lost every shift or every week (Shift Losses). Each equipment model can have its own **Mechanical Availability**; a blank uses the project's Default Mechanical Availability. An equipment model with no operating hours per month uses the scheduled hours at its own utilisation, and a blank operator factor is 1 ÷ its utilisation.
- **Equipment hours by period** add up every kind of work: production (loaders, trucks, drills, pre-split drilling), ancillary equipment that works with each loader (dozers, graders, water carts, charged per loader hour), support equipment on site (light vehicles, service trucks, lighting plants) and miscellaneous work (clearing, topsoil, roads).
- **Units on site** are the whole machines needed for those hours. Machines stay until the end of the project unless the model is set to demobilise them when not required. Each machine mobilised or demobilised is charged its mobilisation and demobilisation cost in that period.
- **Ownership** is charged per hour worked (Variable) or per machine on site per month (Fixed). Hours below a machine's minimum paid hours are charged at the ownership rate.
- **Maintenance** is minor repairs, major repairs, attachments and oil; **wear parts and tyres** depend on the weathering of the material (oxide, transitional, fresh). Support work uses the weathering chosen on the equipment model.
- **Ownership rate** is an annuity at the effective monthly interest rate, (1 + annual rate)^(1/12) − 1, over the depreciation period. With both the current and final meter readings given, the period is the hours left divided by the monthly hours; otherwise it is the depreciation months.
- **Drill string** components (bits, rods, shanks, hammers) have a life and resharpening cost for each weathering; each blast pattern and pre-split design takes the cost of its own weathering. Pre-split hole length allows for the hole angle.
- **Trucks per block** are the trucks needed to keep the loader busy, within the fleet's minimum and maximum. When the fleet rounds trucks, a truck is added only when the fraction is above the fleet's **Round Up Above Fraction** (0 means any fraction adds a truck; 0.3 means 3.2 trucks become 3 and 3.4 become 4).
- **Truck cycle** is spot, load, travel, dump and any other cycle time on the block (for example queueing given by a haulage simulation).
- **Miscellaneous work** has a productivity (units of work per hour) and a team of equipment, each with a number of units; every machine in the team works the activity hours times its units.
- A fixed number of **units on site** is set by overriding that cell with a reason; it then appears on the audit trail.
- **Operators and maintainers** follow the equipment hours: the Manning Schedule shows them by period, rounded up to whole people where the Labour row says so. Their cost is already in the equipment rates; only the people added by rounding up are charged again. Headcount includes relief for leave (× (1 + leave loading)), so mandays, flights and camp count the people covering leave. A blank operator factor means 1 ÷ utilisation.
- **Indirects** each have a basis: **Per Month** (monthly cost × months) or **Per Year** (unit rate × months ÷ 12), or one that follows the work at the unit rate: **Per Manday**, **Per Camp Manday**, **Per Person per Month**, **Per Dig Shift** (loaders operating × shifts), **Per bcm**, **Per wmt**, **Per Equipment Hour** or **Per Labour Hour**. A quantity multiplies the item (blank counts as one).
- **Establishment** items are a lump sum or quantity × unit cost. A sunk cost or sunk share is left out of the estimate. Give a Spread to Period and the cost is spread from its period to that one by months; leave it blank and it all falls in its period.

## Screen space

Every screen is laid out to show as many values as fit. The **«** arrow beside the Estimator name folds the menu to icons (hover an icon for its name); **»** opens it again. In the Database view the list of tables folds away the same way, and the auditor on the right folds to a thin strip with its arrow. Each choice is remembered the next time Estimator opens. The auditor starts folded: open it with its arrow when you want to trace a value.

## Model View

The Model View lays the estimate out in one grid, as the engineer reads it, using the same tables as the Database view: a change typed in either one recalculates everything and shows in both.

| Schedule item | Schedule by period | Item physicals | Physical base calculations |
|---|---|---|---|
| one row per item (bench, material, weathering…) | volume (typed), or tonnes, hours, drill metres, cost… | haul distances, travel times, blast share… (typed) | productivities, trucks, hours, cost per bcm… |
| **Time-based calculations** | equipment, manning, indirects, total cost… by period | | |

Two slim bars sit above the grid; the grid takes the rest of the window, with its scroll bars always at the window's edge.

- **First bar.** The **areas**, **Overview**, **Load & Haul**, **Drill & Blast**, **Equipment**, **People** and **Cost**, choose what the grid shows: each sets the schedule measure, the grouping, the item physicals, the calculations and the time-based rows that matter for it. **Find** narrows the items by key, and **Filters** by any attribute (tick one or more values; **only** beside a value keeps just that one, **Invert** keeps every other, **Clear** shows all again); each filter in use shows as a chip that removes it with a click. **Import schedule** reads the client's schedule (below), and the copy button puts the grid and the time-based rows on the clipboard to paste into Excel.
- **Second bar.** **Schedule in**, **Group by**, **Periods**, **Columns** (item physicals, physical calculations and time-based rows), **Hide empty rows** and **Fleets side by side**. **Quick…** beside the periods shows a whole year or phase at once; **Schedule**, **Physicals** and **Calculations** at its right end scroll the grid to that band.
- **Item levels and grouping.** Each item can carry up to eight levels, from the widest to the finest: **Project**, **Site**, **Pit**, **Stage**, **Bench**, **Block**, **Material** and **Weathering** (columns of the Block table). Fill only the levels the client uses: a level no item fills is left out of every list. **Group by** takes several levels at once, the widest first (for example Pit › Bench): **+ level** adds one, the × on a chip removes it, and **All item levels** groups by every level in use. Each group has its subtotal; click a heading to fold or open it, Alt+click folds or opens every group of that level. The outline buttons beside Group by show the grid down to a level, as Excel's outline buttons: **Pit** shows the pit subtotals only, **Bench** the bench subtotals, **Items** opens everything. The same levels filter the grid and split the Schedule of Rates.
- **Fleets.** The item's own fleet shows beside its key, and **Group by** Fleet gathers the items of each fleet. **Fleets side by side** shows each calculation that depends on the fleet (bucket load, passes, cycle time, productivity, trucks, hours, cost per bcm…) once per fleet: what the item would take and cost with each fleet, its own fleet in bold. Under the time-based rows, **Fleets** shows each fleet by period: volume, loader and truck hours, loaders and trucks working, and load and haul cost; the Fleet filter narrows the fleets shown.
- **Charts.** Right-click a row, a cell, a group heading, a column heading or a time-based row for a chart of it, docked under the grid: an item or a group by period, every item shown split by any level (pit, bench, fleet…), a physical by level or for each item, the same calculation for every fleet, or a time-based row alone, for every fleet or with the other rows in its unit. **Chart** in the first bar charts the selection, the column in focus or every item shown. The chart has bars, lines and **Cumulative** (a tracking curve), and **Split by** changes the level it is split by; the × closes it.
- **Themes.** The physical columns are grouped under coloured headings, with a divider between groups: **General** (grey), **Load and Haul** (blue), **Drill and Blast** (amber), and the money columns, **$ Load and Haul cost**, **$ Drill and Blast cost** and **$ Direct cost** (green, with a green tint down the column). The time-based rows are grouped the same way into **Physical quantities**, **Hours, equipment and people** and **$ Cost and sell value**; click a section heading to fold or open it, Alt+click to fold or open them all. A group's name stays in sight while its columns scroll.
- **Choosing columns and filter values.** The Columns and Filters menus (and Columns in the Database view) have a search box at the top: type part of a name, for example cost, to see only those. Each list has **All**, **None** and **Default** (back to what the area starts with), and they act on what the search shows, so "cost" then **All** adds every cost column at once. Hover an item for **only**, which keeps just that one; Shift+click ticks or unticks a run of items.
- **Selecting a block of cells.** Drag across cells, or click one and Shift+click another, or use Shift+arrows. Click a period or column heading to select the whole column (Shift+click for several), click an item's key to select its row (Shift+click for several), Shift+click a group heading to select every row of the group, and Ctrl+A selects everything. The first bar shows the count, sum and average of the selection (hover for min and max); Esc clears it. With a block selected:
  - type a value and press Ctrl+Enter to put it in every typed cell of the block;
  - Delete clears the block; Ctrl+C copies it to paste in Excel; Ctrl+V of one value fills the block, of a block from Excel pastes from its top-left corner;
  - **Change…** sets, adds, scales or adds a percentage to every typed cell of the block: =5, +2, -2, *1.1, /2, +10% or -5%.
  Calculated cells in the block are left as they are, and each of these is one step for Ctrl+Z.
- **Typing works as in Excel.** Click a cell to select it: its item and its period light up, down through the time-based rows. Arrows, Tab and Enter move; typing replaces the value; F2 or a double-click edits it; Delete clears it; Ctrl+C copies a cell and Ctrl+V pastes a block copied from Excel, starting at the selected cell. Scheduled volume and item physicals (white) are typed; a new volume schedules the item in that period, 0 or blank takes it out. A paste is one step for Ctrl+Z. Double-click a calculated cell to open it in the Database view.
- **Auditor.** The panel on the right explains the cell selected: its value, how it is calculated (laid out, with the value of each term beside it; hover a term for its details), what it feeds and the history of its row. Clicking a term follows it inside the auditor, so the grid stays where it is; **Back** or Alt+← returns step by step, and the trail lets you jump to any earlier step. A term that adds up many rows is taken apart under **What adds up to it**: every row it adds, with its value, its share and the running share from the largest, and the same broken down by period, block, fleet, pit, bench… with one click; click a row to follow it. Click a subtotal or a total of the grid for the same: the groups or items under it, each with its share. The arrow at its top folds it away to a thin strip, giving the grid the whole width; the arrow on the strip opens it again. It opens or stays folded the same way in the Database view.

### Importing the client's schedule

**Import schedule** (in the Model View, or in the Database view on Block Quantity) reads the schedule as clients send it: one row per item, the periods across.

- The periods are found in a header row anywhere in the first 30 rows: dates, or labels such as *Jan 2026*, *Jan-26*, *Q1 2028* or *P5*, matched to the project calendar.
- The items are matched to blocks by the column that holds the block keys; other columns (pit, weathering, totals) are left out and listed. Items that match no block are listed too: add them as blocks first.
- Quantities can be in bank cubic metres, wet tonnes or dry tonnes; tonnes become volume with the density of each block's material.
- **Replace** makes the schedule exactly the file; **Only set** changes just the blocks and periods in it. The preview shows the volume before and after and how many cells change; the import is one step for Ctrl+Z and every cell is on the audit trail.

## Drill and Blast

One page for drilling and blasting: the blast patterns and pre-split designs with their main inputs and results (powder factor, drill yield, explosive and accessories cost per bcm, drill cost per metre, cost per square metre of wall), and below them the blocks that use them with drilling and blasting by period. Click a pattern or design to show only its blocks; double-click to edit it in the Database view. The table below, grouped by blast pattern, can show blasted volume, drill metres, drill and pre-split hours, explosives or drill and blast cost by period.

### Catalogues, components and more drills

Explosives, accessories and penetration rates each have a catalogue (the buttons at the top of the Drill and Blast page). A pattern that names a catalogue explosive takes its density and price; one that names a penetration rate line takes the rate for its weathering, with the line's modifier. Accessories from the catalogue go in Accessories per Pattern, as units per hole, on top of those typed on the pattern.

Explosive and stemming losses add to what is bought. When the client supplies the explosive, set Explosive Supplied by to Client: it is still loaded and reported, with its diesel, but costs nothing, and the pattern shows its price with and without explosive. Charging labour per hole and drilling labour per metre are there for crews priced by the hole or the metre. To size the blast crew by the work instead, give positions a Blasting Role in Labour: Shotfirer with a headcount while blasting, or Production or Pre-split Charging with the holes one person charges in a day. Their headcount, hours and cost then follow the holes in each period. Use one way or the other for the same crew, not both.

Stemming can come from a catalogue material, priced by the tonne from the stemming volume, or by the metre as typed. Losses left blank on a pattern take the project defaults in Operating Parameters, which also holds the consumables per hole for every pattern and the penetration rate slide: each line of the penetration table has a lower and a higher rate, and the estimated rate sits that far between them, times the line's modifier (1 leaves it unchanged). Redrill adds machine time only; the string is per metre of hole.

Each pattern shows its cost per hole and per bcm by component: drilling, explosive, accessories, stemming and labour, plus the design ratios to burden and holes per drill hour. To put more than one drill on a pattern, add lines in More Drills with each drill's share of the metres and its penetration rate; the pattern's own drill does the rest, and each drill's hours go to its own equipment schedule.

## Schedules

Each schedule shows one measure by period, with a chart by group. Choose the measure (units on site, operating hours, mobilisations, fixed cost, headcount, mandays, diesel litres and others) above the chart. Click any cell to see how it is calculated in the Database view. **Copy** puts the table on the clipboard to paste into Excel; **Export to Excel** saves every schedule and the Dayworks Rates in one workbook.

## Truck cycle, speeds and haul increments

Each truck model can carry four speeds: flat loaded, flat empty, ramp loaded and ramp empty (km/h). They are used in three places:

- **Travel time.** A block's loaded and empty travel times are used as typed, for example from a haulage simulation. When a travel time is blank, it is worked out from the haul distance and the speeds: the **Ramp Distance** of the block at ramp speed, the rest at flat speed, and the return on the unloaded haul distance (the loaded one when blank). **Loaded Travel Time Used** and **Empty Travel Time Used** show which one the cycle takes. With neither a time nor speeds the cycle shows an error, never a silent zero.
- **Equivalent flat haul.** The one-way flat distance the truck would cover at its flat speeds in the same travel time, and how much longer it is than the real distance (EFH %). A high EFH % points to ramps, corners or slow sections.
- **Haul increment rates.** On each truck model, **Haul Increment per 100 m Horizontal** and **per 10 m Vertical** price one more 100 m of flat haul, or 10 m more lift on a 10 % ramp, there and back, at the truck's dayworks rate, per bcm: the rates for overhaul or haul adjustment items in a client's schedule.

## Each block in every fleet

Estimator works out every block with every fleet, in the **Block by Fleet** table: truck cycle, trucks needed and assigned, productivity, loader and truck hours per bcm and the load and haul rate per bcm, as if the block were worked by that fleet. The block's own figures (Truck Cycle Time, Trucks Assigned and the rest) are its own fleet's line, so the two always agree. An override typed on a block's figure, for example Trucks Assigned, applies to that line too and flows on to hours and cost. Where the dig rate is known rather than the bucket and swing, type a Dig Rate (wet tonnes per operating hour, efficiency and spotting already in it) on the fleet, or a Dig Rate Override on a block: the truck is then loaded full at that rate in place of the passes.

On the Fleets page, **Each block in every fleet** shows one row per block and one column per fleet for the measure you choose (rate per bcm, cycle time, trucks or productivity). The block's own fleet is framed and the best value is in bold; **Only where another fleet is better** lists the blocks worth a second look. **Fleets by period** below it shows each fleet's volume, hours and cost month by month.

To have a block, or part of it, worked by another fleet in a given period, set **Fleet** on that line of the Block Quantity table (Model View or Database). Blank means the block's own fleet. That period's hours, cost and fleet totals then come from the chosen fleet's line, and the block's volume stays the same.

## Block density, dilution, water and the equipment register

- **Density and moisture by block.** A block can carry its own **In-situ Dry Density** and **Moisture Content**, from the client's block model. Blank takes the material's. The block's wet density then sets its tonnes, the truck payload limit and the conversion of a client schedule in tonnes; **Dry Mass** is shown beside the wet mass.
- **Dilution and recovery.** On ore blocks, **Mining Recovery** (blank is 100 %) and **Dilution** give the run of mine ore: volume times recovery plus dilution. The total volume and every cost stay the same; only the split between ore and waste moves. The Indicators show the run of mine ore and its strip ratio beside the in-situ ones, and a Schedule of Rates item can be paid on dry mass or run of mine ore.
- **Water.** In Operating Parameters, **Water per Person per Day** and **Water per Metre Drilled**; on a water cart model, **Water Delivered per Operating Hour**. Each period shows water for personnel, drilling and water carts, and the Indicators show the total and the litres per bcm.
- **Present value.** With a **WACC** in Operating Parameters, each period's cost and sell are discounted from the middle of the period, and the Indicators show the margin's net present value. **Interest on Establishment** shows what carrying the establishment cost would cost while it is recovered over the operating months; it is for information and is not added to the cost.
- **Identification.** Commodity and diesel specific gravity (diesel in tonnes) in Operating Parameters; undercarriage (tyres or tracks) and size class on each equipment model; mine and material code on each block. Mine can filter Model View and the Schedule of Rates.
- **Equipment register.** The Equipment Unit table (Database, Resources) lists each unit by asset number with its model, serial number, year, hour meter and owner. Each model shows how many units are registered, and check K20 lists the models whose peak on site is more than the register holds.

## Equipment cost by element

Each equipment model's hourly rate is split into its elements: ownership (hourly, plus fixed monthly ownership), minimum hours, major repairs, maintenance (minors, attachments, oil), GET and tray, tyres or tracks, fuel, operator labour and maintenance labour. GET and tray wear and tyres each have a rate per weathering; older files that put tyres inside the wear rate still work with the tyre fields left blank.

The Equipment and Cost areas of the Model View show each element by period, and the Overview has the cost by element and area (Loading, Hauling, Drilling, Blasting, Ancillary, Support, Miscellaneous, Project) in cost per wet tonne, per bcm, in currency or as a share of sell. Below the equipment elements come explosives (less the diesel inside them, which shows as fuel), accessories and stemming, charging labour, pre-split, drill string, materials, manning, indirects and mobilisation, then total cost, offsite, profit and sell value, as in the spreadsheet Summary. Hour-driven elements follow each model's hours; production wear follows the block's weathering and support wear the indirect weathering. The elements always add up to the equipment part of the activity costs. Depreciation is shown beside them and is not part of the cost.

## Haulage simulation

On the Fleets page, or in the Block table, **Import haulage simulation** reads the Excel or CSV export of a haul simulation. Columns such as Source.Mine, Source.Stage, Source.Bench, SourceParcel, Mining_volume, HaulageResult.Times.LoadedTravel, HaulageResult.Times.UnloadedTravel and HaulageResult.Distances.LoadedTravel are recognised, even when the header is split over two rows. Rows are matched to blocks by key, or by pit, stage, bench and material class; several rows on one block are averaged by volume. Before anything changes, the preview lists every change, the simulation rows that match no block and how many blocks keep their values. Distances in metres are converted to kilometres.

## Calendar

The calendar is any sequence of segments: weeks, months, quarters or years, each with a number of periods and a phase (Pre-project, Operations, Closure). Set the first period number below one to have pre-project periods (−3, −2, −1, then 1, 2, …; there is no period zero). A month, quarter or year that starts part-way through a month begins with a part period, labelled "(part)".

The preview shows every period before you apply the calendar. When you apply it, scheduled quantities are shared onto the new periods by the days they overlap, so total volume does not change. Labour, support equipment, indirect and establishment items keep their period numbers: review them after a change.

## Pricing

Each Schedule of Rates item names the costs it recovers and the quantity it is paid on, for example load and haul cost of waste material per bank cubic metre of waste. The costs are: load and haul, drill and blast, labour, indirect, establishment, equipment fixed cost, equipment mobilisation, equipment demobilisation, support equipment and miscellaneous work. The quantities are: volume, wet mass, blasted volume, operating months, lump sum and the quantity of a miscellaneous activity. Costs can be narrowed by attributes such as material class, scope or fleet. Every cost must be recovered by exactly one item: the cost recovery table and the checks show anything missed or counted twice. The sell rate is the cost rate with overheads, insurance, contingency and margin applied. Each markup set chooses the margin basis: **On Cost** (cost × (1 + margin)) or **On Sell** (cost ÷ (1 − margin)).

The **Mapping** panel of each item edits its sources, filters and quantity with pickers: add a cost source, narrow it by any attribute that cost carries, choose the quantity and its filter. The recovery table updates as you change it.

### Margins by kind of cost and dayworks markups

The markup set has one margin, and may also have a margin for variable cost (load and haul, drill and blast, miscellaneous work), for fixed cost (manning, indirects, support equipment, equipment fixed cost) and for establishment and mobilisation. A blank one uses the general margin. Schedule of Rates items take the margin of each cost they recover. Labour and plant hire dayworks may carry their own markup on cost; blank uses the sell factor.

The Overview shows the indicators of the spreadsheet Summary: ore and waste in bcm and wet tonnes, strip ratio, oxide, transitional and fresh, diesel per bcm and per wet tonne, explosive and holes, average and peak headcount and equipment over the operating months, cost and sell per wet tonne and per bcm, and the sell value split into variable, fixed and establishment.

### Client forms: lines by combination, schedules, cash flow and rise and fall

An item can be narrowed by pit, stage, bench, an RL range (from and to, both included), material class, weathering, destination, fleet, blast pattern, block, position, equipment, item or period. Besides volume, wet mass and blasted volume it can be paid on drill metres, drill holes, explosive mass, dig (loader) hours, truck hours, bcm km, position months, labour hours, equipment hours, units mobilised or demobilised (each) and equipment months.

To build a client form that lists load and haul by pit, stage, bench, material and destination, edit one item and choose Split into one line per combination: it becomes one line per combination that has scheduled volume, numbered after it, and the total does not change. Lines paid on block quantities show their haul distance and dig rate.

Give items a Schedule to get a subtotal after each one, in the screen and in the Excel export. Cash flow shows the sell value of each schedule (or item) by period, and Rise and fall the weight of labour, fuel, parts, explosives, materials, other and constant in the cost of each item, read from the cost by element and area. The export has both as sheets.

## Checks

| Code | Check | Severity |
|---|---|---|
| K01 | Every value is current (a full recalculation gives the same values) | Blocking |
| K02 | No calculation errors | Blocking |
| K03 | Scheduled volume equals block volume | Blocking |
| K04 | Every scheduled quantity falls in a project period | Blocking |
| K05 | Every cost is recovered by a Schedule of Rates item | Blocking |
| K06 | No cost is recovered twice | Blocking |
| K07 | Schedule of Rates revenue equals cost plus markup | Blocking |
| K08 | Every Schedule of Rates item has a rate | Blocking |
| K09 | No production in pre-project periods | Warning |
| K10 | No block limited by its fleet's maximum trucks | Warning |
| K11 | Overrides reviewed in the last 30 days | Warning |
| K12 | Overrides in this version | Information |
| K13 | Utilisation between 40% and 100% | Warning |
| K14 | Every position that works equipment hours has an hourly cost | Warning |
| K15 | Equipment works at least its minimum paid hours | Warning |
| K16 | Every responsibility item names who supplies it | Warning |
| K17 | Every timed cost (establishment, indirect, labour, support) falls in a project period | Blocking |
| K18 | No operator factor below 1 ÷ utilisation | Warning |
| K19 | No indirect item names equipment already in Support Equipment | Warning |
| K20 | The equipment register holds the peak units of each registered model | Information |

Select a listed item in a check to go to it in the Database view.

## Versions

**Save version** freezes the inputs, overrides, results and checks, with a fingerprint of the content. A version moves from Draft to In Review to Issued. A version can be issued only when every blocking check passed when it was saved. An issued version can never change, and versions cannot be deleted.

**Compare** any version with another or with the working copy: totals, a sell value bridge showing what moved the price, every rate and every input change. **Restore** makes an old version the working copy again; the current work is saved as a version first.

## Sensitivity

- **Tornado**: each driver at its low and high end, sorted by how much it moves the chosen result.
- **Spider**: the result's change as each driver moves from −20% to +20%.
- **Monte Carlo**: every driver varies at once, with a triangular distribution (low, most likely, high), sampled by Latin hypercube. The same seed always gives the same result. Shows P10, P50 and P90, the chance of exceeding the base estimate and which drivers explain the spread.

Any input can be added as a driver. The analysis works on a copy of the model, so the project never changes. If anything changes after a run, the chart says so and asks you to run it again.

## Audit trail

Every input change, override, row added or deleted, import, calendar change and version event is recorded with the user, time, old and new values and the reason. The audit trail is protected by the database: it cannot be changed or deleted.

## Files Estimator keeps

| Where | What |
|---|---|
| Your `.estimator` files | Projects (a SQLite database) |
| `%LOCALAPPDATA%\Estimator\estimator.log` | Messages from the last sessions, useful when reporting a problem |
| `%LOCALAPPDATA%\Estimator\Browser` | The window's own browser profile |
