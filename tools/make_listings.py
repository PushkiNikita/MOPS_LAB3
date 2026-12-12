"""Формирование текстовых листингов для отчёта 3-2 в UTF-8.

Запускает pytest и демонстрацию журнала ТОР во внешних процессах с
PYTHONIOENCODING=utf-8, сохраняя вывод в order_approval/report_tests.txt и
order_approval/report_tor_demo.txt. Обходит проблему кодировки консоли Windows.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORDER = HERE.parent / "order_approval"

ENV = dict(os.environ)
ENV["PYTHONIOENCODING"] = "utf-8"
ENV["PYTHONPATH"] = str(ORDER / "src")


def run(args: list[str]) -> str:
    proc = subprocess.run(args, cwd=str(ORDER), env=ENV, capture_output=True)
    return proc.stdout.decode("utf-8", errors="replace") + proc.stderr.decode(
        "utf-8", errors="replace"
    )


def main() -> int:
    tests = run([sys.executable, "-m", "pytest", "-q", "tests"])
    (ORDER / "report_tests.txt").write_text(tests, encoding="utf-8")

    demo = run([sys.executable, "-m", "orderproc.cli", "--config", "config_tor",
                "--file", "demo/tor_commands.jsonl", "--log", "tor_log.jsonl"])
    (ORDER / "report_tor_demo.txt").write_text(demo, encoding="utf-8")

    print("report_tests.txt, report_tor_demo.txt, tor_log.jsonl перезаписаны в UTF-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
