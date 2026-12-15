# CPT rationale

All values live in `DEFAULT_PARAMS` in `planner/network.py`.

## Interpretation of Action

Action is a daily study routine (Intense 5h, Moderate 2-3h, Light 1h, Rest) that the student is assumed to keep up until the exam. The decision is re-made every day with updated evidence (receding horizon). So Mastery means expected mastery on exam day, and DaysLeft is a parent of Mastery because a routine kept for longer builds more mastery.

## Root nodes

Difficulty, DaysLeft, Action and Schedule are uniform. They are always set as evidence, so their priors do not affect the decisions.

PriorMastery is the student's current mastery. It is uniform by default and set as evidence in the scenario tables. For a real student, its prior is the planner's current belief, built from self-reports (see SelfReport below and replanning.md).

## Mastery (parametric)

Latent score on a 0 to 2 scale (Low=0, Med=1, High=2):

    score = prior + gain[action] * diff_mult[difficulty] * fatigue_mult[fatigue] * prior_mult[prior] * horizon[days]

(The multipliers apply only when gain is positive. Forgetting under Rest is not scaled.)

The score is turned into P(Low, Med, High) with a normal distribution (sigma 0.40) and cut points at 0.5 and 1.5.

- gain per day: Intense 0.65, Moderate 0.40, Light 0.20, Rest -0.05. Gains grow less than proportionally to hours (5h is not 2.5 times as effective as 2h), reflecting diminishing returns within a session. Rest is slightly negative to model forgetting.
- diff_mult: Easy 1.0, Med 0.7, Hard 0.5. Harder concepts take more study for the same gain.
- fatigue_mult: Rested 1.0, Tired 0.6. Tired study is roughly 40% less effective.
- prior_mult: Low 1.3, Med 1.0, High 0.8. A catch-up effect: students starting from low mastery are learning fundamentals, which come quickly per hour, while gains near the ceiling are slower. This follows the usual concave shape of learning curves.
- horizon: Few 1.5, Some 2.0, Many 3.0. These are relative amounts of study time left, not literal day counts, so that a long horizon does not saturate mastery for every action.
- sigma 0.40: enough uncertainty that outcomes are never certain, while each parent still clearly shifts the distribution.

The net effect: with time available, Intense gives the best mastery even after fatigue. Close to the exam, the extra gain is small.

## Stress (parametric, spikes near the exam)

    score = base[days] + busy[schedule] + load[action] * proximity[days] * crowding[schedule] - confidence[prior]

Same normal discretization, sigma 0.45.

- base: Few 0.9, Some 0.5, Many 0.2. The exam itself causes stress as it approaches, even with no studying.
- load: Intense 0.8, Moderate 0.4, Light 0.15, Rest 0.0. Heavier study adds stress.
- proximity: Few 1.6, Some 1.0, Many 0.6. Study load becomes more stressful close to the exam. This multiplier is how the "spike" is modelled, which keeps the utility function itself simple.
- confidence: Low 0.0, Med 0.25, High 0.5. Better-prepared students feel less stress.
- busy: Free -0.1, Normal 0.0, Busy 0.3. A full calendar is stressful in itself.
- crowding: Free 0.8, Normal 1.0, Busy 1.4. The same study load weighs more when it has to be squeezed between other commitments.

## Schedule (root, from the calendar)

Free (10 or more free hours per day), Normal (6 to 10), Busy (under 6), counting free time between 9am and midnight. Free hours are measured from Google Calendar free/busy over the next 30 days (or until the exam, if sooner). The thresholds were recalibrated in Week 11 once the 15-hour study window was fixed, so that a lightly loaded student is Free, a typical student with classes and a part-time job is Normal, and a student with a job on most evenings and weekends is Busy. Uniform prior, always observed. On top of its effect through the network, the decision step removes any action whose daily hours exceed the free hours, so impossible plans are never recommended.

## Fatigue (hand-written base, schedule adjustment)

P(Tired | Action, DaysLeft, Schedule=Normal):

| Action | Few | Some | Many |
|---|---|---|---|
| Intense | 0.45 | 0.60 | 0.70 |
| Moderate | 0.20 | 0.25 | 0.30 |
| Light | 0.08 | 0.10 | 0.10 |
| Rest | 0.05 | 0.05 | 0.05 |

This table is for a Normal schedule. Fatigue builds up the longer a heavy routine is kept, so it rises with DaysLeft for Intense. Rest keeps a small baseline for tiredness from other causes.

For other schedules, the odds of being tired are multiplied by 0.6 (Free) or 2.0 (Busy). Working on odds keeps probabilities valid and leaves the Normal column exactly as written. For example, Intense with Many days left gives P(Tired) = 0.58 (Free), 0.70 (Normal), 0.82 (Busy).

## SelfReport (hand-written)

P(SelfReport | PriorMastery): the student's own rating of their current understanding.

| true mastery | report Low | report Med | report High |
|---|---|---|---|
| Low | 0.75 | 0.20 | 0.05 |
| Med | 0.15 | 0.70 | 0.15 |
| High | 0.05 | 0.20 | 0.75 |

Reports are usually right, otherwise usually one level off. Errors are symmetric (no systematic over- or under-confidence), by design choice. At Med, errors can go either way, so it is the least reliable level. One report moves the belief substantially but does not settle it. Repeated consistent reports do.

SelfReport is a child of PriorMastery (current mastery), not Mastery (exam-day mastery), because a student can only report how well they understand the material now.

## Daily transition (for re-planning)

To roll the belief forward between reports, and to look ahead in day-by-day planning, one day of study uses the Mastery formula with a horizon of 1.0 (`daily_step`) and a narrower spread (`daily_sigma` 0.25), averaged over fatigue. The day's study can be a routine or a number of hours. Hours are interpolated between the routine anchors (0h Rest, 1h Light, 2.5h Moderate, 5h Intense) for both the learning gain and the chance of being tired, capped at the 5h values. The change is one-directional: probability that the noise would move mastery against the direction of the day's gain stays on the current level. One day of Intense moves a Low student to Med with probability 0.43, Moderate 0.25 and Light 0.10 (Med difficulty, Normal schedule). A week of Intense takes a Low student to High about 75% of the time. Rest holds the level with slight forgetting. The daily step is an approximation: the planning horizons are compressed (7+ days counts as 3.0), so a one-day step cannot match them exactly. Daily self-reports correct any drift.

## ExamGrade (hand-written)

P(ExamGrade | Mastery, Stress). Mastery dominates. Moderate stress costs little and high stress costs more, a rough version of the Yerkes-Dodson curve. For example, at High mastery P(High grade) is 0.75 (Low stress), 0.68 (Med) and 0.50 (High).

## Tuning log

- Week 8: Intense gain raised from 0.55 to 0.65, the Tired multiplier from 0.55 to 0.6, and the Hard multiplier from 0.45 to 0.5. With the first values, fatigue cancelled out Intense's extra hours, so Intense never gave a better grade than Moderate and the decision problem was trivial.
- Week 9: difficulty and fatigue multipliers now apply only to positive gains. Before, Rest's negative gain was scaled down for Hard concepts, which meant harder material was forgotten more slowly. A unit test caught this.
- Week 10: horizon for Few raised from 1.0 to 1.5. At 1.0, near-exam study barely changed mastery, so stress dominated and struggling students with 1-2 days left were told to Rest. Since Few covers 1-2 days, 1.5 is a fair relative value.
- Week 10 (revision): added the catch-up multiplier (prior_mult) so struggling students gain more per hour, and added the Schedule node as a parent of Fatigue and Stress, at the user's request. Normal-schedule values are unchanged.
- Week 12: QuizScore (child of Mastery) replaced by SelfReport (child of PriorMastery) at the user's request, with a symmetric noise table. Added the daily transition parameters for belief tracking.
- Week 13: daily transitions accept hours studied (interpolated between routines) and are one-directional. Without that, a struggling student who did no study drifted upward, because noise could only move a Low student up.
- Week 13: daily learning step raised from 0.5 to 1.0 at the user's request, so study visibly raises mastery day to day (a week of Intense from Low reached High only 20% of the time at 0.5).
