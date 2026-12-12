"""Табличный конечный автомат процесса.

StateMachine хранит ОБЩИЕ правила шаблона (состояния и переходы), Transition
описывает один возможный шаг. Текущее состояние хранится не в шаблоне, а в
экземпляре процесса (ProcessInstance, см. engine.py), поэтому шаблон можно
переиспользовать для нескольких запусков.

Переходы двух видов:
  * по действию пользователя — ключ (текущее состояние, действие), таблица
    ``table``; перед выполнением проверяются роль пользователя и условие;
  * по событию (3-1-2) — ключ (текущее состояние, имя события), таблица
    ``event_table``; переход выполняется обработчиком события от допустимого
    источника, роль не проверяется.

Переход может порождать события: поле ``emit`` содержит список записей
``{event, to}``, где ``to`` — имя связи у объекта-источника, по которой
берутся получатели сообщения.

Лабораторная 3-2 добавляет поле ``sets`` — список записей ``{param, value}``:
успешный переход обновляет технические замеры объекта (изменение «было →
стало» попадает в журнал).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .expressions import Always, Expression


@dataclass
class State:
    id: str
    title: str = ""
    initial: bool = False
    final: bool = False
    roles: set = field(default_factory=set)


@dataclass
class Transition:
    source: str
    action: Optional[str]
    target: str
    condition: Expression = field(default_factory=Always)
    on_event: Optional[str] = None
    source_link: Optional[str] = None
    emit: list = field(default_factory=list)  # список {event, to}
    sets: list = field(default_factory=list)  # список {param, value} (3-2)

    @property
    def key(self) -> tuple:
        """Ключ таблицы: событие (если есть) либо действие."""
        return (self.source, self.on_event or self.action)


@dataclass
class StateMachine:
    process_id: str
    title: str
    class_id: str
    create_roles: set
    states: dict[str, State]
    table: dict  # (state_id, action_id) -> list[Transition]
    action_titles: dict = field(default_factory=dict)  # action_id -> title
    event_table: dict = field(default_factory=dict)  # (state_id, event_id) -> list

    def initial_state(self) -> State:
        for state in self.states.values():
            if state.initial:
                return state
        raise ValueError(f"В шаблоне '{self.process_id}' нет начального состояния")

    def transitions(self, state_id: str, action_id: str) -> list[Transition]:
        """Список переходов-кандидатов по паре (текущее состояние, действие)."""
        return self.table.get((state_id, action_id), [])

    def event_transitions(self, state_id: str, event_id: str) -> list[Transition]:
        """Список переходов-кандидатов по паре (состояние, имя события)."""
        return self.event_table.get((state_id, event_id), [])

    def actions(self, state_id: str) -> list[str]:
        """Действия, определённые в шаблоне для состояния (для интерфейса)."""
        return sorted({action for (state, action) in self.table if state == state_id})

    def state(self, state_id: str) -> Optional[State]:
        return self.states.get(state_id)

    def is_final(self, state_id: str) -> bool:
        state = self.states.get(state_id)
        return bool(state and state.final)
