"""Launch the study planner desktop app:  python -m gui  [--offline light|typical|heavy] [--now 'YYYY-MM-DD HH:MM']"""

import argparse
import sys
import warnings
from datetime import datetime

warnings.filterwarnings("ignore", category=FutureWarning)

from PySide6.QtWidgets import QApplication

from gui.main_window import MainWindow
from planner import clock


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", choices=["light", "typical", "heavy"], help="start with a synthetic week")
    ap.add_argument("--now", metavar="'YYYY-MM-DD HH:MM'",
                    help="pin the app's clock to this local time (for demos)")
    args = ap.parse_args()
    if args.now:
        clock.set_now(datetime.strptime(args.now, "%Y-%m-%d %H:%M"))
    source = f"Offline: {args.offline} week" if args.offline else "Google Calendar"

    app = QApplication(sys.argv)
    app.setApplicationName("Study Planner")
    window = MainWindow(source)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
