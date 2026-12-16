# Rule Language

Every calculated field has exactly one rule. A rule applies to every row of its entity, so there are no copied formulas and no rows that drift from their neighbours.

```
Block.truck_hours [h] "Truck Hours" = loader_hours * fleet.truck_count
```

| Part | Meaning |
|---|---|
| `Block.truck_hours` | Entity and field the rule calculates |
| `[h]` | Unit of the result. The engine checks that the expression produces a compatible unit and converts it |
| `"Truck Hours"` | Label shown in the interface (British English) |
| expression | The calculation |

## Names

| Form | Reads |
|---|---|
| `volume` | A field of the same row |
| `fleet.truck_count` | Follows the reference `fleet` to the Fleet row and reads `truck_count` |
| `fleet.truck.payload` | Follows references in a chain |
| `OperatingParameters.utilisation` | A field of a single-row entity |
| `sum(Block.volume by fleet)` | Adds every Block whose `fleet` points to this row. Also `average`, `minimum`, `maximum`, `count` |

## Numbers and units

A number may carry a unit in brackets: `30 [min]`, `1 [bcm/lcm]`. Bank and loose volume (`bcm`, `lcm`), wet and dry tonnes (`wmt`, `dmt`) and each currency are separate dimensions. Converting between them needs an explicit factor, such as a swell factor or a density, so the engine refuses `min(volume, payload)` when one is in bcm and the other in tonnes. Percentages (`%`) are plain numbers: `80 [%]` equals `0.8`.

## Operators and functions

`+ - * / ^`, comparisons `< > <= >= == !=` (text and reference fields compare with `==` and `!=`, so `operator_role == ""` tests for a blank reference), `and`, `or`, `not`.

| Function | Result |
|---|---|
| `min(a, b, ...)`, `max(a, b, ...)` | Smallest or largest; all values in compatible units |
| `if(condition, a, b)` | `a` where the condition holds, else `b` |
| `round_up(x)`, `round_down(x)`, `round(x, decimals)` | Rounding |
| `abs(x)` | Absolute value |
| `sin(angle)`, `cos(angle)` | Sine and cosine of an angle in degrees or radians |
| `annuity_payment(rate, periods, present, future)` | Payment per period that recovers `present` less the discounted `future` value |
| `if_error(x, fallback)`, `is_error(x)` | Explicit error handling. Errors never become zero silently |
| `running_sum(x, ref)`, `running_max(x, ref)`, `remaining_max(x, ref)`, `previous(x, ref)` | Within the rows that share `ref`, in order (for example the periods of one equipment model): the sum or largest value so far, the largest value from this row to the last, and the value of the row before |

## Errors

A division by zero, a missing input or a reference to a row that does not exist becomes an error on that cell. Errors flow into every result that uses the cell, and each one keeps the message and the field where it started, which the trace shows.

## Overrides

A calculated value can be overridden on one row. An override needs a reason, records its author and time, and keeps the calculated value alongside so the difference is always visible.
