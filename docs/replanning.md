# Daily re-planning and sensitivity analysis (Week 12)

## Self-reported understanding

Students rate their own understanding of an exam's material as Low, Med or High, when they add the exam and then whenever they like (ideally daily). The rating enters the network as the SelfReport node, a noisy, unbiased reading of current mastery (PriorMastery). The original design used a quiz score. It was replaced because asking students to rate themselves is simpler to use and needs no quiz content.

## Belief tracking (Bayesian filtering)

For each exam the planner keeps a belief, a distribution over the student's current mastery. Each day:

1. Predict: roll the belief forward one day per day elapsed, using the hours actually studied that day (`daily_transition`, averaged over fatigue). Study hours come from the exam's study blocks in the calendar that have already passed, so they count as done. A day with no study applies slight forgetting.
2. Update: condition on the new self-report, P(PriorMastery | SelfReport) with the predicted belief as prior.
3. Re-plan: the belief becomes the PriorMastery prior for the decision query, and the exam's blocks are rewritten (other items stay put).

Details:
- Expected utility under a belief equals the belief-weighted mix of the expected utility at each known level, because PriorMastery is a root node. The planner uses this exact shortcut. A test confirms it matches inference on a network whose prior is the belief.
- A second report on the same day replaces the first instead of counting twice. The item stores the day's belief from before any report.
- With no new report, planning uses the rolled-forward belief.

Command line:

    python scripts/planner_cli.py add-exam "COSC329 final" --date 2026-12-14 --understanding Low --difficulty Hard
    python scripts/planner_cli.py report cosc329-final --level Med

`report` prints the belief before and after the report, then re-plans only that exam.

## Study time since the last report

Study done since the last report raises the belief before the next report arrives. One day with h hours of study uses the same learning model as the routines, interpolated between them: 0h is Rest (slight forgetting), 1h Light, 2.5h Moderate, 5h Intense, with no extra benefit beyond 5h. Each day's change is one-directional: study can only keep or raise the level, and no study can only keep or lower it.

For example, a student who reported Low and then studied 5h a day for three days starts the next day with a noticeably higher belief than one who skipped those sessions, even before either reports again. Online, the study record comes from the calendar. Offline, the planner assumes the last written plan was followed. The desktop app shows "studied since your last report" for each exam, and the belief for the day of the selected study block (today if none is selected). The CLI's `report` command prints the study logged since the last report.

## Day-by-day planning

The 7-day plan is built one day at a time. Day 1's routine is chosen from the current belief. The belief is then predicted forward by day 1's planned hours, and day 2's routine is chosen from that prediction with one fewer day left, and so on. If a day's best routine does not fit that day's free time, the next best that fits is used (Rest always fits). This replaced the earlier single-routine check, which accepted a routine if it fitted on at least half the days.

The effect is a plan that tapers as predicted mastery rises. An average student on the typical calendar with 10 days to go gets Intense for four days, then Moderate. Each exam block is coloured by its own day's routine, in the app and in Google Calendar.

## Simulation: does re-planning help?

`python scripts/week12_rolling.py` simulates students over a 14-day run-up: 3 starting levels × 2 difficulties × 3 hidden learning speeds (×0.5, ×1, ×1.5 on the learning rate) × 150 students × 4 policies. The planner does not know a student's speed. It sees only noisy self-reports. Every policy faces the same students (same random seeds).

| policy | mean utility | mean grade (0-2) | P(High grade) | study hours |
|---|---|---|---|---|
| fixed: decide on day 1, keep the routine | 61.8 | 1.43 | 0.54 | 58.9 |
| re-plan daily, no new reports | 71.5 | 1.51 | 0.60 | 39.6 |
| re-plan daily with self-reports | 73.7 | 1.55 | 0.62 | 37.6 |
| oracle: knows true mastery | 73.9 | 1.55 | 0.62 | 36.3 |

- Re-planning with reports beats the fixed plan by +11.9 utility per student (95% CI +11.1 to +12.6), with 21 fewer hours of study.
- Most of that gain (+9.6, 95% CI +7.9 to +11.4) comes from re-deciding as the exam approaches. A fixed Intense routine keeps cramming into the final days, where stress is highest.
- Self-reports add a further +2.2 (95% CI +0.6 to +3.9) and close almost all of the remaining gap to the oracle (73.9). They also sharpen the planner's picture of the student: the belief puts 0.95 on the true final level with reports, versus 0.73 without. Fast learners ease off sooner with reports (34.3 vs 39.4 hours).
- By starting level, the gain from re-planning is largest for average students (60.8 to 74.8) and struggling students (53.8 to 66.8), and smallest for advanced students (70.9 to 79.4).
- These numbers were re-run in Week 13 after the one-directional transition change and the faster daily learning step (1.0). Earlier runs had lower utilities for every policy, the same ordering, and a smaller, not clearly significant, benefit from self-reports.

Limitations: the simulated students follow the same model the planner uses, apart from learning speed and report noise. Students always do the planned routine, and only exam-day stress is scored.

Example log (`results/rolling_example.csv`): a struggling, fast-learning student on a Hard concept. One optimistic report on day 2 moves the belief to about 50/50. Consistent Low reports pull it back. When the student really reaches Med on day 9, the plan eases from Intense to Light.

## Sensitivity to the utility weights

`python scripts/week12_sensitivity.py` re-runs the 81 decisions (27 scenarios × 3 schedules) while varying the stress cost (a multiple of the baseline 0/5/15) and the value of a Med grade (baseline 50).

Percent of decisions that differ from baseline:

| stress cost × | Med 30 | Med 40 | Med 50 | Med 60 | Med 70 |
|---|---|---|---|---|---|
| 0 | 30.9 | 28.4 | 27.2 | 28.4 | 28.4 |
| 0.5 | 14.8 | 14.8 | 13.6 | 13.6 | 12.3 |
| 1 | 6.2 | 3.7 | 0.0 | 3.7 | 9.9 |
| 1.5 | 17.3 | 17.3 | 16.0 | 18.5 | 19.8 |
| 2 | 23.5 | 23.5 | 29.6 | 30.9 | 34.6 |
| 3 | 43.2 | 42.0 | 46.9 | 53.1 | 54.3 |
| 4 | 55.6 | 56.8 | 58.0 | 58.0 | 60.5 |

- The value of a Med grade barely matters: changing it by ±20 alters at most 10% of decisions. This supports the simple linear grade scale.
- The stress weight is the parameter that matters. Daily study hours fall smoothly from 3.1 (no stress cost) to 2.6 (baseline) to 1.5 (four times the baseline). Intense recommendations drop from 32 to 9, and Rest rises from 0 to 22. Behaviour is monotonic, with no erratic flips.
- Near the baseline the decisions are moderately robust: a ±25% change in stress cost flips 12 of 81 decisions, mostly near-exam contexts (1-2 days left) and near-ties identified in Week 10. 39 of 81 decisions do not change anywhere between no stress cost and double the baseline.
- The stress weight is effectively a "how hard should I push" setting. It could be exposed to students as a preference.

## Feature freeze

Features are frozen at the end of Week 12:
- Bayesian network with 10 nodes (SelfReport replaced QuizScore). CPTs as in cpt_rationale.md.
- Expected-utility decisions over four routines, with utility grade 0/50/100 minus stress 0/5/15.
- Google Calendar integration: free/busy over 30 days, Schedule evidence, blocks for 7 days, 9am-9pm preferred with evenings when needed, 2+2+1 / 3+2 splits, a placement-based feasibility check.
- Assignments: even spreading with a 1-day buffer, earliest deadline first, per-item re-planning and overrides.
- Daily self-reports with belief tracking, boosted by study time logged since the last report.
- Day-by-day planning within the 7-day window.

Dropped from the original outline at the user's request: learning CPTs from data with Laplace smoothing (BayesianEstimator / K2).
