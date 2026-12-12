"""События взаимодействия процессов (3-1-2).

Событие — внутреннее сообщение о выполненном переходе. Успешный переход
источника с блоком ``emit`` создаёт по одному сообщению каждому объекту из
указанной связи; получатель обрабатывает сообщение настроенным переходом
``on_event``.

Здесь описаны:
  * ``Event`` — неизменяемое сообщение (имя события, отправитель, получатель,
    ссылка на породившую команду/событие);
  * ``EventQueue`` — очередь FIFO: доставка в порядке создания, одна очередь
    в памяти; если получатель порождает новое событие, оно добавляется в конец.

Многопоточность, таймеры и внешний брокер не используются — очередь
обрабатывается последовательно в вызывающем потоке.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Iterator, Optional


@dataclass(frozen=True)
class Event:
    """Сообщение о выполненном переходе источника."""

    name: str
    source: str  # object_id объекта-источника
    target: str  # object_id объекта-получателя
    cause: Optional[str] = None  # id команды/события, породившего это событие


class EventQueue:
    """Очередь событий в памяти (FIFO)."""

    def __init__(self) -> None:
        self._items: deque[Event] = deque()

    def put(self, event: Event) -> None:
        self._items.append(event)

    def extend(self, events: list[Event]) -> None:
        self._items.extend(events)

    def pop(self) -> Optional[Event]:
        return self._items.popleft() if self._items else None

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self) -> Iterator[Event]:
        return iter(self._items)

    def clear(self) -> None:
        self._items.clear()
