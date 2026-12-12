"""Вычисление условий — паттерн Interpreter.

Условие перехода в ДНФ: список дизъюнктов («ИЛИ»), дизъюнкт — список
предикатов («И»), перед предикатом может стоять ``not``. Например
``[[a, b], [not c]]`` превращается в ``Or(And(a, b), And(Not(c)))``.

Expression задаёт общий контракт eval(obj, ctx). Листья — предикаты;
составные узлы Or, And, Not объединяют результаты. Дерево строится один раз
при загрузке, значения проверяются заново при каждой команде.

Функция compile_condition() строит дерево из конфигурации; eval() вычисляет
дерево, а не выполняет строку как программный код.

Задание 3-1-2 добавляет предикат связанного процесса (ProcessPredicate):
в условии можно проверить текущее состояние (field: state) или последнее
успешное действие (field: last_action) процессов объектов по именованной
связи. Контекст получает доступ к запущенным процессам через функцию-локатор
(process_lookup), внедряемую движком; сам модуль выражений от движка не
зависит.

Лабораторная 3-2 добавляет общее разрешение ссылок (``resolve_refs``): имя в
предикате процесса или в блоке отправки события ищется сначала среди
именованных связей объекта, а затем — среди параметров-составов. Поэтому
составные узлы (строгая композиция) доступны процессам без дублирования
связей.
"""

from __future__ import annotations

from typing import Any, Optional

from .aggregates import make_aggregate
from .model import ClassRegistry, Obj

# Операторы, требующие числового сравнения.
_ORDER_OPS = {"<", "<=", ">", ">="}
# Операторы сравнения значений.
_EQ_OPS = {"=", "==", "!="}


class Context:
    """Контекст вычисления: доступ к реестру классов и объектам.

    ``process_lookup`` — необязательный локатор «object_id → снимок процесса»
    для предикатов связанных процессов (3-1-2). Снимок процесса должен
    предоставлять атрибуты ``state`` и ``last_action``. Так как вычисление
    условий не зависит от конкретного типа экземпляра процесса, модуль
    выражений остаётся независимым от движка процессов.
    """

    def __init__(
        self,
        registry: ClassRegistry,
        objects: dict[str, Obj],
        process_lookup=None,
    ) -> None:
        self.classes = registry
        self._objects = objects
        self._process_lookup = process_lookup

    def find(self, object_id: str) -> Optional[Obj]:
        return self._objects.get(object_id)

    def refs(self, obj: Obj, name: str) -> list:
        """Список идентификаторов объектов по имени.

        Имя сначала ищется среди именованных связей объекта (3-1-2), затем —
        среди параметров-составов его класса с учётом наследования (3-2).
        Так один механизм используется и для связей, и для строгой композиции
        без дублирования данных в конфигурации.
        """
        named = obj.link(name)
        if named:
            return named
        param = self.classes.param(obj.class_id, name)
        if param is not None and param.is_composition:
            value = obj.values.get(name)
            if isinstance(value, (list, tuple, set)):
                return list(value)
        return []

    def process(self, object_id: str):
        """Снимок запущенного процесса над объектом или None, если не запущен."""
        if self._process_lookup is None:
            return None
        return self._process_lookup(object_id)


class Expression:
    """Абстрактное выражение."""

    def eval(self, obj: Obj, ctx: Context) -> bool:  # pragma: no cover - интерфейс
        raise NotImplementedError

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        """Человекочитаемое описание условия (для подсказок и журнала)."""
        return "?"

    def leaves(self) -> list:  # pragma: no cover - переопределяется
        """Листья-предикаты как список пар (идентификатор, выражение)."""
        return []


class Always(Expression):
    """Безусловное разрешение (переход без условия)."""

    def eval(self, obj: Obj, ctx: Context) -> bool:
        return True

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        return "без условия"


class Or(Expression):
    def __init__(self, items: list[Expression]) -> None:
        self.items = items

    def eval(self, obj: Obj, ctx: Context) -> bool:
        return any(item.eval(obj, ctx) for item in self.items)

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        if len(self.items) == 1:
            return self.items[0].describe(obj, ctx)
        return " ИЛИ ".join(f"({item.describe(obj, ctx)})" for item in self.items)

    def leaves(self) -> list:
        out: list = []
        for item in self.items:
            out.extend(item.leaves())
        return out


class And(Expression):
    def __init__(self, items: list[Expression]) -> None:
        self.items = items

    def eval(self, obj: Obj, ctx: Context) -> bool:
        return all(item.eval(obj, ctx) for item in self.items)

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        return " И ".join(item.describe(obj, ctx) for item in self.items)

    def leaves(self) -> list:
        out: list = []
        for item in self.items:
            out.extend(item.leaves())
        return out


class Not(Expression):
    def __init__(self, inner: Expression) -> None:
        self.inner = inner

    def eval(self, obj: Obj, ctx: Context) -> bool:
        return not self.inner.eval(obj, ctx)

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        inner = self.inner.describe(obj, ctx)
        if isinstance(self.inner, Or):
            return f"НЕ ({inner})"
        return f"НЕ {inner}"

    def leaves(self) -> list:
        return self.inner.leaves()


def _raw_value(source: Any, name: str) -> Any:
    """Значение параметра у объекта или словаря (для связанных объектов)."""
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, "values", {}).get(name)


def _count(value: Any) -> Optional[int]:
    if isinstance(value, (list, tuple, set)):
        return len(value)
    return None


def _apply_operator(
    op: str,
    value: Any,
    operand: Any,
    bounds: tuple[Optional[float], Optional[float]],
    is_composition: bool,
) -> bool:
    """Применить оператор к значению. Незаданное значение (None) -> ложь."""
    if op == "filled":
        if value is None:
            return False
        if is_composition or isinstance(value, (list, tuple, set)):
            return len(value) > 0  # пустой состав — не задан; пустая строка — задана
        return True

    if value is None:
        # Незаданное значение: любой предикат параметра ложен.
        return False

    if op in _EQ_OPS:
        if isinstance(value, bool) or isinstance(operand, bool):
            equal = value == operand
        elif isinstance(value, (int, float)) and isinstance(operand, (int, float)):
            equal = float(value) == float(operand)
        else:
            equal = str(value) == str(operand)
        return equal if op in ("=", "==") else not equal

    if op in _ORDER_OPS or op == "in_range":
        measured: Optional[float]
        if isinstance(value, (list, tuple, set)):
            measured = float(len(value))
        elif isinstance(value, bool):
            return False
        elif isinstance(value, (int, float)):
            measured = float(value)
        else:
            return False  # нечисловое значение нельзя сравнивать по порядку

        if op == "in_range":
            lo, hi = bounds
            if lo is not None and measured < float(lo):
                return False
            if hi is not None and measured > float(hi):
                return False
            return True

        if not isinstance(operand, (int, float)) or isinstance(operand, bool):
            return False
        rhs = float(operand)
        if op == "<":
            return measured < rhs
        if op == "<=":
            return measured <= rhs
        if op == ">":
            return measured > rhs
        if op == ">=":
            return measured >= rhs

    raise ValueError(f"Неподдерживаемый оператор '{op}'")


class ParamPredicate(Expression):
    """Предикат параметра: параметр (возможно с путём состав.параметр),
    оператор и необязательное значение. Для пути обязателен агрегатор.
    """

    def __init__(
        self,
        path: str,
        op: str,
        operand: Any = None,
        aggregate_name: Optional[str] = None,
    ) -> None:
        self.path = path
        self.op = op
        self.operand = operand
        self.aggregate_name = aggregate_name
        self.aggregate = make_aggregate(aggregate_name) if aggregate_name else None

    def eval(self, obj: Obj, ctx: Context) -> bool:
        parts = self.path.split(".")
        base_name = parts[0]

        if len(parts) == 1:
            param = ctx.classes.param(obj.class_id, base_name)
            value = _raw_value(obj, base_name)
            is_comp = bool(param and param.is_composition)
            bounds = param.bounds() if param else (None, None)
            return _apply_operator(self.op, value, self.operand, bounds, is_comp)

        # Путь состав.параметр: проверяем параметр у объектов состава.
        base_param = ctx.classes.param(obj.class_id, base_name)
        child_name = parts[1]
        refs = _raw_value(obj, base_name)
        if not isinstance(refs, (list, tuple, set)):
            if refs is None:
                refs = []
            else:
                return False
        if self.aggregate is None:
            raise ValueError(
                f"Для пути '{self.path}' обязателен параметр aggregate"
            )

        results: list[bool] = []
        for ref_id in refs:
            child = ctx.find(ref_id)
            if child is None:
                results.append(False)
                continue
            child_param = ctx.classes.param(child.class_id, child_name)
            child_value = _raw_value(child, child_name)
            is_comp = bool(child_param and child_param.is_composition)
            bounds = child_param.bounds() if child_param else (None, None)
            results.append(
                _apply_operator(self.op, child_value, self.operand, bounds, is_comp)
            )
        return self.aggregate.apply(results)

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        """Описание предиката с подстановкой текущего значения (если доступно)."""
        aggregate = self.aggregate_name
        parts = self.path.split(".")

        # Диапазон для параметра (скалярного или состава) текущего объекта.
        bounds: tuple = (None, None)
        current: Any = None
        if obj is not None and ctx is not None:
            param = ctx.classes.param(obj.class_id, parts[0])
            if param is not None:
                bounds = param.bounds()
            current = _raw_value(obj, parts[0])
            if len(parts) > 1 and isinstance(current, (list, tuple, set)):
                # Для пути показываем число связанных объектов, а норму — по классу.
                child = ctx.find(next(iter(current), "")) if current else None
                if child is not None:
                    child_param = ctx.classes.param(child.class_id, parts[1])
                    if child_param is not None:
                        bounds = child_param.bounds()

        prefix = ""
        if aggregate:
            word = {"all": "у каждого", "any": "хотя бы у одного"}.get(aggregate, aggregate)
            prefix = f"[{word}] "

        if self.op == "filled":
            return f"{prefix}«{self.path}» задано (сейчас: {_render(current)})"
        if self.op == "in_range":
            lo, hi = bounds
            rng = _range_text(lo, hi)
            return f"{prefix}«{self.path}» в диапазоне {rng} (сейчас: {_render(current)})"
        op_text = {"=": "=", "==": "=", "!=": "≠"}.get(self.op, self.op)
        return (
            f"{prefix}«{self.path}» {op_text} {_render(self.operand)} "
            f"(сейчас: {_render(current)})"
        )


def _render(value: Any) -> str:
    """Короткое представление значения для описаний."""
    if isinstance(value, (list, tuple, set)):
        return f"{len(value)} шт."
    if value is None:
        return "не задано"
    return str(value)


def _range_text(lo: Any, hi: Any) -> str:
    if lo is not None and hi is not None:
        return f"{lo}…{hi}"
    if lo is not None:
        return f"не менее {lo}"
    if hi is not None:
        return f"не более {hi}"
    return "без границ"


class ClassPredicate(Expression):
    """Предикат класса: объект принадлежит указанному классу (или подклассу)."""

    def __init__(self, class_id: str) -> None:
        self.class_id = class_id

    def eval(self, obj: Obj, ctx: Context) -> bool:
        return ctx.classes.is_subclass(obj.class_id, self.class_id)

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        return f"объект класса «{self.class_id}»"


class ProcessPredicate(Expression):
    """Предикат связанного процесса (3-1-2).

    Берёт у текущего объекта именованную связь ``link_name``, находит процессы
    объектов из её списка и проверяет их поле ``field``: текущее состояние
    (``state``) или последнее успешное действие (``last_action``). Результаты
    объединяются агрегатором ``aggregate`` (all | any), который обязателен.

    Правила: незапущенный процесс по связи даёт ложь; для не заданного
    последнего действия предикат ``last_action`` тоже ложен. Пустая связь даёт
    ложь даже с агрегатором all.
    """

    def __init__(
        self,
        link_name: str,
        field: str,
        op: str,
        operand: Any = None,
        aggregate_name: Optional[str] = None,
    ) -> None:
        self.link_name = link_name
        self.field = field
        self.op = op
        self.operand = operand
        self.aggregate_name = aggregate_name
        self.aggregate = make_aggregate(aggregate_name) if aggregate_name else None

    def eval(self, obj: Obj, ctx: Context) -> bool:
        refs = ctx.refs(obj, self.link_name)
        if not refs:
            return False  # нет связи/состава или пустой список -> ложь, даже для all
        if self.aggregate is None:
            raise ValueError(
                f"Для предиката процесса по связи '{self.link_name}' "
                f"обязателен параметр aggregate"
            )
        results: list[bool] = []
        for ref_id in refs:
            instance = ctx.process(ref_id)
            if instance is None:
                results.append(False)  # процесс по связи не запущен
                continue
            actual = getattr(instance, self.field, None)
            # Незаданное последнее действие: сравнение с чем угодно ложно.
            if self.field == "last_action" and actual is None:
                results.append(False)
                continue
            results.append(_compare(self.op, actual, self.operand))
        return self.aggregate.apply(results)

    def describe(self, obj: Optional[Obj] = None, ctx: Optional[Context] = None) -> str:
        field_text = {
            "state": "текущее состояние",
            "last_action": "последнее действие",
        }.get(self.field, self.field)
        op_text = {"=": "=", "==": "=", "!=": "≠"}.get(self.op, self.op)
        word = {"all": "у каждого", "any": "хотя бы у одного"}.get(
            self.aggregate_name or "", self.aggregate_name or ""
        )
        prefix = f"[{word}] " if word else ""
        return (
            f"{prefix}у процесса по связи «{self.link_name}» "
            f"{field_text} {op_text} «{self.operand}»"
        )


def _compare(op: str, actual: Any, operand: Any) -> bool:
    """Сравнение состояния/действия с операторами = и !=."""
    if op in ("=", "=="):
        return str(actual) == str(operand)
    if op == "!=":
        return str(actual) != str(operand)
    raise ValueError(f"Оператор '{op}' не поддерживается для предиката процесса")


def build_predicate(definition: dict) -> Expression:
    """Построить выражение-лист из описания предиката конфигурации.

    Поддерживаются три вида описаний:
      * предикат параметра (parameter/operator/value, необязательный aggregate);
      * предикат класса (operator: class);
      * предикат связанного процесса (process/field/operator/value,
        обязательный aggregate) — добавлен в 3-1-2.
    """
    op = definition.get("operator")
    if op == "class":
        return ClassPredicate(definition.get("class") or definition.get("parameter"))
    if definition.get("process"):
        return ProcessPredicate(
            link_name=definition["process"],
            field=definition.get("field", "state"),
            op=op,
            operand=definition.get("value"),
            aggregate_name=definition.get("aggregate"),
        )
    return ParamPredicate(
        path=definition.get("parameter"),
        op=op,
        operand=definition.get("value"),
        aggregate_name=definition.get("aggregate"),
    )


def compile_condition(
    dnf: Optional[list], predicates: dict[str, Expression]
) -> Expression:
    """Построить дерево Expression из условия в ДНФ.

    dnf — список дизъюнктов; дизъюнкт — список токенов вида "pred" или "not pred".
    Отсутствующее условие -> Always().
    """
    if not dnf:
        return Always()

    or_items: list[Expression] = []
    for clause in dnf:
        and_items: list[Expression] = []
        for token in clause:
            name = token.strip()
            negate = False
            if name.startswith("not "):
                negate = True
                name = name[4:].strip()
            if name not in predicates:
                raise ValueError(f"Неизвестный предикат '{name}' в условии")
            leaf = predicates[name]
            and_items.append(Not(leaf) if negate else leaf)
        or_items.append(And(and_items))
    return Or(or_items)
