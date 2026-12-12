"""Render pygame launcher previews for manual inspection."""

from pathlib import Path

from docs.capture_launcher import main

if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1] / "reference/ui_launcher_checks")
