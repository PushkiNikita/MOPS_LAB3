"""Запуск веб-интерфейса без настройки PYTHONPATH.

Использование:
    python run_web.py
    python run_web.py --host 127.0.0.1 --port 8000
"""

import sys
from pathlib import Path

# Добавляем src/ в пути поиска модулей, чтобы работал пакет orderproc.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orderproc.webapp import main

if __name__ == "__main__":
    sys.exit(main())
