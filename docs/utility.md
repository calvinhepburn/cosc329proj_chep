# Actions and utility (Week 10)

## Actions

| Action | Daily hours | Meaning |
|---|---|---|
| Intense | 5 | heavy daily study until the exam |
| Moderate | 2.5 | steady study (2-3h) |
| Light | 1 | short review |
| Rest | 0 | no study on this concept |

Each action is a routine kept until the exam and re-chosen daily. An action is only considered if its daily hours fit in the student's free calendar time.

## Utility function

    U(grade, stress) = grade_value[grade] - stress_cost[stress]

| | Stress Low | Stress Med | Stress High |
|---|---|---|---|
| Grade Low (0) | 0 | -5 | -15 |
| Grade Med (50) | 50 | 45 | 35 |
| Grade High (100) | 100 | 95 | 85 |

- Grade values are linear (0/50/100). A pass-weighted choice (Med = 65 or 70) was tested and changed few decisions, so the simpler scale was kept.
- Stress cost is convex (0/5/15). Moderate stress is a minor cost, high stress a real one. High stress is worth about 15% of the gap between a Low and a High grade, so the grade outcome drives decisions and stress breaks near-ties.
- The stress penalty that spikes near the exam is not written into U. It comes from the Stress CPT, where study load is multiplied by exam proximity and by how crowded the calendar is. U stays a small table that is easy to defend, and the dependence on time and schedule is inferred by the network.
- Stress counts twice, deliberately: once in the network (high stress lowers the expected grade) and once in U (stress is unpleasant in itself). These are different effects, performance and wellbeing.

## Expected utility

    EU(a) = sum over g, s of P(ExamGrade=g, Stress=s | PriorMastery, Difficulty, DaysLeft, Schedule, Action=a) * U(g, s)

The joint posterior over (ExamGrade, Stress) comes from Variable Elimination. Using the joint rather than two marginals means non-additive utility tables also work, which helps the Week 12 sensitivity analysis. A unit test confirms both methods agree for the additive table.

The chosen action is the feasible action with the highest EU, where feasible means daily hours no more than the free hours per day.

## Weight selection

The first version used a stress cost of 0/10/30. It produced a sensible but cautious pattern: struggling students were told to Rest or study Lightly near the exam, and advanced students often rested. Two changes were made to raise intensity, especially for struggling students:

1. Stress cost lowered to 0/5/15.
2. A catch-up multiplier on learning (see cpt_rationale.md), so low-mastery students gain more per hour of study.

Adding the Schedule node brings back caution where it is justified: students with full calendars study less and are sometimes told to rest.

## Decisions

`python scripts/week10_decisions.py` writes `results/decisions.csv` (27 scenarios × 3 schedules). Free hours per day used: Free 12, Normal 8, Busy 4 (thresholds: Free 10+, Normal 6-10, Busy under 6).

Normal schedule (8h free):

| profile | difficulty | Few | Some | Many |
|---|---|---|---|---|
| struggling | Easy | Intense | Intense | Intense |
| struggling | Med | Moderate | Intense | Intense |
| struggling | Hard | Light | Intense | Intense |
| average | Easy | Moderate | Moderate | Intense |
| average | Med | Light | Moderate | Intense |
| average | Hard | Light | Moderate | Intense |
| advanced | Easy | Light | Light | Light |
| advanced | Med | Light | Light | Moderate |
| advanced | Hard | Light | Light | Moderate |

Free schedule (12h free): struggling and average students choose Intense whenever 3+ days remain, and Moderate in most near-exam cases. Advanced students move up to Moderate with 7+ days left.

Busy schedule (4h free): Intense is impossible. Struggling students choose Moderate in most cases, average students Moderate or Light, and advanced students Light, or Rest with 1-2 days left. A struggling student on a Hard concept with 1-2 days left and a full calendar is told to Rest.

Patterns:
- More time means a heavier routine, and a freer calendar means a heavier routine.
- Struggling students always study at least as much as advanced students in the same situation.
- Advanced students never choose Intense. They are near the grade ceiling, and their learning per hour is lower.
- Several decisions are near-ties (for example advanced/Easy/Many/Free, where Moderate beats Light by less than 0.01 utility). These are where the sensitivity analysis in Week 12 is most likely to flip the choice.

## Tests

`tests/test_decision.py` checks: the utility table corners; joint-based EU matching marginal-based EU; struggling students with time choose Intense; advanced students never choose Intense; routines never get lighter as time grows; a busier calendar never means more study; struggling students study at least as much as advanced ones; actions that don't fit the free hours are excluded; the free-hours thresholds; ignoring stress never gives Rest; an extreme stress cost gives Rest near the exam; all four actions are used across schedules; a High self-report never leads to a heavier routine than a Low one; a belief-weighted decision matches inference with the belief as prior.
