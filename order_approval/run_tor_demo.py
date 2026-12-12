"""Запуск демонстрационного сценария по журналу ТОР (вариант 3) без PYTHONPATH.

Использование:
    python run_tor_demo.py [config_tor] [demo/tor_commands.jsonl] [tor_log.jsonl]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orderproc.cli import main

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    config = here / "config_tor"
    commands = here / "demo" / "tor_commands.jsonl"
    log = here / "tor_log.jsonl"
    sys.exit(main(["--config", str(config), "--file", str(commands), "--log", str(log)]))
