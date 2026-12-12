"""Тесты механизма составности и агрегатора, предикатов и ДНФ."""

from orderproc.expressions import Context


def test_default_and_null_values(config):
    """default подставляется для пропущенного поля; явный null остаётся незаданным."""
    objects = config.objects
    # unit-3: designation пропущен -> default "UNIT-01"
    assert objects["unit-3"].values["designation"] == "UNIT-01"
    # ord-no-number: number = null явно -> остаётся незаданным
    assert objects["ord-no-number"].values["number"] is None
    # ord-1: amount явно 40000
    assert objects["ord-1"].values["amount"] == 40000
    # Незаданный состав -> пустой список
    assert objects["ord-empty-units"].values["units"] == []


def test_composition_registry_and_bounds(config):
    """Параметр-состав опознаётся, границы количества берутся из описания класса."""
    units_param = config.registry.param("customer_order", "units")
    assert units_param.is_composition
    assert units_param.bounds() == (1, 4)
    components_param = config.registry.param("unit", "components")
    assert components_param.is_composition
    assert components_param.bounds() == (1, 6)


def test_predicate_units_complete_all(config):
    """Путь units.components с агрегатором all: у каждого узла число в диапазоне."""
    from orderproc.expressions import build_predicate

    ctx = Context(config.registry, config.objects)
    pred = build_predicate(
        {"parameter": "units.components", "operator": "in_range", "aggregate": "all"}
    )
    # ord-1 -> [unit-1], у unit-1 2 комплектующих (1..6) -> истина
    assert pred.eval(config.objects["ord-1"], ctx) is True
    # ord-incomplete -> [unit-bad], у него 7 комплектующих -> ложь
    assert pred.eval(config.objects["ord-incomplete"], ctx) is False


def test_aggregate_all_vs_any_empty(config):
    """Для пустого состава all истинен, any ложен."""
    from orderproc.aggregates import AllAggregate, AnyAggregate

    assert AllAggregate().apply([]) is True
    assert AnyAggregate().apply([]) is False
    assert AnyAggregate().apply([False, True]) is True
    assert AllAggregate().apply([True, False]) is False


def test_unknown_aggregate_raises(config):
    """Неподдерживаемый агрегатор — понятная ошибка, а не подмена."""
    from orderproc.aggregates import make_aggregate
    import pytest

    with pytest.raises(ValueError):
        make_aggregate("majority")


def test_filled_predicate_null_and_default(config):
    """filled: явный null -> ложь; подставленный default -> истина."""
    from orderproc.expressions import build_predicate

    ctx = Context(config.registry, config.objects)
    filled = build_predicate({"parameter": "number", "operator": "filled"})
    assert filled.eval(config.objects["ord-1"], ctx) is True
    assert filled.eval(config.objects["ord-no-number"], ctx) is False


def test_in_range_amount(config):
    """in_range по скалярному параметру использует min/max класса."""
    from orderproc.expressions import build_predicate

    ctx = Context(config.registry, config.objects)
    in_range = build_predicate({"parameter": "amount", "operator": "in_range"})
    assert in_range.eval(config.objects["ord-1"], ctx) is True
    # ord-amount-over: 2 000 000 > max 1 000 000
    assert in_range.eval(config.objects["ord-amount-over"], ctx) is False


def test_dnf_or_grouping(config):
    """Переход approve -> approved срабатывает по любой из двух групп ДНФ."""
    from orderproc.engine import ProcessEngine
    from orderproc.loader import build_engine
    from orderproc.service import ProcessService
    from orderproc.audit import MemoryLog

    def fresh():
        engine = build_engine(config)
        return ProcessService(engine, MemoryLog()), engine

    # ord-1: мелкий (<=50000), normal -> первая группа (small_amount)
    svc, engine = fresh()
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
    assert entry["state_after"] == "approved"

    # ord-urgent: мелкий и срочный -> вторая группа (is_urgent), первая ложна т.к. not is_strategic истинно...
    svc, engine = fresh()
    svc.send({"type": "start", "user": "kuznetsov", "object": "ord-urgent"})
    for user, act in [
        ("kuznetsov", "submit"),
        ("kuznetsov", "confirm"),
        ("smirnov", "approve"),
        ("popova", "approve"),
        ("volkova", "approve"),
    ]:
        svc.send({"type": "action", "user": user, "object": "ord-urgent", "action": act})
    entry = svc.send(
        {"type": "action", "user": "orlov", "object": "ord-urgent", "action": "approve"}
    )
    assert entry["state_after"] == "approved"


def test_dnf_branch_to_director_and_back(config):
    """Крупный заказ идёт к руководителю, затем возврат на снабжение."""
    from orderproc.loader import build_engine
    from orderproc.service import ProcessService
    from orderproc.audit import MemoryLog

    engine = build_engine(config)
    svc = ProcessService(engine, MemoryLog())
    svc.send({"type": "start", "user": "kuznetsov", "object": "ord-mid"})
    for user, act in [
        ("kuznetsov", "submit"),
        ("kuznetsov", "confirm"),
        ("smirnov", "approve"),
        ("popova", "approve"),
        ("volkova", "approve"),
    ]:
        svc.send({"type": "action", "user": user, "object": "ord-mid", "action": act})
    # ord-mid: 75000, normal -> не мелкий и не срочный -> к руководителю
    entry = svc.send(
        {"type": "action", "user": "orlov", "object": "ord-mid", "action": "approve"}
    )
    assert entry["state_after"] == "director_approval"
    # возврат на снабжение
    entry = svc.send(
        {"type": "action", "user": "sokolov", "object": "ord-mid", "action": "return"}
    )
    assert entry["state_after"] == "procurement_review"


def test_strategic_goes_to_director(config):
    """Стратегический приоритет направляет к руководителю независимо от суммы."""
    from orderproc.loader import build_engine
    from orderproc.service import ProcessService
    from orderproc.audit import MemoryLog

    engine = build_engine(config)
    svc = ProcessService(engine, MemoryLog())
    svc.send({"type": "start", "user": "kuznetsov", "object": "ord-strategic"})
    for user, act in [
        ("kuznetsov", "submit"),
        ("kuznetsov", "confirm"),
        ("smirnov", "approve"),
        ("popova", "approve"),
        ("volkova", "approve"),
    ]:
        svc.send({"type": "action", "user": user, "object": "ord-strategic", "action": act})
    # стратегический -> director_approval, несмотря на сумму 60000 (вторая группа ложна,
    # первая группа is_strategic истинна)
    entry = svc.send(
        {"type": "action", "user": "orlov", "object": "ord-strategic", "action": "approve"}
    )
    assert entry["state_after"] == "director_approval"
    # далее руководитель -> подготовка договора -> approved
    entry = svc.send(
        {"type": "action", "user": "sokolov", "object": "ord-strategic", "action": "approve"}
    )
    assert entry["state_after"] == "contract_preparation"
    entry = svc.send(
        {"type": "action", "user": "belova", "object": "ord-strategic", "action": "approve"}
    )
    assert entry["state_after"] == "approved"


def test_multi_role_user_can_act(config):
    """Пользователь с несколькими ролями проходит разные состояния."""
    from orderproc.loader import build_engine
    from orderproc.service import ProcessService
    from orderproc.audit import MemoryLog

    engine = build_engine(config)
    svc = ProcessService(engine, MemoryLog())
    # morozov = [director, financier]
    svc.send({"type": "start", "user": "kuznetsov", "object": "ord-mid"})
    for user, act in [
        ("kuznetsov", "submit"),
        ("kuznetsov", "confirm"),
        ("smirnov", "approve"),
        ("popova", "approve"),
    ]:
        svc.send({"type": "action", "user": user, "object": "ord-mid", "action": act})
    entry = svc.send(
        {"type": "action", "user": "morozov", "object": "ord-mid", "action": "approve"}
    )
    assert entry["result"] == "accepted"
    assert entry["state_after"] == "procurement_review"


def test_all_roles_user(config):
    """gusev (все роли) может запускать процесс и выполнять любые шаги."""
    from orderproc.loader import build_engine
    from orderproc.service import ProcessService
    from orderproc.audit import MemoryLog

    engine = build_engine(config)
    svc = ProcessService(engine, MemoryLog())
    users = config.users
    assert "director" in users["gusev"].roles
    assert "manager" in users["gusev"].roles
    entry = svc.send({"type": "start", "user": "gusev", "object": "ord-1"})
    assert entry["result"] == "accepted"
    for act in ["submit", "confirm", "approve", "approve", "approve", "approve"]:
        entry = svc.send(
            {"type": "action", "user": "gusev", "object": "ord-1", "action": act}
        )
        assert entry["result"] == "accepted", entry["reason"]
    assert entry["state_after"] == "approved"
