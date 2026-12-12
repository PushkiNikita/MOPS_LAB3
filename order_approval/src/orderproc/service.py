"""Обработка команд — паттерн Command, и обработка событий (3-1-2).

CommandClient (здесь — функция dispatch) создаёт команду из сообщения и
передаёт её в ProcessService. ProcessService (Invoker) вызывает execute(),
записывает результат или отказ в журнал. ProcessEngine (Receiver) выполняет
бизнес-операцию. Названия действий остаются ДАННЫМИ команды Action.

Задание 3-1-2 добавляет обработку событий:
  * успешный переход может породить сообщения (Event) получателям;
  * сервис после завершения команды обрабатывает очередь событий в порядке
    создания и ЗАПИСЫВАЕТ КАЖДУЮ ПОПЫТКУ отдельной записью журнала;
  * каждая запись команды и события имеет идентификатор (id), а запись события
    ссылается на породившую её команду или событие (cause). Так по журналу
    видно, какая команда породила событие и как оно было обработано.

Лабораторная 3-2 добавляет:
  * журнальные МЕТАДАННЫЕ команды (``meta``): плановая дата, вид работ, текст
    замечаний и т. п. Они не меняют логику процесса, но передаются в запись
    журнала — по логу внешняя программа может восстановить графы журнала ТОР;
  * запись обновлённых технических замеров (``changes``: было → стало) в
    запись команды/события.
"""

from __future__ import annotations

from itertools import count
from typing import Optional

from .audit import AuditLog
from .engine import (
    AmbiguousTransition,
    ProcessEngine,
    ProcessInstance,
    Rejected,
)

# Сквозные счётчики идентификаторов записей журнала.
_command_seq = count(1)
_event_seq = count(1)


def _changes_to_dicts(changes: list) -> list[dict]:
    """Изменения замеров «было → стало» для записи журнала."""
    return [
        {"object": c.object_id, "param": c.param, "before": c.before, "after": c.after}
        for c in changes
    ]


class Command:
    """Интерфейс команды."""

    def execute(self, engine: ProcessEngine, cause: str) -> ProcessInstance:
        raise NotImplementedError  # pragma: no cover - интерфейс


class Start(Command):
    """Запуск процесса над объектом."""

    def __init__(self, user: str, object_id: str, meta: Optional[dict] = None) -> None:
        self.user = user
        self.object_id = object_id
        self.meta = meta or {}

    def execute(self, engine: ProcessEngine, cause: str) -> ProcessInstance:
        return engine.start(self.user, self.object_id)


class Action(Command):
    """Выполнение действия."""

    def __init__(
        self,
        user: str,
        object_id: str,
        action: str,
        meta: Optional[dict] = None,
    ) -> None:
        self.user = user
        self.object_id = object_id
        self.action = action
        self.meta = meta or {}

    def execute(self, engine: ProcessEngine, cause: str) -> ProcessInstance:
        return engine.act(self.user, self.object_id, self.action, cause=cause, meta=self.meta)


class ProcessService:
    """Сервис обработки команд (Invoker). Логирование — в одной точке."""

    def __init__(self, engine: ProcessEngine, audit: AuditLog) -> None:
        self.engine = engine
        self.audit = audit
        self.command: Optional[Command] = None
        # Записи, созданные последним вызовом send(): сама команда и
        # порождённые ею события (для вывода в интерфейсе).
        self.recent: list[dict] = []

    def set_command(self, command: Command) -> None:
        self.command = command

    def execute_command(self) -> dict:
        if self.command is None:
            raise RuntimeError("Команда не установлена")
        return self._run(self.command)

    def send(self, message: dict) -> dict:
        """Создать команду из сообщения, выполнить её и обработать события."""
        command_id = f"cmd-{next(_command_seq)}"
        try:
            command = make_command(message)
        except (ValueError, KeyError, TypeError) as exc:
            # Некорректная команда: понятная ошибка и запись в журнал.
            entry = {
                "kind": "command",
                "id": command_id,
                "command": message,
                "user": message.get("user") if isinstance(message, dict) else None,
                "object": message.get("object") if isinstance(message, dict) else None,
                "state_before": None,
                "state_after": None,
                "result": "error",
                "reason": f"{type(exc).__name__}: {exc}",
            }
            self.audit.write(entry)
            self.recent = [entry]
            return entry
        return self._run(command, command_id)

    # --- выполнение команды ---------------------------------------------------
    def _run(self, command: Command, command_id: Optional[str] = None) -> dict:
        if command_id is None:
            command_id = f"cmd-{next(_command_seq)}"
        self.recent = []

        # Определяем объект и состояние ДО обработки (для записи в журнал).
        object_id = getattr(command, "object_id", None)
        before_instance = self.engine.get_instance(object_id) if object_id else None
        state_before: Optional[str] = before_instance.state if before_instance else None

        user = getattr(command, "user", None)
        meta = getattr(command, "meta", None) or {}
        state_after = state_before
        result = "accepted"
        reason = ""
        try:
            instance = command.execute(self.engine, command_id)
            state_after = instance.state
        except Rejected as exc:
            result = "rejected"
            reason = exc.reason
        except AmbiguousTransition as exc:
            result = "error"
            reason = exc.reason
        except Exception as exc:  # любая непредвиденная ошибка тоже в журнал
            result = "error"
            reason = f"{type(exc).__name__}: {exc}"

        # Состояние ПОСЛЕ: при успехе — новое, при отказе — прежнее.
        after_instance = self.engine.get_instance(object_id) if object_id else None
        if after_instance is not None:
            state_after = after_instance.state
        # Принятое решение после команды (для полноты журнала).
        last_action = after_instance.last_action if after_instance else None

        entry = {
            "kind": "command",
            "id": command_id,
            "command": self._command_dict(command),
            "user": user,
            "object": object_id,
            "state_before": state_before,
            "state_after": state_after,
            "last_action": last_action,
            "result": result,
            "reason": reason,
        }
        if meta:
            entry["meta"] = meta
        if result == "accepted" and self.engine.last_changes:
            entry["changes"] = _changes_to_dicts(self.engine.last_changes)
        self.audit.write(entry)
        self.recent.append(entry)

        # Доставляем события, порождённые (в том числе косвенно) этой командой.
        self._drain_events()
        return entry

    # --- обработка очереди событий --------------------------------------------
    def _drain_events(self) -> None:
        """Обработать очередь событий в порядке создания, логируя каждую попытку."""
        while len(self.engine.events):
            event = self.engine.events.pop()
            event_id = f"evt-{next(_event_seq)}"
            instance_before = self.engine.get_instance(event.target)
            state_before = instance_before.state if instance_before else None

            result = "accepted"
            reason = ""
            try:
                self.engine.handle_event(event, cause=event_id)
            except Rejected as exc:
                result = "rejected"
                reason = exc.reason
            except AmbiguousTransition as exc:
                result = "error"
                reason = exc.reason
            except Exception as exc:  # pragma: no cover - защитная ветка
                result = "error"
                reason = f"{type(exc).__name__}: {exc}"

            instance_after = self.engine.get_instance(event.target)
            state_after = instance_after.state if instance_after else state_before

            event_entry = {
                "kind": "event",
                "id": event_id,
                "cause": event.cause,
                "event": event.name,
                "source": event.source,
                "object": event.target,
                "state_before": state_before,
                "state_after": state_after,
                "result": result,
                "reason": reason,
            }
            if result == "accepted" and self.engine.last_changes:
                event_entry["changes"] = _changes_to_dicts(self.engine.last_changes)
            self.audit.write(event_entry)
            self.recent.append(event_entry)

    @staticmethod
    def _command_dict(command: Command) -> dict:
        if isinstance(command, Start):
            return {"type": "start", "user": command.user, "object": command.object_id}
        if isinstance(command, Action):
            return {
                "type": "action",
                "user": command.user,
                "object": command.object_id,
                "action": command.action,
            }
        return {}


def make_command(message: dict) -> Command:
    """Создать команду из сообщения. Неизвестный тип — понятная ошибка."""
    msg_type = message.get("type")
    if msg_type == "start":
        return Start(
            message.get("user"), message.get("object"), message.get("meta")
        )
    if msg_type == "action":
        return Action(
            message.get("user"),
            message.get("object"),
            message.get("action"),
            message.get("meta"),
        )
    raise ValueError(f"Неизвестный тип команды: {msg_type!r}")
