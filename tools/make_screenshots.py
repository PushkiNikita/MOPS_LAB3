"""Отрисовка «скриншотов консоли» для отчёта 3-2.

Берёт текстовые листинги (вывод pytest и демонстрации журнала ТОР, фрагмент
JSONL-журнала) и рисует их на тёмном фоне моноширинным шрифтом — как окно
терминала. Файлы сохраняются в report/screenshots/*.png.

Только для оформления отчёта; к работе самой системы отношения не имеет.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPORT = HERE.parent / "report"
SHOTS = REPORT / "screenshots"
ORDER = HERE.parent / "order_approval"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\lucon.ttf",
    r"C:\Windows\Fonts\cour.ttf",
]

BG = (24, 26, 33)
FG = (222, 226, 233)
BAR = (44, 48, 58)
TITLE = (198, 205, 216)
ACCENT = (120, 200, 140)
WARN = (235, 190, 120)
ERR = (235, 130, 130)
DIM = (150, 160, 176)


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def color_for(line: str) -> tuple:
    if line.startswith("[OK ]") or line.startswith("[OK]"):
        return ACCENT
    if line.startswith("[ОТКАЗ]"):
        return WARN
    if line.startswith("[ОШИБКА]"):
        return ERR
    if line.startswith("$") or line.startswith("PS "):
        return TITLE
    if "~ " in line or line.strip().startswith("~ "):
        return ACCENT
    if line.strip().startswith("event "):
        return DIM
    return FG


def render(title: str, lines: list[str], out: Path, font_size: int = 19) -> None:
    font = load_font(font_size)
    title_font = load_font(int(font_size * 0.95))
    pad = 18
    line_h = int(font_size * 1.45)
    bar_h = int(font_size * 2.1)

    tmp = Image.new("RGB", (10, 10))
    d = ImageDraw.Draw(tmp)
    widths = [d.textlength(ln, font=font) for ln in lines] or [0]
    text_w = max([int(w) for w in widths] + [int(d.textlength(title, font=title_font))])
    width = max(720, text_w + pad * 2 + 40)
    height = bar_h + pad * 2 + line_h * max(1, len(lines))

    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, width, bar_h], fill=BAR)
    for i, color in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        cx = pad + i * 24
        draw.ellipse([cx, bar_h // 2 - 7, cx + 14, bar_h // 2 + 7], fill=color)
    draw.text((pad + 90, bar_h // 2 - font_size * 0.6), title, font=title_font, fill=TITLE)

    y = bar_h + pad
    for ln in lines:
        draw.text((pad, y), ln, font=font, fill=color_for(ln))
        y += line_h
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(f"saved {out}")


def read_lines(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return [ln.rstrip() for ln in text.splitlines()]


def main() -> int:
    # 1. Результаты тестов (без блока предупреждений).
    raw = read_lines(ORDER / "report_tests.txt")
    lines = ["$ python -m pytest -q", ""]
    for ln in raw:
        if "warnings summary" in ln:
            break
        if ln.strip():
            lines.append(ln)
    summary = [ln for ln in raw if " passed" in ln]
    passed = ""
    if summary:
        lines.append("")
        lines.append(summary[-1].strip())
        m = re.search(r"(\d+)\s+passed", summary[-1])
        passed = f" ({m.group(1)} шт.)" if m else ""
    render(f"pytest — тесты системы{passed}", lines, SHOTS / "tests.png")

    # 2. Демонстрация журнала ТОР (строки 1 и 4 — плановое ТО и ремонт со сбоем).
    demo = read_lines(ORDER / "report_tor_demo.txt")
    render("python run_tor_demo.py — журнал ТОР", demo, SHOTS / "demo.png")

    # 3. Фрагмент JSONL-журнала: плановое ТО и событие начала ревизии.
    log = read_lines(ORDER / "tor_log.jsonl")
    fragment = []
    for ln in log:
        fragment.append(ln)
        if len(fragment) >= 9:
            break
    render(
        "tor_log.jsonl — команды, события и замеры",
        ["$ Get-Content tor_log.jsonl | Select-Object -First 9", ""] + fragment,
        SHOTS / "log.png",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
