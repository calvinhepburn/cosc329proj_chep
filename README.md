# COSC329 Study Planner

A decision-support tool that plans exam study and assignment work into a student's Google Calendar. A Bayesian network (pgmpy) models the student's mastery, fatigue and stress. The planner picks each day's study routine by maximum expected utility, places the blocks around the student's existing events, and updates its belief about the student's mastery from daily self-reports and the study logged in the calendar.

Contents: [Quick start](#quick-start) · [Features and status](#features-and-status) · [File structure](#file-structure) · [Running everything](#running-everything) · [Testing](#testing) · [Known issues and limitations](#known-issues-and-limitations)

## Quick start

Tested on Windows 11 with Python 3.14.3, pgmpy 1.1.2 and PySide6 6.12.1.

    pip install -r requirements.txt
    python -m pytest                     # 131 test cases, about 15 s
    python -m gui --offline typical      # desktop app on a sample week, no Google account needed

The offline mode, all tests and all experiment scripts run without Google access. Only the live calendar features need the setup below.

### Google Calendar setup (optional)

The live calendar features need your own OAuth client from Google Cloud Console. This takes about 10 minutes and is free. Menu names can shift slightly as Google updates the console.

1. **Create a project.** Go to [console.cloud.google.com](https://console.cloud.google.com), sign in with the Google account whose calendar you want to use, open the project picker at the top of the page, and choose **New Project**. Any name works, for example `study-planner`. Make sure the new project is selected before continuing.
2. **Enable the Calendar API.** Go to **APIs & Services → Library**, search for **Google Calendar API**, open it and click **Enable**.
3. **Configure the OAuth consent screen.** Go to **APIs & Services → OAuth consent screen** (in newer consoles: **Google Auth Platform → Branding / Audience**).
   - User type: **External**.
   - App name: anything, for example `Study Planner`. Use your own email for the support and developer contact addresses.
   - Scopes: none need adding here, since the app requests its scope at sign-in.
   - Publishing status: leave it in **Testing**.
   - **Test users:** add the Google account you will sign in with. Only listed test users can sign in to an app in Testing mode.
4. **Create the OAuth client.** Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID** (or **Google Auth Platform → Clients → Create client**). Choose application type **Desktop app**, give it any name and click **Create**.
5. **Download the credentials.** In the dialog that appears, click **Download JSON**. Rename the file to `credentials.json` and put it in the project root, next to this README.
6. **Sign in and test.** Run:

       python scripts/calendar_smoke_test.py

   A browser window opens. Choose the test-user account. Google warns that the app isn't verified, which is expected for a personal Testing-mode app: click **Continue**, then allow calendar access. The script saves `token.json`, creates a calendar named **Study Planner** and adds a one-hour test event tomorrow at 10am. You can delete that event.

After this, `python -m gui` and `scripts/planner_cli.py` use your calendar. Busy time is read from every calendar shown in your Google Calendar view, and study blocks are written only to the separate Study Planner calendar.

Notes:
- `credentials.json`, `token.json` and `data/` are git-ignored. Never commit them.
- In Testing mode, sign-ins expire after about 7 days. If the app reports that Google is unreachable, or the CLI fails to authorize, delete `token.json` and run the smoke test again.
- The app asks for the scope `https://www.googleapis.com/auth/calendar`, which lets it read free/busy times and manage the Study Planner calendar.

## Features and status

Status against the original weekly plan:

| Week | Planned | Status |
|---|---|---|
| 8 | Variables, network structure, CPTs with written rationale, repo, one calendar test event | Done. 10-node network, rationale in `docs/cpt_rationale.md` |
| 9 | Build in pgmpy, `check_model()`, query variables, Variable Elimination test cases | Done. `docs/inference.md` |
| 10 | Four actions, utility U(grade, stress), expected utility per action, unit tests | Done. `docs/utility.md` |
| 11 | Read free slots, write chosen blocks, scenario simulations | Done. `docs/calendar_integration.md` |
| 12 | Rolling multi-day re-planning | Done, extended: daily self-reports with Bayesian belief tracking, study time logged in the calendar, day-by-day look-ahead planning. `docs/replanning.md` |
| 12 | Learn 1-2 CPTs from a CSV with Laplace smoothing | Dropped (scope decision) |
| 12 | Sensitivity analysis on utility weights | Done. `docs/replanning.md` |
| 13 | Presentation with live demo and results | Done. Desktop app demo and slide deck |
| 14 | Final write-up | In progress |

Changes from the original plan:
- ExamSuccess (pass/fail) became ExamGrade (Low/Med/High).
- The planned QuizScore evidence node became SelfReport: students rate their own understanding instead of taking a quiz.
- The optional Streamlit demo became a PySide6 desktop app with an editable week calendar.
- Google Calendar only (no Outlook or .ics export).

Added beyond the original plan:
- A Schedule node, measured from calendar free time, that affects fatigue and stress, plus a check that a routine's blocks fit each day.
- Assignment scheduling: a due date and an hours estimate, spread evenly with a one-day buffer.
- Several exams and assignments planned together, earliest deadline first, and re-planning of a single item without disturbing the others.
- A command-line tool, an editable draft that syncs only changed blocks to Google, and a demo clock (`--now`).

## File structure

| Path | Feature it implements |
|---|---|
| `planner/network.py` | Bayesian network: states, structure, all CPTs and their parameters, one-day learning transition |
| `planner/inference.py` | Variable Elimination queries (pgmpy), with caching |
| `planner/decision.py` | Actions, utility table U(grade, stress), expected utility, choosing the best routine |
| `planner/belief.py` | Belief tracking: predict one day of study, update on a self-report |
| `planner/scheduling.py` | Placing study and work blocks around busy time: window, block splits, breaks, evening rule (no API calls) |
| `planner/planner.py` | End-to-end planning: day-by-day exam plans, assignment spreading, earliest-deadline-first ordering |
| `planner/items.py` | The list of exams and assignments (`data/items.json`) and each exam's belief |
| `planner/session.py` | The editable draft used by the app, and syncing only changed blocks |
| `planner/calendar_client.py` | Google Calendar API: sign-in, free/busy, tagged events, deleting and writing blocks |
| `planner/synthetic.py` | Light, typical and heavy sample weeks for offline use and experiments |
| `planner/simulate.py` | Simulated students for evaluating re-planning |
| `planner/clock.py` | The app's clock, which can be fixed for demos |
| `gui/` | Desktop app: `week_view.py` (draggable calendar), `main_window.py`, `dialogs.py`, `__main__.py` |
| `scripts/` | Command-line tool, calendar smoke test, network diagram, and one script per experiment |
| `tests/` | Automated tests (see [Testing](#testing) and `docs/testing.md`) |
| `results/` | CSV outputs of the experiment scripts |
| `docs/` | Design write-ups and the network diagram (`network.png`) |

## Running everything

Desktop app:

    python -m gui                              # your Google Calendar
    python -m gui --offline light|typical|heavy  # a sample week
    python -m gui --now "2026-11-30 17:13"     # fix the app's clock (combine with either)

In the app, add exams and assignments on the right. Drag blocks to move them, drag a block's bottom edge to resize it, and press Delete to remove the selected block. Select an exam to record today's understanding, force a routine or re-plan it. Nothing reaches Google until you press Sync.

Command-line tool (uses Google Calendar):

    python scripts/planner_cli.py add-exam "COSC329 final" --date 2026-12-14 --understanding Low --difficulty Hard
    python scripts/planner_cli.py add-assignment "Lab 5" --due 2026-12-08 --hours 6
    python scripts/planner_cli.py plan --dry-run        # show the plan without writing
    python scripts/planner_cli.py report cosc329-final --level Med
    python scripts/planner_cli.py update cosc329-final --action Moderate   # or --action auto
    python scripts/planner_cli.py list
    python scripts/planner_cli.py remove lab-5

Reproducing the results (no Google access needed). Each script prints its tables and writes CSVs to `results/`:

| Script | Output | Write-up |
|---|---|---|
| `python scripts/week9_queries.py` | `grade_queries.csv` | `docs/inference.md` |
| `python scripts/week10_decisions.py` | `decisions.csv` | `docs/utility.md` |
| `python scripts/week11_scenarios.py` | `scenarios.csv` | `docs/calendar_integration.md` |
| `python scripts/week12_rolling.py` | `rolling.csv`, `rolling_example.csv` | `docs/replanning.md` |
| `python scripts/week12_sensitivity.py` | `sensitivity_grid.csv`, `sensitivity_stress.csv` | `docs/replanning.md` |
| `python scripts/draw_network.py` | `docs/network.png` | |

The simulations use fixed random seeds and a fixed start date, so they reproduce exactly.

## Testing

    python -m pytest

All 131 test cases (96 test functions in 8 files) pass. The criterion for a test is a passing assertion. The tests check the model's structure and probabilities, behaviour that should hold by intuition (for example "a busier calendar never means more study"), the block placement rules, and the app's main actions. `docs/testing.md` lists every test, what it checks and the data it uses. The model-level evaluation (the simulation and sensitivity experiments) is described there too.

## Known issues and limitations

There are no known open bugs. Bugs found during development and fixed are listed in `docs/testing.md`.

Limitations:
- **Hand-set probabilities.** The CPTs are hand-crafted from reasoning, not learned from data. Results show what the model implies, not measured student outcomes.
- **Sign-in expiry.** Google sign-ins in Testing mode expire after about 7 days. If Google can't be reached, the app falls back to the offline sample week.
- **Study assumed done.** Passed study blocks count as study done. The app can't tell a skipped session from a completed one.
- **Offline history.** In offline mode there's no calendar history, so the planner assumes the last plan was followed.
- **Day-level tracking.** A report made after studying on the same day counts that study from the next day.
- **Manual edits.** Re-planning an item replaces manual edits to its blocks (by design).
- **Time zones.** The computer's time zone is assumed to match the calendar's. Daylight-saving changes inside the planning window are not handled.
- **Platform.** Tested only on Windows 11 with Python 3.14. pgmpy prints a harmless FutureWarning on import.
