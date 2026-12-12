"""Интерфейс командной строки.

Примеры:
    python -m orderproc.cli --command "{\"type\":\"start\",\"user\":\"kuznetsov\",\"object\":\"so-1\"}"
    python -m orderproc.cli --file ../demo/commands.jsonl
    python -m orderproc.cli --demo

Журнал пишется в JSONL. Записи команд имеют kind=command, записи обработки
событий — kind=event (задание 3-1-2).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audit import open_jsonlines_log
from .loader import build_engine, load_configuration
from .service import ProcessService

# Каталог конфигурации по умолчанию: <repo>/config
DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config"


def _print_entry(entry: dict) -> None:
    result = entry.get("result")
    mark = {"accepted": "OK ", "rejected": "ОТКАЗ", "error": "ОШИБКА"}.get(result, "?")
    before = entry.get("state_before")
    after = entry.get("state_after")
    reason = entry.get("reason") or ""

    if entry.get("kind") == "event":
        text = (
            f"[{mark}] event {entry.get('event')} "
            f"{entry.get('source')} -> {entry.get('object')} "
            f"(cause {entry.get('cause')})  {before} -> {after}"
        )
    else:
        cmd = entry.get("command", {})
        cmd_type = cmd.get("type")
        action = cmd.get("action", "")
        user = entry.get("user")
        obj = entry.get("object")
        text = (
            f"[{mark}] {entry.get('id')} {cmd_type} {user} {obj}"
            + (f" {action}" if action else "")
            + f"  {before} -> {after}"
        )
    meta = entry.get("meta")
    if meta:
        text += "  | meta: " + ", ".join(f"{k}={v}" for k, v in meta.items())
    for change in entry.get("changes", []):
        text += (
            f"\n            ~ {change['object']}.{change['param']}: "
            f"{change['before']} -> {change['after']}"
        )
    if reason:
        lines = str(reason).split("\n")
        text += f"  | {lines[0]}"
        for extra in lines[1:]:
            text += f"\n            {extra}"
    print(text)


def run_demo(service: ProcessService) -> None:
    """Демонстрация взаимодействия процессов (задание 3-1-2)."""
    commands = [
        # --- 1. Согласование через условие: отказ зависимого перехода, затем
        #     успех после изменения связанного процесса и повторной команды.
        {"type": "start", "user": "kuznetsov", "object": "so-1"},
        {"type": "start", "user": "fedorov", "object": "firm-1"},
        # Заказчик ещё в checking -> submit заказа отклоняется (условие ложно).
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"},
        # Проверяющий одобряет заказчика.
        {"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"},
        # Менеджер повторяет команду -> заказ переходит в ready (условие выполнено).
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"},
        # --- 2. Взаимодействие через событие: пока заказ в ready, повторная
        #     проверка заказчика порождает customer_changed и автоматически
        #     возвращает заказ из ready в preparing.
        {"type": "action", "user": "fedorov", "object": "firm-1", "action": "revise"},
        # Заказчик снова одобрен, заказ повторно отправлен и подтверждён.
        {"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"},
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"},
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "confirm"},
        # --- 3. Отказ доставки незапущенному получателю: источник не откатывается.
        #     Процесс firm-2 запущен, процесс so-2 — нет.
        {"type": "start", "user": "fedorov", "object": "firm-2"},
        {"type": "action", "user": "fedorov", "object": "firm-2", "action": "approve"},
        {"type": "action", "user": "fedorov", "object": "firm-2", "action": "revise"},
        # --- 4. Пустая связь: исходный переход отклоняется, состояние не меняется.
        {"type": "start", "user": "fedorov", "object": "firm-3"},
        {"type": "action", "user": "fedorov", "object": "firm-3", "action": "approve"},
        {"type": "action", "user": "fedorov", "object": "firm-3", "action": "revise"},
        # --- 5. Отказ по условию параметра: сумма выше максимума класса.
        {"type": "start", "user": "kuznetsov", "object": "so-3"},
        {"type": "action", "user": "kuznetsov", "object": "so-3", "action": "submit"},
    ]
    for message in commands:
        service.send(message)
        for entry in service.recent:
            _print_entry(entry)


def main(argv: list[str] | None = None) -> int:
    # Русский текст в консоли Windows: переключаем поток вывода на UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="Исполнитель процессов над объектами")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="каталог конфигурации")
    parser.add_argument("--log", default="log.jsonl", help="файл журнала JSONL")
    parser.add_argument("--file", help="файл с командами (по одному JSON на строку)")
    parser.add_argument("--command", help="одна команда в виде JSON")
    parser.add_argument("--demo", action="store_true", help="выполнить демонстрационный сценарий")
    args = parser.parse_args(argv)

    config = load_configuration(args.config)
    engine = build_engine(config)
    audit, stream = open_jsonlines_log(args.log)
    service = ProcessService(engine, audit)

    try:
        if args.demo:
            run_demo(service)
        elif args.command:
            entry = service.send(json.loads(args.command))
            for item in service.recent:
                _print_entry(item)
        elif args.file:
            path = Path(args.file)
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    service.send(json.loads(line))
                    for item in service.recent:
                        _print_entry(item)
        else:
            parser.print_help()
            return 1
    finally:
        if stream is not None:
            stream.close()

    print(f"\nЖурнал записан в: {Path(args.log).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
