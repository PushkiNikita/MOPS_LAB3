"""Запуск веб-интерфейса на конфигурации ТОР без настройки PYTHONPATH.

Использование:
    python run_tor_web.py
    python run_tor_web.py --host 0.0.0.0 --port 8080
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orderproc.webapp import main

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.exit(main(["--config", str(here / "config_tor")]))
