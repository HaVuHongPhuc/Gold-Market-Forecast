"""Convenient repository-root launcher for Gold Market Forecast."""

from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parent
SOURCE_ROOT = PROJECT_ROOT / "src"
sys.path.insert(0, str(SOURCE_ROOT))

from gold_forecast.main import main


if __name__ == "__main__":
    command_args = sys.argv[1:]
    if not command_args or command_args[0].startswith("-"):
        command_args = ["customer", *command_args]
    raise SystemExit(main(command_args))
