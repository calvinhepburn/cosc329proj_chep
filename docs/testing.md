# Testing

## How to run

    python -m pytest            # all 131 test cases, about 15 s
    python -m pytest -v         # with every test name
    python -m pytest tests/test_decision.py

No Google account or network access is needed. GUI tests run the real window with Qt's offscreen platform, so they also work without a display.

## Testing criteria

There are two levels of testing.

1. **Unit and behaviour tests** (`tests/`): pass or fail. A test passes when all its assertions hold. They check:
   - **Correctness:** the model is valid, every distribution sums to 1, the code matches hand-calculated Bayes rule, and two ways of computing the same quantity agree.
   - **Expected behaviour** that should hold by intuition. For example, more prior mastery never gives a worse predicted grade, a busier calendar never means more study, and advanced students never cram.
   - **Scheduling rules:** the study window, block splits, breaks, evenings used only when needed, and no overlaps.
   - **App and sync behaviour:** drag, delete, self-reports, and that only changed blocks are written.
2. **Model-level evaluation** (`scripts/`): experiments whose results are discussed in the report rather than asserted (see below).

Current status: 131 of 131 test cases pass (Windows 11, Python 3.14.3, pgmpy 1.1.2, PySide6 6.12.1).

## Test data

All test data is generated in code, so nothing needs downloading.

- **Synthetic calendars** (`planner/synthetic.py`): three weekly patterns used as busy time.
  - Light: classes 10am-1pm on weekdays.
  - Typical: classes 9am-2pm on weekdays, a job on Tuesday and Thursday 5-9pm, a Saturday shift 10am-4pm.
  - Heavy: classes 9am-3pm on weekdays, a job Monday to Thursday 5-10pm, weekend shifts 10am-6pm.
- **Fixed dates:** most tests start on Monday 2026-12-07 at 8am in a fixed UTC-8 time zone, so results don't depend on when the tests run.
- **Student profiles:** struggling, average and advanced (PriorMastery Low, Med, High), crossed with difficulty (Easy, Med, Hard), days left (Few, Some, Many) and schedule (Free, Normal, Busy).
- **A fake Google service** (`tests/test_session.py`) records inserts and deletes, so sync is tested without the real API.
- **Temporary item files** (pytest's `tmp_path`), so tests never touch `data/items.json`.

## Test cases

Counts in brackets are the number of cases when a test runs over several inputs.

### `tests/test_network.py`: Bayesian network and inference (19 tests, 27 cases)

| Test | Checks |
|---|---|
| test_model_is_valid | pgmpy `check_model()` passes |
| test_fatigue_independent_of_prior_until_mastery_observed | d-separation: Fatigue and PriorMastery independent, dependent once Mastery is observed |
| test_self_report_independent_of_grade_given_current_mastery | d-separation: SelfReport and ExamGrade independent given PriorMastery |
| test_prior_belief_replaces_uniform_prior | a belief can replace the PriorMastery prior |
| test_distributions_sum_to_one | posteriors of ExamGrade, Mastery, Stress and Fatigue sum to 1 |
| test_invalid_evidence_rejected | an invalid state raises an error |
| test_higher_prior_gives_better_grade (4) | expected grade rises with prior mastery, for every action |
| test_harder_concept_gives_worse_mastery (4) | expected mastery falls with difficulty, for every action |
| test_more_study_more_mastery_when_time_allows (2) | with 3+ days left, more hours mean more mastery |
| test_rest_hurts_grade_when_time_allows | Rest gives a clearly lower grade than Moderate with 7+ days left |
| test_intense_stress_spikes_near_exam | P(high stress) for Intense rises as the exam approaches and exceeds 0.6 |
| test_study_load_adds_stress | heavier routines mean more stress near the exam |
| test_intense_beats_moderate_on_mastery_with_time | guards the tuning that keeps the decision non-trivial |
| test_busy_schedule_raises_fatigue_and_stress (2) | Free < Normal < Busy for tiredness and stress |
| test_normal_schedule_keeps_handwritten_fatigue | the schedule adjustment leaves the hand-set Normal values unchanged |
| test_struggling_students_learn_fastest_per_hour | the catch-up effect: gain over Rest is largest for Low prior mastery |
| test_self_report_updates_current_mastery | a High report raises P(High), a Low report lowers it |
| test_self_report_shifts_predicted_grade | evidence flows from SelfReport up to PriorMastery and down to the grade |
| test_explaining_away_between_mastery_and_stress | learning stress was high lowers the inference that mastery was low |

### `tests/test_decision.py`: utility and expected-utility decisions (16 tests, 29 cases)

| Test | Checks |
|---|---|
| test_utility_table_shape_and_corners | 3×3 utility table with the right best and worst cells |
| test_joint_eu_matches_marginals_for_additive_utility | EU from the joint posterior equals E[grade value] − E[stress cost] |
| test_belief_mixture_matches_network_with_belief_prior | the fast belief-weighted EU equals full inference with the belief as prior |
| test_certain_belief_matches_known_level | a one-hot belief gives the same EU as known mastery |
| test_struggling_student_with_time_studies_intensely (3) | Low prior, 7+ days left: Intense, at every difficulty |
| test_advanced_student_never_crams (9) | High prior never gets Intense |
| test_more_time_means_no_lighter_routine (2) | chosen hours never drop as days left grow |
| test_ignoring_stress_never_picks_rest | with zero stress cost, Rest is never chosen |
| test_extreme_stress_cost_favours_rest_near_exam | with a huge stress cost, Rest is chosen near the exam |
| test_all_actions_used_somewhere | all four routines are chosen in some scenario |
| test_schedule_from_free_hours | free-hour thresholds map to Free, Normal and Busy |
| test_infeasible_actions_excluded | routines needing more hours than are free are not considered |
| test_busier_calendar_never_means_more_study (3) | chosen hours never rise as free time falls |
| test_struggling_students_study_at_least_as_much | a Low prior never studies less than a High prior |
| test_confident_self_report_reduces_study_need | a High self-report never leads to more study than a Low one |
| test_eu_values_are_finite | no NaN or infinite expected utilities |

### `tests/test_belief.py`: belief tracking from self-reports (9 tests, 14 cases)

| Test | Checks |
|---|---|
| test_transition_rows_are_distributions (4) | one-day transitions sum to 1 for every routine |
| test_study_raises_belief_and_rest_holds_it | Intense raises the belief more than Light, and Rest holds it |
| test_update_matches_bayes_rule | the update equals a hand-calculated Bayes rule |
| test_direct_update_matches_network_inference (3) | the fast update equals Variable Elimination on the network |
| test_self_report_is_unbiased_from_uniform | report noise is symmetric |
| test_roll_forward_stops_at_exam | belief prediction stops at the exam date |
| test_second_report_same_day_replaces_first | two reports on one day don't double-count |
| test_report_next_day_predicts_then_updates | the next day's report applies predict, then update |
| test_belief_survives_save_and_load | the belief is saved and loaded intact |

### `tests/test_study_time.py`: study time and day-by-day planning (13 tests, 16 cases)

| Test | Checks |
|---|---|
| test_hours_match_routines_at_anchor_points (4) | hour-based learning equals the routines at 0, 1, 2.5 and 5 hours |
| test_more_hours_more_learning_up_to_five | learning rises with hours and is capped at 5 hours |
| test_study_record_drives_roll_forward | 0 hours < 2.5 hours < 5 hours per day in predicted belief |
| test_calendar_record_overrides_planned_routine | actual logged study is used over the planned routine; no study never raises the belief |
| test_report_after_study_starts_from_boosted_belief | a report starts from the belief boosted by logged study |
| test_hours_since_report | hours since the last report are summed correctly |
| test_offline_falls_back_to_last_planned_hours | offline, the last plan stands in for the study record |
| test_routine_tapers_as_predicted_mastery_rises | day-by-day routines taper while predicted mastery rises |
| test_each_day_uses_a_routine_that_fits | no planned day falls short, and routines that don't fit are skipped |
| test_forced_routine_applies_every_day | a student-forced routine is used on every day |
| test_session_colours_blocks_by_their_day_and_records_draft_hours | each block carries its own day's routine, kept when moved |
| test_belief_path_starts_today_and_follows_the_plan | the per-day belief starts at today's and matches the plan's prediction |
| test_belief_path_reflects_manual_edits | deleting study blocks lowers the predicted belief |

### `tests/test_scheduling.py`: block placement (12 tests, 14 cases)

| Test | Checks |
|---|---|
| test_days_left_state_boundaries | 1-2 days Few, 3-6 Some, 7+ Many; 0 days is an error |
| test_free_intervals_subtracts_busy | free time is computed correctly around overlapping busy events |
| test_intense_on_empty_day_uses_2_2_1_before_9pm | Intense splits into 2+2+1 hours before 9pm with 30-minute breaks |
| test_evening_used_only_when_needed | 9pm-midnight is used only when the blocks don't fit earlier |
| test_two_three_split_when_2_2_1_does_not_fit | falls back to a 2+3 split |
| test_partial_day_reports_shortfall | a day that can't fit everything reports the shortfall |
| test_blocks_never_overlap_busy_or_past | blocks never overlap busy time or start in the past |
| test_rest_schedules_nothing | Rest places no blocks |
| test_example_students_map_to_schedules (3) | light, typical and heavy weeks map to Free, Normal and Busy |
| test_plan_covers_at_most_7_days_and_stops_before_exam | the 7-day window, ending before the exam day |
| test_heavy_calendar_gives_lighter_plan_than_light_calendar | busier weeks get fewer planned hours |
| test_action_that_does_not_fit_most_days_is_skipped | a routine that doesn't fit is replaced |

### `tests/test_items.py`: assignments and multi-item planning (11 tests, 15 cases)

| Test | Checks |
|---|---|
| test_splits_for_hours (5) | hours become 2-hour blocks with a 3-hour alternative |
| test_spread_is_even_on_an_empty_calendar | 8 hours over 4 days = 2 hours a day |
| test_spread_carries_shortfall_forward | a full day's share moves to later days |
| test_assignment_keeps_buffer_day_and_writes_at_most_7_days | the last day before the due date is left free; 7-day write limit |
| test_assignment_due_tomorrow_uses_today | no buffer when there's no room for one |
| test_unplaceable_hours_are_reported | work that can't fit is reported |
| test_items_planned_earliest_deadline_first_without_overlap | earliest deadline first, no overlaps |
| test_replanning_one_item_leaves_others_untouched | per-item re-planning works around the other items |
| test_completed_hours_reduce_assignment_work | passed work blocks reduce the remaining hours |
| test_past_items_are_skipped | items whose date has passed aren't planned |
| test_items_round_trip_and_unique_ids | saving and loading; unique ids |

### `tests/test_session.py`: draft and Google sync (7 tests)

| Test | Checks |
|---|---|
| test_replan_fills_draft_for_every_item | re-planning fills the draft without conflicts |
| test_replanning_one_item_keeps_the_others | other items' blocks stay put |
| test_manual_edits_are_overwritten_by_replan | the agreed rule: re-planning replaces manual edits |
| test_moving_onto_busy_time_is_flagged | overlaps are detected |
| test_changes_diff_against_synced | only differences from Google are reported |
| test_sync_writes_only_changes_and_tags_blocks | sync sends only changed blocks, tagged by item (fake service) |
| test_offline_session_refuses_to_sync | offline mode can't write to Google |

### `tests/test_gui.py`: desktop app (9 tests)

| Test | Checks |
|---|---|
| test_blocks_round_trip_through_screen_coordinates | a block's screen position maps back to exactly its times |
| test_drag_signal_updates_draft_and_flags_overlap | dragging updates the draft |
| test_delete_selected_block | Delete removes the selected block |
| test_assignment_hides_exam_controls | the right controls show for exams and assignments |
| test_record_understanding_saves_and_replans | a self-report is saved and re-plans the exam |
| test_push_slider_changes_stress_cost | the slider scales the stress cost |
| test_sync_disabled_offline | Sync is disabled offline |
| test_belief_shows_the_selected_blocks_day | the belief panel follows the selected block's day |
| test_pinned_clock_drives_the_app | the demo clock sets the app's date and time |

## Model-level evaluation

These experiments evaluate the planner's behaviour as a whole. Their results are discussed in the write-ups and the report, not asserted as tests. All use fixed seeds and dates, so they reproduce exactly.

| Experiment | Script | Data | What is measured |
|---|---|---|---|
| Inference test cases | `week9_queries.py` | 3 profiles × 3 difficulties × 3 horizons × 4 actions (108 cases) | Predicted grade and stress; self-report and explaining-away queries |
| Decision grid | `week10_decisions.py` | 27 scenarios × 3 schedules | Chosen routine, and the margin to the runner-up |
| Calendar scenarios | `week11_scenarios.py` | 3 profiles × 3 difficulties × exam in 2/5/10 days × 3 sample weeks (81) | Routine, planned hours, evening hours, shortfall |
| Re-planning simulation | `week12_rolling.py` | 2,700 simulated students × 4 policies over 14 days, hidden learning speed, noisy self-reports | Utility, grade, study hours, belief accuracy; paired differences with 95% CIs |
| Sensitivity analysis | `week12_sensitivity.py` | 81 decisions under 35 utility settings, plus a fine stress sweep | Share of decisions changed, mix of routines, flip points |

## Bugs found by testing and fixed

| Bug | Found by | Fix |
|---|---|---|
| Forgetting was scaled by difficulty, so harder material was forgotten more slowly | test_harder_concept_gives_worse_mastery | Multipliers apply only to positive gains |
| Fatigue cancelled Intense's extra hours, so Intense never beat Moderate | inference test cases | Re-tuned three parameters, now guarded by a test |
| An average-hours feasibility check let Intense through on a heavy calendar, 12 hours short | scenario simulation | Check actual block placement per day |
| Trying every ordering of many blocks hung the tests (3.6 million orderings) | test run time-out | Distinct orderings only |
| No study made a struggling student's belief drift upward | test_calendar_record_overrides_planned_routine | One-directional daily transitions |
| The calendar view was wider than its panel, cutting off the weekend | offscreen screenshot | Day width and hour height scale to the window |
| The Reload button disappeared on some runs | app run headlessly in the test runner | Always create the button |
