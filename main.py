"""Entry point for the F.R.I.D.A.Y. desktop agent."""

from __future__ import annotations

import sys
from PySide6.QtWidgets import QApplication

from friday.config import FridayConfig
from friday.ui import FridayHUD


def main() -> int:
    """Launch the F.R.I.D.A.Y. floating HUD."""
    app = QApplication(sys.argv)
    hud = FridayHUD(FridayConfig())
    hud.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
