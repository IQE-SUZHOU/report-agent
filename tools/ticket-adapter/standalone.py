"""PyInstaller entry point for the ticket-adapter console script."""

from ticket_adapter.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
