"""Журналирование — внедрение зависимости (Dependency Injection).

AuditLog задаёт общий способ записи; JsonLinesLog пишет JSONL-файл,
MemoryLog хранит записи в памяти (удобно для тестов). Сервис получает
реализацию извне, поэтому тест может прочитать записи, не меняя обработчик.
"""

from __future__ import annotations

import json
from typing import Optional, TextIO


class AuditLog:
    """Интерфейс журнала."""

    def write(self, entry: dict) -> None:  # pragma: no cover - интерфейс
        raise NotImplementedError


class JsonLinesLog(AuditLog):
    """Запись по одному JSON-объекту на строку (JSONL)."""

    def __init__(self, stream: TextIO) -> None:
        self.stream = stream

    def write(self, entry: dict) -> None:
        self.stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.stream.flush()


class MemoryLog(AuditLog):
    """Журнал в памяти: список записей (для тестов)."""

    def __init__(self) -> None:
        self.entries: list[dict] = []

    def write(self, entry: dict) -> None:
        self.entries.append(entry)

    def clear(self) -> None:
        self.entries.clear()


def open_jsonlines_log(path: Optional[str]) -> tuple[AuditLog, Optional[TextIO]]:
    """Открыть файловый журнал или журнал в памяти, если путь не задан."""
    if path is None:
        return MemoryLog(), None
    stream = open(path, "w", encoding="utf-8")
    return JsonLinesLog(stream), stream
