"""Тесты неоднозначного перехода и общего механизма исполнения."""

import pytest

from orderproc.engine import ProcessEngine, Rejected
from orderproc.audit import MemoryLog
from orderproc.service import ProcessService
from orderproc.statemachine import Transition
from orderproc.expressions import Always


def build_engine_with_duplicate(config):
    engine = ProcessEngine(
        config.registry, config.objects, config.templates, config.users
    )
    template = config.templates["customer_order"]
    # Дублируем безусловный переход -> два кандидата одновременно подходят.
    template.table.setdefault(("procurement_review", "approve"), []).append(
        Transition("procurement_review", "approve", "approved", Always())
    )
    return engine


def test_ambiguous_transition_error(config):
    """Если условию соответствуют несколько переходов — ошибка, состояние не меняется."""
    engine = build_engine_with_duplicate(config)
    svc = ProcessService(engine, MemoryLog())
    svc.send({"type": "start", "user": "kuznetsov", "object": "ord-1"})
    for user, act in [
        ("kuznetsov", "submit"),
        ("kuznetsov", "confirm"),
        ("smirnov", "approve"),
        ("popova", "approve"),
        ("volkova", "approve"),
    ]:
        svc.send({"type": "action", "user": user, "object": "ord-1", "action": act})
    entry = svc.send(
        {"type": "action", "user": "orlov", "object": "ord-1", "action": "approve"}
    )
    assert entry["result"] == "error"
    assert "Неоднознач" in entry["reason"]
    assert engine.get_instance("ord-1").state == "procurement_review"


def test_engine_start_requires_create_role(config):
    """Пользователь без роли запуска не может запустить процесс."""
    engine = ProcessEngine(
        config.registry, config.objects, config.templates, config.users
    )
    # belova = lawyer, create_roles = [manager]
    with pytest.raises(Rejected):
        engine.start("belova", "ord-1")


def test_engine_start_missing_template(config):
    """Объект без подходящего шаблона не запускается (например, component)."""
    engine = ProcessEngine(
        config.registry, config.objects, config.templates, config.users
    )
    with pytest.raises(Rejected):
        engine.start("smirnov", "comp-1")


def test_actions_use_configuration_not_hardcoded():
    """Названия состояний и действий приходят из конфигурации."""
    from pathlib import Path

    from orderproc.loader import load_configuration

    cfg = load_configuration(Path(__file__).resolve().parents[1] / "config")
    template = cfg.templates["customer_order"]
    assert template.states["draft"].initial is True
    assert template.states["approved"].final is True
    assert template.states["rejected"].final is True
    # действие submit в состоянии draft существует
    assert len(template.transitions("draft", "submit")) == 1
    # действие approve из procurement_review имеет ровно два кандидата
    assert len(template.transitions("procurement_review", "approve")) == 2


def test_role_hint_lists_eligible_users(config):
    """Отказ по роли подсказывает ФИО тех, кто может выполнить шаг."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    engine.start("kuznetsov", "so-1")
    # Nikita имеет роль nemosh, а в preparing нужна manager.
    with pytest.raises(Rejected) as excinfo:
        engine.act("Nikita", "so-1", "submit")
    reason = excinfo.value.reason
    assert "manager" in reason
    assert "Могут выполнить" in reason
    # В подсказке перечислены ФИО пользователей с ролью manager.
    assert "Кузнецов К. К." in reason
    assert "Гусев Г. Г." in reason  # у gusev все роли


def test_start_role_hint_lists_eligible_users(config):
    """Отказ при запуске тоже подсказывает, у кого есть роль запуска."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    with pytest.raises(Rejected) as excinfo:
        engine.start("Nikita", "so-1")  # create_roles = [manager]
    reason = excinfo.value.reason
    assert "manager" in reason
    assert "Могут выполнить" in reason
    assert "Кузнецов К. К." in reason


def test_condition_rejection_describes_required_condition(config):
    """Отказ по условию описывает, что нужно для выполнения перехода."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    engine.start("kuznetsov", "so-1")
    engine.start("fedorov", "firm-1")
    with pytest.raises(Rejected) as excinfo:
        engine.act("kuznetsov", "so-1", "submit")
    reason = excinfo.value.reason
    assert "Условие перехода не выполнено" in reason
    # Указано целевое состояние и требуемые условия с текущими значениями.
    assert "Готов к подтверждению" in reason
    assert "customer" in reason and "verified" in reason
    assert "approve" in reason
    assert "1…100000" in reason  # диапазон суммы


def test_condition_rejection_shows_current_bad_value(config):
    """В описании условия видно текущее (не подходящее) значение."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    engine.start("kuznetsov", "so-3")  # amount = 200000, максимум 100000
    with pytest.raises(Rejected) as excinfo:
        engine.act("kuznetsov", "so-3", "submit")
    reason = excinfo.value.reason
    assert "сейчас: 200000" in reason


def test_dnf_condition_description_lists_all_branches(config):
    """Для перехода с ДНФ (несколько кандидатов) описаны все условия."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    engine.start("kuznetsov", "ord-amount-over")  # сумма выше максимума
    with pytest.raises(Rejected) as excinfo:
        engine.act("kuznetsov", "ord-amount-over", "submit")
    # Одно целевое состояние -> одна строка описания с И-условиями.
    reason = excinfo.value.reason
    assert "нужно:" in reason.lower() or "нужно:" in reason
    assert "amount" in reason


def test_condition_message_lists_all_candidate_transitions(config):
    """Если у действия несколько переходов, в отказе описаны все ветви.

    Проверяем на действии approve из procurement_review, у которого два
    перехода (упрощённое согласование и полный маршрут).
    """
    from orderproc.engine import ProcessEngine

    engine = ProcessEngine(
        config.registry, config.objects, config.templates, config.users
    )
    template = config.templates["customer_order"]
    obj = config.objects["ord-1"]
    ctx = engine._context()
    transitions = template.transitions("procurement_review", "approve")
    message = engine._condition_message(template, "approve", transitions, obj, ctx)
    # Обе ветви (два целевых состояния) присутствуют в описании.
    assert "approved" in message.lower() or "Согласован" in message
    assert "director_approval" in message or "руководител" in message.lower()
    assert "ИЛИ" in message  # внутри ветвей используется И/ИЛИ


def test_condition_message_lists_suitable_objects(config):
    """Отказ по условию подсказывает объекты, на которых процесс пройдёт."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    # Одобряем заказчиков обоих заказов, чтобы их условия стали выполнимыми.
    engine.start("fedorov", "firm-1")
    engine.act("fedorov", "firm-1", "approve")
    engine.start("fedorov", "firm-2")
    engine.act("fedorov", "firm-2", "approve")
    # so-3: сумма 200000 выше максимума 100000 -> отказ, но so-1 и so-2 подходят.
    engine.start("kuznetsov", "so-3")
    with pytest.raises(Rejected) as excinfo:
        engine.act("kuznetsov", "so-3", "submit")
    reason = excinfo.value.reason
    # Объясняется, что такое «тот же класс», и перечисляются подходящие объекты.
    assert "Тот же класс" in reason
    assert "Заказ на поставку" in reason and "supply_order" in reason
    assert "so-1" in reason and "so-2" in reason
    # Сам проблемный объект в список подходящих не попадает.
    assert "so-3" not in reason.split("Тот же класс")[1]


def test_suitable_objects_are_same_class_only(config):
    """В подходящие объекты попадают только объекты того же класса."""
    from orderproc.loader import build_engine

    engine = build_engine(config)
    engine.start("fedorov", "firm-1")
    engine.act("fedorov", "firm-1", "approve")
    engine.start("fedorov", "firm-2")
    engine.act("fedorov", "firm-2", "approve")
    engine.start("kuznetsov", "so-3")
    template = config.templates["supply_order"]
    obj = config.objects["so-3"]
    ctx = engine._context()
    suitable = engine._suitable_objects(template, "submit", obj, ctx)
    # Только заказы на поставку, без фирм и объектов других классов.
    assert set(suitable) <= {"so-1", "so-2"}
    assert all(config.objects[i].class_id == "supply_order" for i in suitable)
