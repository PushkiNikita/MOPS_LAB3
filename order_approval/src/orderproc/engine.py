"""Исполнитель процессов: экземпляр процесса и движок переходов.

ProcessInstance — конкретный запуск: связывает объект с шаблоном и хранит
ТЕКУЩЕЕ состояние и ПРИНЯТОЕ РЕШЕНИЕ. ProcessEngine хранит запуски и исполняет
команды, применяя шаблон (StateMachine): проверяет роль пользователя и
вычисляет условия ДНФ. Названия состояний, действий и правила берутся из
конфигурации, а не зашиты в код обработчика.

Задание 3-1-2 добавило:
  * принятое решение — процесс хранит ``last_action`` (идентификатор последнего
    успешного пользовательского действия). Отказ, ошибка и обработка события
    его не меняют;
  * условие вычисляется с доступом к процессам связанных объектов через
    локатор ``process_lookup`` (Context.process);
  * обработку событий: переход по событию (on_event) выполняется от
    допустимого источника без проверки роли; успешный переход с блоком emit
    порождает сообщения получателям.

Лабораторная 3-2 (реальный журнал ТОР) добавляет общие механизмы:
  * ОБЩИЙ ШАБЛОН ДЛЯ ПОДВИДОВ: шаблон, привязанный к базовому классу,
    применяется и к объектам подклассов (если у подкласса нет своего шаблона);
  * ИЗМЕНЕНИЕ ЗАМЕРОВ ПО ХОДУ ПРОЦЕССА: переход может содержать блок ``set``
    (параметр → новое значение). Успешный переход обновляет значение объекта и
    запоминает изменение «было → стало» для журнала;
  * разрешение ссылок через ``Context.refs`` (связи и параметры-состав);
  * журнальные метаданные команды (``meta``) передаются в запись журнала.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .events import Event, EventQueue
from .expressions import Context
from .model import ClassRegistry, Obj
from .statemachine import StateMachine


@dataclass
class User:
    id: str
    name: str
    roles: set


@dataclass
class ProcessInstance:
    """Экземпляр процесса. Текущее состояние принадлежит экземпляру, не шаблону."""

    object_id: str
    template_class: str
    state: str
    last_action: Optional[str] = None  # последнее успешное действие; после старта None


@dataclass
class Change:
    """Изменение технического замера, выполненное переходом (3-2)."""

    object_id: str
    param: str
    before: object
    after: object


class Rejected(Exception):
    """Команда отклонена (не выполнена). Состояние процесса не меняется."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class AmbiguousTransition(Exception):
    """Неоднозначный переход: подходит более одного кандидата."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ProcessEngine:
    """Исполнитель переходов (Receiver в терминах паттерна Command)."""

    def __init__(
        self,
        registry: ClassRegistry,
        objects: dict[str, Obj],
        templates: dict[str, StateMachine],
        users: dict[str, User],
    ) -> None:
        self.registry = registry
        self.objects = objects
        self.templates = templates  # class_id -> StateMachine
        self.users = users
        self.processes: dict[str, ProcessInstance] = {}  # object_id -> instance
        self.events = EventQueue()  # очередь событий взаимодействия (3-1-2)
        self.last_changes: list[Change] = []  # изменения замеров последнего шага

    # --- доступ к данным ------------------------------------------------------
    def get_instance(self, object_id: str) -> Optional[ProcessInstance]:
        return self.processes.get(object_id)

    def resolve_template(self, class_id: str) -> Optional[StateMachine]:
        """Шаблон класса или ближайшего предка (общий шаблон для подвидов, 3-2)."""
        for cid in [class_id] + self.registry.ancestors(class_id):
            template = self.templates.get(cid)
            if template is not None:
                return template
        return None

    def template_for(self, object_id: str) -> Optional[StateMachine]:
        instance = self.processes.get(object_id)
        if instance is None:
            return None
        return self.templates.get(instance.template_class)

    def _context(self) -> Context:
        # Локатор процессов для предикатов связанных процессов (Context.process).
        return Context(self.registry, self.objects, self.processes.get)

    def _users_with_roles(self, roles: set) -> str:
        """Подсказка «кто может выполнить шаг» по требуемым ролям.

        Возвращает строку вида «. Могут выполнить: Иванов (ivanov), ...» или
        пустую строку, если пользователей с нужными ролями нет.
        """
        if not roles:
            return ""
        names = [
            f"{u.name} ({u.id})" if u.name else u.id
            for u in sorted(self.users.values(), key=lambda x: x.id)
            if u.roles & roles
        ]
        if not names:
            return ""
        return ". Могут выполнить: " + ", ".join(names)

    def _condition_message(self, template, action_id, candidates, obj, ctx) -> str:
        """Причина отказа по условию с описанием требуемых условий.

        Перечисляет, какое условие должно быть выполнено, чтобы действие
        прошло: по каждому кандидату (переходу) даёт человекочитаемое описание
        с подстановкой текущих значений. Так после смены объекта сразу видно,
        что нужно изменить, чтобы пройти процесс.
        """
        lines = []
        for transition in candidates:
            desc = transition.condition.describe(obj, ctx)
            target = template.state(transition.target)
            target_title = f"«{target.title}»" if target else f"«{transition.target}»"
            lines.append(f"→ {target_title}: {desc}")
        action_title = template.action_titles.get(action_id, action_id)
        parts = [f"Условие перехода не выполнено. Чтобы выполнить «{action_title}», нужно:"]
        parts.extend(lines)
        suitable = self._suitable_objects(template, action_id, obj, ctx)
        if suitable:
            object_class = self.registry.get(obj.class_id)
            class_title = object_class.title if object_class else obj.class_id
            parts.append(
                f"Тот же класс — «{class_title}» ({obj.class_id}); у этих объектов "
                f"условие перехода уже выполняется: " + ", ".join(suitable)
            )
        return "\n".join(parts)

    def _suitable_objects(self, template, action_id, obj, ctx) -> list:
        """Объекты того же класса, для которых действие прошло бы без отказа.

        Берутся готовые объекты того же класса, что и текущий, у которых есть
        хотя бы один переход по паре (состояние, действие) с выполненным
        условием. Список используется в подсказке, чтобы показать, на каком
        объекте процесс пройдёт без отказа (условие проверяется на исходном
        состоянии, поэтому результат носит справочный характер).
        """
        ref_state = None
        instance = self.processes.get(obj.id)
        if instance is not None:
            ref_state = instance.state
        else:
            # Процесс ещё не запущен — условия проверяем на начальном состоянии,
            # чтобы подсказка работала и до запуска.
            ref_state = template.initial_state().id if template.states else None
        if ref_state is None:
            return []

        transitions = template.transitions(ref_state, action_id)
        if not transitions:
            return []

        suitable: list = []
        for other in self.objects.values():
            if other.id == obj.id or other.class_id != obj.class_id:
                continue
            if any(t.condition.eval(other, ctx) for t in transitions):
                suitable.append(other.id)
        suitable.sort()
        return suitable

    # --- запуск процесса ------------------------------------------------------
    def start(self, user_id: str, object_id: str) -> ProcessInstance:
        """Запустить процесс над готовым объектом."""
        self.last_changes = []
        user = self.users.get(user_id)
        if user is None:
            raise Rejected(f"Неизвестный пользователь '{user_id}'")

        obj = self.objects.get(object_id)
        if obj is None:
            raise Rejected(f"Объект '{object_id}' не найден")

        if object_id in self.processes:
            raise Rejected(f"Процесс над объектом '{object_id}' уже запущен")

        template = self.resolve_template(obj.class_id)
        if template is None:
            raise Rejected(
                f"Для класса '{obj.class_id}' нет шаблона процесса"
            )

        if not (user.roles & template.create_roles):
            roles = ", ".join(sorted(template.create_roles))
            who = self._users_with_roles(template.create_roles)
            raise Rejected(f"Требуется роль для запуска: {roles}{who}")

        state = template.initial_state()
        instance = ProcessInstance(
            object_id=object_id,
            template_class=template.class_id,
            state=state.id,
        )
        self.processes[object_id] = instance
        return instance

    # --- пользовательское действие --------------------------------------------
    def act(
        self,
        user_id: str,
        object_id: str,
        action_id: str,
        cause: Optional[str] = None,
        meta: Optional[dict] = None,
    ) -> ProcessInstance:
        """Выполнить действие над объектом."""
        self.last_changes = []
        user = self.users.get(user_id)
        if user is None:
            raise Rejected(f"Неизвестный пользователь '{user_id}'")

        obj = self.objects.get(object_id)
        if obj is None:
            raise Rejected(f"Объект '{object_id}' не найден")

        instance = self.processes.get(object_id)
        if instance is None:
            raise Rejected(f"Процесс над объектом '{object_id}' не запущен")

        template = self.templates.get(instance.template_class)
        if template is None:  # защитная проверка
            raise Rejected(
                f"Шаблон '{instance.template_class}' не найден"
            )

        state = template.state(instance.state)
        if state is None:
            raise Rejected(f"Неизвестное состояние '{instance.state}'")

        if state.final:
            raise Rejected(
                f"Процесс завершён (состояние «{state.title}»); действия не выполняются"
            )

        candidates = template.transitions(instance.state, action_id)
        if not candidates:
            raise Rejected(
                f"Действие «{action_id}» недопустимо в состоянии «{state.title}»"
            )

        if not (user.roles & state.roles):
            roles = ", ".join(sorted(state.roles))
            who = self._users_with_roles(state.roles)
            raise Rejected(f"Требуется роль: {roles}{who}")

        ctx = self._context()
        eligible = [t for t in candidates if t.condition.eval(obj, ctx)]
        if not eligible:
            raise Rejected(
                self._condition_message(template, action_id, candidates, obj, ctx)
            )
        if len(eligible) > 1:
            targets = ", ".join(t.target for t in eligible)
            raise AmbiguousTransition(
                f"Неоднозначный переход: подходит несколько ({targets})"
            )

        transition = eligible[0]
        # Проверяем готовность получателей ДО изменения состояния: если переход
        # предусматривает отправку, но связь отсутствует/пуста — переход
        # отклоняется, состояние не меняется, событий нет.
        emissions = self._prepare_emissions(transition, obj, ctx)

        instance.state = transition.target
        # Успешное пользовательское действие становится принятым решением.
        instance.last_action = action_id
        # Обновляем технические замеры, заданные переходом (3-2).
        self._apply_sets(transition, obj, meta)
        self._enqueue(emissions, source_id=object_id, cause=cause)
        return instance

    # --- переход по событию ---------------------------------------------------
    def handle_event(self, event: Event, cause: Optional[str] = None) -> ProcessInstance:
        """Обработать доставку события. Отличие от act: без роли пользователя."""
        self.last_changes = []
        instance = self.processes.get(event.target)
        if instance is None:
            raise Rejected(
                f"Процесс над получателем '{event.target}' не запущен"
            )

        obj = self.objects.get(event.target)
        if obj is None:  # защитная проверка
            raise Rejected(f"Объект-получатель '{event.target}' не найден")

        template = self.templates.get(instance.template_class)
        if template is None:
            raise Rejected(f"Шаблон '{instance.template_class}' не найден")

        state = template.state(instance.state)
        if state is None:
            raise Rejected(f"Неизвестное состояние '{instance.state}'")

        if state.final:
            raise Rejected(
                f"Процесс-получатель завершён (состояние «{state.title}»)"
            )

        candidates = template.event_transitions(instance.state, event.name)
        if not candidates:
            raise Rejected(
                f"Нет обработчика события «{event.name}» в состоянии «{state.title}»"
            )

        # Проверяем допустимость отправителя: он должен входить в связь у
        # получателя, названную в переходе (source).
        ctx = self._context()
        eligible: list = []
        allowed_transitions: list = []  # обработчики с допустимым источником
        for transition in candidates:
            if transition.source_link:
                allowed = ctx.refs(obj, transition.source_link)
                if event.source not in allowed:
                    continue
            allowed_transitions.append(transition)
            if transition.condition.eval(obj, ctx):
                eligible.append(transition)

        if not eligible:
            if not allowed_transitions:
                raise Rejected(
                    f"Источник '{event.source}' не входит в связь получателя"
                )
            # Есть обработчик, но условие не выполнено — показываем требуемые условия.
            lines = []
            for transition in allowed_transitions:
                desc = transition.condition.describe(obj, ctx)
                target = template.state(transition.target)
                target_title = f"«{target.title}»" if target else f"«{transition.target}»"
                lines.append(f"→ {target_title}: {desc}")
            raise Rejected(
                f"Условие обработки события «{event.name}» не выполнено. Нужно:\n"
                + "\n".join(lines)
            )
        if len(eligible) > 1:
            targets = ", ".join(t.target for t in eligible)
            raise AmbiguousTransition(
                f"Неоднозначная обработка события: подходит несколько ({targets})"
            )

        transition = eligible[0]
        emissions = self._prepare_emissions(transition, obj, ctx)

        instance.state = transition.target
        # Обработка события НЕ меняет принятое решение (last_action).
        self._apply_sets(transition, obj)
        self._enqueue(emissions, source_id=event.target, cause=cause)
        return instance

    # --- обновление технических замеров (3-2) ---------------------------------
    def _apply_sets(self, transition, obj: Obj, meta: Optional[dict] = None) -> None:
        """Применить блок ``set`` перехода: обновить параметры объекта.

        Элемент блока — либо ``{param, value}`` (литерал конфигурации), либо
        ``{param, meta: <ключ>}`` (значение берётся из метаданных команды —
        так технический замер приходит вместе с записью журнала). Каждое
        изменение запоминается как Change (было → стало) и попадает в журнал.
        Отсутствующий ключ метаданных пропускается без изменения.
        """
        meta = meta or {}
        for item in transition.sets:
            name = item.get("param")
            if "meta" in item:
                key = item["meta"]
                if key not in meta:
                    continue
                value = meta[key]
            else:
                value = item.get("value")
            before = obj.values.get(name)
            obj.values[name] = value
            self.last_changes.append(
                Change(object_id=obj.id, param=name, before=before, after=value)
            )

    # --- отправка событий -----------------------------------------------------
    @staticmethod
    def _prepare_emissions(transition, obj: Obj, ctx: Context) -> list:
        """Проверить связи emit и вернуть список (event, [получатели]).

        Имя адресата ищется через ``Context.refs``: это либо именованная связь
        объекта-источника, либо параметр-состав (строгая композиция). Если
        адресат отсутствует или пуст — понятный отказ.
        """
        prepared: list = []
        for item in transition.emit:
            event_name = item.get("event")
            link_name = item.get("to")
            recipients = ctx.refs(obj, link_name)
            if not recipients:
                raise Rejected(
                    f"Переход должен отправить событие «{event_name}», "
                    f"но связь «{link_name}» отсутствует или пуста"
                )
            prepared.append((event_name, recipients))
        return prepared

    def _enqueue(self, emissions: list, source_id: str, cause: Optional[str]) -> None:
        for event_name, recipients in emissions:
            for recipient in recipients:
                self.events.put(
                    Event(
                        name=event_name,
                        source=source_id,
                        target=recipient,
                        cause=cause,
                    )
                )

    def drain_events(self):
        """Отдать события по одному в порядке создания (генератор FIFO)."""
        while len(self.events):
            yield self.events.pop()
