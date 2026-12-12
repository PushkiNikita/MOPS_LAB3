"""Модель предметных данных: Type Object.

Объекты классов предметной области описываются ДАННЫМИ (см. classes.yaml),
а не подклассами языка программирования:

    ObjectClass  — описание типа (класс предметной области);
    Param        — описание параметра типа;
    Obj          — конкретный объект с фактическими значениями;
    ClassRegistry— реестр описаний типов: поиск и доступ к параметрам.

Лабораторная 3-1-2 добавила ИМЕНОВАННЫЕ СВЯЗИ между объектами (Obj.links):
связь — это пара «имя связи → список идентификаторов связанных объектов».

Лабораторная 3-2 (реальный журнал ТОР) добавляет два механизма объектной
модели, нужных промышленному оборудованию:

  * НАСЛЕДОВАНИЕ параметров (``ObjectClass.parent``). Подкласс наследует
    параметры родителя, может добавлять новые и переопределять параметр с тем
    же идентификатором. ``ClassRegistry.params``/``param`` учитывают цепочку
    родителей, а ``is_subclass`` — принадлежность подклассу. Это позволяет
    описать общий паспорт оборудования один раз, а допуски задать в подвидах.

  * СТРОГАЯ КОМПОЗИЦИЯ узлов (``Param.strict``). У составного параметра можно
    включить строгое владение: один и тот же физический узел не может входить
    сразу в два агрегата, циклы запрещены, а у узла появляется обратная связь
    на владельца (``Param.inverse``). Обычная (нестрогая) составность 3-1-2
    сохранена без изменений.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

# Сентинел «значение по умолчанию не задано» (отличается от default = null).
_MISSING = object()

# Типы скалярных параметров; любой другой type — идентификатор класса (состав).
SCALAR_TYPES = {"integer", "decimal", "string"}

# Имя обратной связи «узел → владелец» по умолчанию для строгой композиции.
DEFAULT_INVERSE_LINK = "owner"


@dataclass
class Param:
    """Описание параметра класса."""

    id: str
    title: str = ""
    type: str = "string"
    default: Any = _MISSING
    min: Optional[float] = None
    max: Optional[float] = None
    quantity_min: Optional[int] = None
    quantity_max: Optional[int] = None
    is_composition: bool = False
    # Строгая композиция (3-2): узел принадлежит ровно одному владельцу.
    strict: bool = False
    # Имя обратной связи на владельца (создаётся загрузчиком при strict).
    inverse: str = DEFAULT_INVERSE_LINK

    def has_default(self) -> bool:
        return self.default is not _MISSING

    def bounds(self) -> tuple[Optional[float], Optional[float]]:
        """Диапазон параметра: min/max для числа, quantity_* для состава."""
        if self.is_composition:
            return self.quantity_min, self.quantity_max
        return self.min, self.max


@dataclass
class ObjectClass:
    """Описание типа предметной области."""

    id: str
    title: str = ""
    params: list[Param] = field(default_factory=list)
    # Наследование параметров (3-2): идентификатор родительского класса.
    parent: Optional[str] = None

    def param(self, param_id: str) -> Optional[Param]:
        """Параметр, объявленный непосредственно в ЭТОМ классе."""
        for p in self.params:
            if p.id == param_id:
                return p
        return None


@dataclass
class Obj:
    """Конкретный объект: ссылка на тип и фактические значения параметров.

    ``values`` хранит значения параметров предметной области, ``links`` —
    именованные связи с другими объектами (имя связи → список id объектов).
    Связи направленные: ссылка от заказа к заказчику не создаёт обратную.
    """

    id: str
    class_id: str
    values: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)

    def link(self, name: str) -> list:
        """Идентификаторы объектов по имени связи (пустой список, если нет)."""
        refs = self.links.get(name)
        return list(refs) if isinstance(refs, (list, tuple, set)) else []


class ClassRegistry:
    """Реестр описаний типов (агрегирует ObjectClass для поиска).

    С учётом наследования (3-2) методы ``params``/``param`` возвращают
    параметры с учётом цепочки родителей: подкласс видит унаследованные
    параметры и переопределяет совпадающие по идентификатору.
    """

    def __init__(self) -> None:
        self.classes: dict[str, ObjectClass] = {}

    def add(self, object_class: ObjectClass) -> None:
        self.classes[object_class.id] = object_class

    def get(self, class_id: str) -> Optional[ObjectClass]:
        return self.classes.get(class_id)

    def ancestors(self, class_id: str) -> list[str]:
        """Цепочка родителей класса (без самого класса), от ближнего к дальнему."""
        out: list[str] = []
        seen: set[str] = set()
        current = self.classes.get(class_id)
        parent = current.parent if current else None
        while parent and parent not in seen:
            seen.add(parent)
            out.append(parent)
            node = self.classes.get(parent)
            parent = node.parent if node else None
        return out

    def is_subclass(self, class_id: str, ancestor: str) -> bool:
        """Объект класса ``class_id`` принадлежит ``ancestor`` или его подклассу."""
        return class_id == ancestor or ancestor in self.ancestors(class_id)

    def params(self, class_id: str) -> list[Param]:
        """Параметры класса с учётом наследования (переопределение — по id).

        Порядок сохраняется от корневого предка к классу: переопределённый
        параметр остаётся на своём месте, но берётся версия подкласса.
        """
        chain = list(reversed(self.ancestors(class_id))) + [class_id]
        merged: dict[str, Param] = {}
        order: list[str] = []
        for cid in chain:
            object_class = self.classes.get(cid)
            if object_class is None:
                continue
            for param in object_class.params:
                if param.id not in merged:
                    order.append(param.id)
                merged[param.id] = param
        return [merged[pid] for pid in order]

    def param(self, class_id: str, param_id: str) -> Optional[Param]:
        """Параметр с учётом наследования: берётся самая производная версия."""
        chain = [class_id] + self.ancestors(class_id)
        for cid in chain:
            object_class = self.classes.get(cid)
            if object_class is None:
                continue
            param = object_class.param(param_id)
            if param is not None:
                return param
        return None
