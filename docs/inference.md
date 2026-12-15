# Inference task (Week 9)

All queries use exact inference with Variable Elimination (`planner/inference.py`).

## Queries

1. Predictive, used by the decision step:
   P(ExamGrade, Stress | PriorMastery, Difficulty, DaysLeft, Schedule, Action).
   Run once per candidate action. The joint over grade and stress is what expected utility needs (Week 10).
2. Diagnostic, used by daily re-planning:
   P(PriorMastery | SelfReport).
   The student's self-rated understanding is a noisy reading of their current mastery. With a uniform prior, a report of Low gives 0.79 / 0.16 / 0.05 over Low / Med / High. In daily use the prior is yesterday's belief rolled forward one day (see replanning.md).
3. Predictive with diagnostic evidence:
   P(ExamGrade | SelfReport, Difficulty, DaysLeft, Schedule, Action).
   Evidence flows up from SelfReport to PriorMastery and back down to the grade. For a Hard concept with Some days and Moderate study, P(High grade) is 0.19, 0.40 and 0.63 for reports of Low, Med and High.
4. Intercausal (explaining away), shown for the report:
   P(Mastery | ExamGrade=Low) compared with P(Mastery | ExamGrade=Low, Stress=High).
   Mastery and Stress are both parents of ExamGrade. Learning that stress was high partly explains a low grade, so the belief that mastery was low drops from 0.60 to 0.48.

Student profiles map to PriorMastery: struggling = Low, average = Med, advanced = High. In the scenario tables the profile is set as known evidence. For a real student the level is unknown and comes from self-reports.

(Week 12: the QuizScore node from the original design was replaced by SelfReport, at the user's request. Students report their own understanding rather than taking a quiz.)

## Results

`python scripts/week9_queries.py` writes all 108 cases (3 profiles × 3 difficulties × 3 horizons × 4 actions) to `results/grade_queries.csv`.

Expected grade on a 0 (Low) to 2 (High) scale, Med difficulty, Normal schedule:

| profile | days left | Intense | Moderate | Light | Rest |
|---|---|---|---|---|---|
| struggling | Few | 0.67 | 0.60 | 0.50 | 0.39 |
| struggling | Some | 0.89 | 0.79 | 0.60 | 0.41 |
| struggling | Many | 1.20 | 1.03 | 0.75 | 0.42 |
| average | Few | 1.16 | 1.18 | 1.13 | 0.99 |
| average | Some | 1.40 | 1.35 | 1.22 | 1.01 |
| average | Many | 1.59 | 1.52 | 1.33 | 0.99 |
| advanced | Few | 1.46 | 1.60 | 1.63 | 1.60 |
| advanced | Some | 1.64 | 1.68 | 1.68 | 1.61 |
| advanced | Many | 1.70 | 1.71 | 1.70 | 1.60 |

Patterns:
- Struggling students gain the most from heavy study, as long as there is time.
- Close to the exam, Intense lowers the expected grade for average and advanced students, because the stress it causes outweighs its small mastery gain.
- Advanced students are already near the ceiling, so Light study is about as good as anything and Rest costs little.
- These numbers count grade only. The stress penalty in the utility (Week 10) pushes further away from Intense.

## Tests

`python -m pytest` runs the network checks in test_network.py (plus the decision tests in test_decision.py): model validity, d-separation facts, distributions summing to one, monotonic effects of prior, difficulty and study load, the stress spike near the exam, self-report updates, and explaining away.
