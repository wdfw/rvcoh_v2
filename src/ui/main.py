"""Open the compiler launcher; programs are selected in the UI."""

import argparse


def main(argv=None) -> int:
    """Validate CLI arguments before loading the graphical launcher."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    from src.ui.launcher import main as launch

    launch()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
