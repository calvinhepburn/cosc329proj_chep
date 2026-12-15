# Calendar integration and scenarios (Week 11)

## Pipeline

1. Read busy intervals for the next 30 days from every calendar shown in the user's Google Calendar, using `freebusy.query`. The planner's own "Study Planner" calendar is excluded, so old plans don't block new ones.
2. Compute free hours per day inside the study window (9am to midnight), averaged over the days until the exam (at most 30). The average sets the Schedule evidence: Free (10h or more), Normal (6-10h), Busy (under 6h).
3. Map days until the exam to DaysLeft (Few 1-2, Some 3-6, Many 7+) and compute the expected utility of each action.
4. Plan day by day: each day takes the highest-EU routine whose full blocks fit that day (falling back to the next best, with Rest always fitting), and the belief is predicted forward by the planned hours before the next day is chosen (see replanning.md).
5. Place blocks for the next 7 days (or until the day before the exam), delete the planner's previous future blocks, and write the new ones.

Code: `planner/scheduling.py` (pure placement logic), `planner/planner.py` (orchestration), `planner/calendar_client.py` (Google API), `planner/items.py` (exam and assignment list), `scripts/planner_cli.py` (command line).

## Block placement rules

| Action | Daily hours | Splits tried, in order |
|---|---|---|
| Intense | 5 | 2+2+1, then 2+3 |
| Moderate | 2.5 | 2.5, then 1.5+1 |
| Light | 1 | 1 |
| Rest | 0 | none |

- Preferred window is 9am-9pm. The evening (9pm-midnight) is used only if no split fits in the preferred window.
- Every ordering of a split is tried (for example 1+2+2 when a shift sits in the morning), with blocks placed as early as possible.
- At least 30 minutes between blocks. Start times sit on a 15-minute grid, and today's past hours are skipped.
- If nothing fits on a day, the largest blocks that fit are placed and the shortfall is reported.
- Planner events carry a private extended property, so re-planning deletes only the planner's own events. They are coloured by action (Intense red, Moderate orange, Light green).

## Feasibility: why placement instead of average hours

The first version accepted an action if its daily hours were no more than the average free hours. In simulation, a heavy calendar averaged 5.1 free hours, so Intense passed. But Monday to Thursday had only 4 free hours each, and the plan fell 12 hours short over the week. The check also ignored breaks: 2+2+1 with two breaks needs 6 free hours. Checking against actual placement fixed both problems.

## Threshold calibration

The Schedule thresholds were rescaled once the 15-hour window was fixed, using three example weekly calendars (`planner/synthetic.py`):

| Calendar | Commitments | Free h/day | Schedule |
|---|---|---|---|
| light | classes 10am-1pm on weekdays | 12.0-12.6 | Free |
| typical | classes 9am-2pm on weekdays, job Tue/Thu 5-9pm, Saturday shift 10am-4pm | 8.0-9.2 | Normal |
| heavy | classes 9am-3pm on weekdays, job Mon-Thu 5-10pm, weekend shifts 10am-6pm | 4.0-5.1 | Busy |

## Scenario simulation

`python scripts/week11_scenarios.py` runs 81 scenarios (3 profiles × 3 difficulties × exam in 2/5/10 days × 3 calendars) from a fixed Monday 8am start and writes `results/scenarios.csv`.

Average planned study hours over the planning window:

| profile | light | typical | heavy |
|---|---|---|---|
| struggling | 18.2 | 15.3 | 9.2 |
| average | 14.8 | 12.0 | 7.7 |
| advanced | 6.7 | 6.0 | 3.3 |

(Re-run after day-by-day planning was added in Week 13. Hours are lower than the single-routine version because plans taper as predicted mastery rises.)

Observations:
- Calendar load matters about as much as student profile. A struggling student on a heavy calendar studies less than an average student on a light one.
- Heavy calendars never get Intense. It fails the placement check and Moderate is used instead.
- Evening hours appear only on typical and heavy calendars, mainly on job days, and no scenario falls short after the feasibility fix.
- Example week (struggling, Hard, exam in 10 days, typical calendar): Intense, with 2+2+1 blocks in the afternoon on class days, 2+3 using 9pm-midnight on job days, and 1+2+2 around the Saturday shift.

## Live check

A dry run against the real calendar (exam on Dec 14, struggling student, Hard concept) read 18 busy intervals from 2 calendars, measured 13.4 free hours per day (Free), chose Intense, and placed 35 hours over 7 days with no evening use and no shortfall.

## Tests

`tests/test_scheduling.py`: DaysLeft boundaries, subtracting busy time, 2+2+1 on an empty day before 9pm with breaks, evening used only when needed, the 2+3 fallback, partial days with shortfall, no overlap with busy or past time, Rest schedules nothing, the example calendars map to Free/Normal/Busy, 7-day limit and stopping before the exam, heavy calendars getting fewer hours, and unfit actions being skipped.

## Assignments and per-item re-planning

Students can add assignments (due date and estimated hours) alongside exams. Items are stored in `data/items.json` and managed with `scripts/planner_cli.py`.

Assignments:
- Assignments do not use the Bayesian network, since the work needed is given directly.
- Remaining hours are spread evenly from today to the day before the due date, which is left free as a buffer. If an assignment is due tomorrow or today, today is used.
- Each day's target is the hours still unplaced divided by the days left, so a day that cannot fit its share pushes the rest onto later days. Hours that cannot fit before the buffer day are reported as a warning.
- Blocks use the same format as study blocks: 2h chunks with a 3h alternative (`splits_for_hours`), 30-minute breaks, 9am-9pm preferred, and the evening only when needed. The exam routines map onto the same function (Intense 5h, Moderate 2.5h, Light 1h).
- Blocks that have already started count as completed work, so re-planning spreads only the hours that remain.

Several items:
- When several items are planned together, the earliest deadline claims time first. Each item's blocks are then treated as busy for the items after it, so nothing overlaps.
- An exam planned after an assignment sees less free time, which can lower its Schedule evidence and therefore its recommended routine.

Re-planning one item:
- Every block carries a private tag with its item id. `plan ID` deletes only that item's future blocks and keeps all other planner blocks (and any untagged events in the planner calendar) as busy time.
- To change an item's allocation, use `update ID --action Moderate` for an exam (or `--action auto` to return to the recommendation), or `update ID --hours H` for an assignment, then `plan ID`.
- An exam's forced routine skips the feasibility fallback. Any days where it does not fit are reported as shortfall.

Tests: `tests/test_items.py` covers block splits, even spreading and carry-forward, the buffer day, the 7-day write limit, unplaceable hours, earliest-deadline-first ordering with no overlaps, re-planning one item without touching the others, completed hours reducing remaining work, skipping past items, and saving and loading items.
