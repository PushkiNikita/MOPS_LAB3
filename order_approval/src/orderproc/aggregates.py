"""Агрегирование результатов — паттерн Strategy.

Контракт агрегатора: «последовательность булевых значений -> одно булево».
Конкретная стратегия выбирается по имени из конфигурации (поле aggregate).
Добавление нового агрегатора — регистрация в реестре, без изменения
вычислителя предикатов.
"""

from __future__ import annotations

from typing import Callable, Iterable


class Aggregate:
    """Интерфейс стратегии агрегирования."""

    def apply(self, results: list[bool]) -> bool:  # pragma: no cover - интерфейс
        raise NotImplementedError


class AllAggregate(Aggregate):
    """Истина, если оператор выполнен для каждого объекта (для пустого — истина)."""

    def apply(self, results: list[bool]) -> bool:
        return all(results)


class AnyAggregate(Aggregate):
    """Истина, если оператор выполнен хотя бы для одного (для пустого — ложь)."""

    def apply(self, results: list[bool]) -> bool:
        return any(results)


# Реестр «имя -> реализация». Классы можно заменить функциями; здесь показан
# вариант с классом-стратегией, соответствующий диаграмме паттерна.
AGGREGATES: dict[str, Aggregate] = {
    "all": AllAggregate(),
    "any": AnyAggregate(),
}


def register_aggregate(name: str, strategy: Aggregate) -> None:
    """Регистрация новой стратегии агрегирования."""
    AGGREGATES[name] = strategy


def make_aggregate(name: str) -> Aggregate:
    """Выбор стратегии по имени. Неподдерживаемое имя — понятная ошибка."""
    if name not in AGGREGATES:
        raise ValueError(
            f"Неизвестный агрегатор '{name}'. Доступны: {sorted(AGGREGATES)}"
        )
    return AGGREGATES[name]
