"""Интерактивный запуск лабораторной работы 3-2 — без ввода команд вручную.

Достаточно запустить этот файл (или start.bat в корне проекта) и выбрать пункт
меню. Скрипт сам выставляет PYTHONPATH на src/ и кодировку UTF-8, поэтому
команды вида `python -m orderproc.cli ...` вводить не нужно.

Запуск:
    python launch.py            # меню
    python launch.py demo       # сразу: демонстрация журнала ТОР
    python launch.py tests      # сразу: автотесты
    python launch.py web        # сразу: веб-интерфейс
    python launch.py report     # сразу: пересобрать отчёт
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent      # order_approval/
ROOT = HERE.parent                          # корень проекта
TOOLS = ROOT / "tools"
SRC = HERE / "src"

# Общее окружение для дочерних процессов: UTF-8 и путь к пакету orderproc.
ENV = dict(os.environ)
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["PYTHONPATH"] = str(SRC)


def _run(args: list[str], cwd: Path = HERE) -> None:
    """Запустить дочерний процесс в нужном каталоге."""
    print(f"\n> {' '.join(args)}\n" + "-" * 60)
    subprocess.run([sys.executable, *args], cwd=str(cwd), env=ENV)


# --- отдельные действия -------------------------------------------------------

def tor_demo() -> None:
    """Демонстрация сценария журнала ТОР → tor_log.jsonl."""
    _run(["-m", "orderproc.cli", "--config", "config_tor",
          "--file", "demo/tor_commands.jsonl", "--log", "tor_log.jsonl"])


def compat_demo() -> None:
    """Демонстрация взаимодействия процессов 3-1-2 (совместимость)."""
    _run(["-m", "orderproc.cli", "--demo", "--log", "demo_log.jsonl"])


def tests() -> None:
    """Автотесты pytest."""
    _run(["-m", "pytest", "-q", "tests"])


def web() -> None:
    """Веб-интерфейс на конфигурации ТОР (остановка — Ctrl+C)."""
    _run(["-m", "orderproc.webapp", "--config", "config_tor"])


def smoke() -> None:
    """Проверка веб-API без браузера."""
    _run([str(TOOLS / "smoke_web.py")], cwd=ROOT)


def listings() -> None:
    """Обновить текстовые листинги для отчёта (тесты и демонстрация)."""
    _run([str(TOOLS / "make_listings.py")], cwd=ROOT)


def screenshots() -> None:
    """Обновить «скриншоты консоли» для отчёта."""
    _run([str(TOOLS / "make_screenshots.py")], cwd=ROOT)


def report_docx() -> None:
    """Собрать DOCX-отчёт (использует готовые диаграммы и скриншоты)."""
    _run([str(TOOLS / "make_report.py")], cwd=ROOT)


def report_all() -> None:
    """Полная пересборка отчёта: листинги → скриншоты → DOCX."""
    listings()
    screenshots()
    report_docx()


MENU: list[tuple[str, str, object]] = [
    ("demo", "Демонстрация журнала ТОР (пишет tor_log.jsonl)", tor_demo),
    ("tests", "Автотесты (pytest)", tests),
    ("web", "Веб-интерфейс на конфигурации ТОР", web),
    ("compat", "Демонстрация 3-1-2 (совместимость)", compat_demo),
    ("smoke", "Проверка веб-API (smoke-тест)", smoke),
    ("listings", "Отчёт: обновить листинги", listings),
    ("screens", "Отчёт: обновить скриншоты", screenshots),
    ("report", "Отчёт: собрать DOCX", report_docx),
    ("report-all", "Отчёт: пересобрать полностью", report_all),
]

BY_KEY = {key: fn for key, _title, fn in MENU}


def interactive() -> int:
    # Русский текст в консоли Windows: переключаем вывод на UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    while True:
        print("\n" + "=" * 60)
        print("  МОиПС, задание 3-2 — журнал ТОР (вариант 3)")
        print("=" * 60)
        for i, (key, title, _fn) in enumerate(MENU, 1):
            print(f"  {i:>2}. {title}   [{key}]")
        print("   0. Выход")
        try:
            choice = input("\nВыберите пункт: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if choice in ("0", "", "q", "exit", "выход"):
            return 0
        # Принимаем и номер, и ключ.
        fn = None
        if choice.isdigit() and 1 <= int(choice) <= len(MENU):
            fn = MENU[int(choice) - 1][2]
        elif choice in BY_KEY:
            fn = BY_KEY[choice]
        if fn is None:
            print("Нет такого пункта.")
            continue
        try:
            fn()
        except KeyboardInterrupt:
            print("\nПрервано.")
        except Exception as exc:  # не роняем меню из-за одного действия
            print(f"\nОшибка: {type(exc).__name__}: {exc}")


def main(argv: list[str]) -> int:
    if not argv:
        return interactive()
    key = argv[0]
    if key in BY_KEY:
        BY_KEY[key]()
        return 0
    print(f"Неизвестное действие '{key}'. Доступны: {', '.join(BY_KEY)}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
