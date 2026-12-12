"""Запуск графического интерфейса без настройки PYTHONPATH.

Использование:
    python run_gui.py
"""

import sys
from pathlib import Path

# Добавляем src/ в пути поиска модулей, чтобы работал пакет orderproc.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orderproc.gui import main

if __name__ == "__main__":
    main()
