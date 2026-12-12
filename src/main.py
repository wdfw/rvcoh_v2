"""Project entry point; delegate startup to the UI entry point."""


def main(argv=None) -> int:
    """Let the UI own command-line handling and window startup."""
    from src.ui.main import main as ui_main

    return ui_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
