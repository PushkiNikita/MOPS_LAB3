import sys
from pathlib import Path

# Делаем пакет src/orderproc импортируемым при запуске тестов без установки.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
