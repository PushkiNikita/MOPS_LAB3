"""Запуск демонстрационного сценария из файла без настройки PYTHONPATH.

Использование:
    python run_demo.py [demo/commands.jsonl] [log.jsonl]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orderproc.cli import main

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    commands = here / "demo" / "commands.jsonl"
    log = here / "demo_log.jsonl"
    sys.exit(main(["--file", str(commands), "--log", str(log)]))
