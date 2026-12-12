"""Тесты взаимодействия процессов (задание 3-1-2).

Проверяются обязательные сценарии из раздела 4 задания:
  1. Проверки состояния и последнего успешного действия связанного процесса:
     отказ зависимого перехода, затем успех после изменения связанного
     процесса и повторной команды.
  2. Порождение события успешным переходом и изменение процесса получателя.
  3. Отсутствие событий при отказе исходного действия.
  4. Отказ доставки незапущенному получателю: источник не откатывается,
     причина есть в логе.
  5. Возможность по логу проследить команду и порождённое ею событие.

Дополнительно проверяются именованные связи, пустая связь, незаданное
последнее действие и ручная доставка события движком.
"""

from orderproc.audit import MemoryLog
from orderproc.engine import ProcessEngine
from orderproc.loader import build_engine
from orderproc.service import ProcessService


def make_service(config):
    engine = build_engine(config)
    log = MemoryLog()
    return ProcessService(engine, log), engine, log


def events_of(log):
    return [e for e in log.entries if e.get("kind") == "event"]


# --- 1. Именованные связи и доступ к связанному процессу ---------------------

def test_links_are_loaded(config):
    """Связи читаются из конфигурации отдельно от значений параметров."""
    so1 = config.objects["so-1"]
    firm1 = config.objects["firm-1"]
    assert so1.links["customer"] == ["firm-1"]
    assert firm1.links["orders"] == ["so-1"]
    # Связи направленные: ссылка заказа не создаёт обратную автоматически.
    assert "orders" not in so1.links
    # У firm-3 связь orders пуста.
    assert config.objects["firm-3"].link("orders") == []


def test_process_predicate_state_and_last_action(config):
    """Предикат процесса: состояние и последнее успешное действие."""
    from orderproc.expressions import Context, build_predicate

    engine = build_engine(config)
    engine.start("fedorov", "firm-1")
    ctx = Context(config.registry, config.objects, engine.get_instance)

    # Состояние и последнее действие сравниваются с заданными значениями.
    is_checking = build_predicate(
        {"process": "customer", "field": "state", "operator": "=",
         "value": "checking", "aggregate": "all"}
    )
    # Предикат вычисляется относительно объекта заказа so-1 (у него связь customer).
    so1 = config.objects["so-1"]
    assert is_checking.eval(so1, ctx) is True

    engine.act("fedorov", "firm-1", "approve")
    assert build_predicate(
        {"process": "customer", "field": "last_action", "operator": "=",
         "value": "approve", "aggregate": "all"}
    ).eval(so1, ctx) is True
    assert build_predicate(
        {"process": "customer", "field": "last_action", "operator": "=",
         "value": "revise", "aggregate": "all"}
    ).eval(so1, ctx) is False


def test_last_action_unset_is_false_even_for_not_equal(config):
    """После запуска последнее действие не задано: ложна и проверка !=."""
    from orderproc.expressions import Context, build_predicate

    engine = build_engine(config)
    engine.start("fedorov", "firm-1")
    ctx = Context(config.registry, config.objects, engine.get_instance)
    so1 = config.objects["so-1"]
    for op, expected in (("=", False), ("!=", False)):
        pred = build_predicate(
            {"process": "customer", "field": "last_action", "operator": op,
             "value": "approve", "aggregate": "all"}
        )
        assert pred.eval(so1, ctx) is expected


def test_process_not_started_is_false(config):
    """Если процесс по связи не запущен, результат проверки ложен."""
    from orderproc.expressions import Context, build_predicate

    engine = build_engine(config)  # процессы не запущены
    ctx = Context(config.registry, config.objects, engine.get_instance)
    so1 = config.objects["so-1"]
    pred = build_predicate(
        {"process": "customer", "field": "state", "operator": "=",
         "value": "verified", "aggregate": "all"}
    )
    assert pred.eval(so1, ctx) is False


def test_empty_link_is_false_even_for_all(config):
    """Пустая связь даёт ложь даже с агрегатором all."""
    from orderproc.expressions import Context, build_predicate

    engine = build_engine(config)
    ctx = Context(config.registry, config.objects, engine.get_instance)
    pred = build_predicate(
        {"process": "orders", "field": "state", "operator": "=",
         "value": "preparing", "aggregate": "all"}
    )
    # У firm-3 связь orders пуста -> весь предикат ложен.
    assert pred.eval(config.objects["firm-3"], ctx) is False


# --- 2. Согласование через условие ------------------------------------------

def test_conditional_transition_rejected_then_succeeds(config):
    """Отказ зависимого перехода, затем успех после изменения связанного процесса."""
    svc, engine, log = make_service(config)
    svc.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    svc.send({"type": "start", "user": "fedorov", "object": "firm-1"})

    # Заказчик ещё в checking -> submit отклоняется.
    entry = svc.send(
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"}
    )
    assert entry["result"] == "rejected"
    assert "условие" in entry["reason"].lower()
    assert engine.get_instance("so-1").state == "preparing"

    # Проверяющий одобряет заказчика.
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"})

    # Повторная команда менеджера -> переход выполняется.
    entry = svc.send(
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"}
    )
    assert entry["result"] == "accepted"
    assert engine.get_instance("so-1").state == "ready"


def test_confirm_requires_customer_approved(config):
    """confirm требует и состояния verified, и последнего действия approve."""
    svc, engine, _ = make_service(config)
    svc.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    svc.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"})
    svc.send({"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"})
    entry = svc.send(
        {"type": "action", "user": "kuznetsov", "object": "so-1", "action": "confirm"}
    )
    assert entry["result"] == "accepted"
    assert engine.get_instance("so-1").state == "done"


# --- 3. Взаимодействие через событие ----------------------------------------

def test_event_changes_receiver_state(config):
    """Успешный переход источника порождает событие и меняет процесс получателя."""
    svc, engine, log = make_service(config)
    svc.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    svc.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"})
    svc.send({"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"})
    assert engine.get_instance("so-1").state == "ready"

    # revise у заказчика -> событие customer_changed возвращает заказ в preparing.
    entry = svc.send(
        {"type": "action", "user": "fedorov", "object": "firm-1", "action": "revise"}
    )
    assert entry["result"] == "accepted"
    assert engine.get_instance("firm-1").state == "checking"
    assert engine.get_instance("so-1").state == "preparing"

    evs = events_of(log)
    assert len(evs) == 1
    assert evs[0]["event"] == "customer_changed"
    assert evs[0]["source"] == "firm-1"
    assert evs[0]["object"] == "so-1"
    assert evs[0]["state_before"] == "ready"
    assert evs[0]["state_after"] == "preparing"
    assert evs[0]["result"] == "accepted"


def test_event_log_links_command_and_event(config):
    """По логу можно проследить команду и порождённое ею событие."""
    svc, _, log = make_service(config)
    svc.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    svc.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"})
    svc.send({"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"})
    command_entry = svc.send(
        {"type": "action", "user": "fedorov", "object": "firm-1", "action": "revise"}
    )
    evt = events_of(log)[-1]
    # Запись события ссылается на идентификатор породившей команды.
    assert evt["cause"] == command_entry["id"]
    # Записи различимы: команда и событие имеют разный kind и поля.
    assert command_entry["kind"] == "command"
    assert evt["kind"] == "event"


def test_event_does_not_change_last_action(config):
    """Обработка события не меняет принятое решение получателя."""
    svc, engine, _ = make_service(config)
    svc.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    svc.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"})
    svc.send({"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"})
    # До события last_action заказа = submit.
    assert engine.get_instance("so-1").last_action == "submit"
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "revise"})
    # Событие вернуло заказ в preparing, но last_action остался submit.
    assert engine.get_instance("so-1").state == "preparing"
    assert engine.get_instance("so-1").last_action == "submit"


# --- 4. Отсутствие событий при отказе исходного действия --------------------

def test_no_event_when_source_action_rejected(config):
    """Отказ исходного действия не порождает событий."""
    svc, _, log = make_service(config)
    svc.send({"type": "start", "user": "fedorov", "object": "firm-3"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-3", "action": "approve"})
    # Повторный approve в состоянии verified недопустим -> отказ, событий нет.
    entry = svc.send(
        {"type": "action", "user": "fedorov", "object": "firm-3", "action": "approve"}
    )
    assert entry["result"] == "rejected"
    assert events_of(log) == []


def test_emit_with_empty_link_rejects_transition(config):
    """Переход с отправкой при пустой связи отклоняется, состояние не меняется."""
    svc, engine, log = make_service(config)
    svc.send({"type": "start", "user": "fedorov", "object": "firm-3"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-3", "action": "approve"})
    # У firm-3 связь orders пуста -> revise отклоняется.
    entry = svc.send(
        {"type": "action", "user": "fedorov", "object": "firm-3", "action": "revise"}
    )
    assert entry["result"] == "rejected"
    assert "связь" in entry["reason"].lower()
    assert engine.get_instance("firm-3").state == "verified"
    assert events_of(log) == []


# --- 5. Отказ доставки незапущенному получателю -----------------------------

def test_delivery_failure_does_not_rollback_source(config):
    """Отказ доставки: источник не откатывается, причина есть в логе."""
    svc, engine, log = make_service(config)
    # Процесс фирмы запущен, процесс её заказа so-2 — НЕТ.
    svc.send({"type": "start", "user": "fedorov", "object": "firm-2"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-2", "action": "approve"})
    entry = svc.send(
        {"type": "action", "user": "fedorov", "object": "firm-2", "action": "revise"}
    )
    # Исходный переход выполнен: фирма вернулась в checking.
    assert entry["result"] == "accepted"
    assert engine.get_instance("firm-2").state == "checking"
    # Событие создано, но доставка отклонена; это отдельная запись журнала.
    evs = events_of(log)
    assert len(evs) == 1
    assert evs[0]["result"] == "rejected"
    assert "не запущен" in evs[0]["reason"]


def test_event_to_final_receiver_rejected(config):
    """Событие завершённому получателю отклоняется с отдельной записью."""
    svc, engine, log = make_service(config)
    svc.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    svc.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "approve"})
    svc.send({"type": "action", "user": "kuznetsov", "object": "so-1", "action": "submit"})
    svc.send({"type": "action", "user": "kuznetsov", "object": "so-1", "action": "confirm"})
    assert engine.get_instance("so-1").state == "done"
    svc.send({"type": "action", "user": "fedorov", "object": "firm-1", "action": "revise"})
    evs = events_of(log)
    assert evs[-1]["result"] == "rejected"
    assert evs[-1]["state_before"] == "done"
    assert evs[-1]["state_after"] == "done"


# --- Общий механизм: доставка события движком напрямую ----------------------

def test_engine_handle_event_directly(config):
    """Движок умеет обрабатывать событие без пользовательской команды."""
    from orderproc.events import Event

    engine = build_engine(config)
    engine.start("kuznetsov", "so-1")
    engine.start("fedorov", "firm-1")
    engine.act("fedorov", "firm-1", "approve")
    engine.act("kuznetsov", "so-1", "submit")
    assert engine.get_instance("so-1").state == "ready"
    engine.handle_event(Event(name="customer_changed", source="firm-1", target="so-1"))
    assert engine.get_instance("so-1").state == "preparing"


def test_event_from_wrong_source_rejected(config):
    """Отправитель, не входящий в связь получателя, не может выполнить переход."""
    from orderproc.events import Event

    engine = build_engine(config)
    engine.start("kuznetsov", "so-1")
    engine.start("fedorov", "firm-1")
    engine.act("fedorov", "firm-1", "approve")
    engine.act("kuznetsov", "so-1", "submit")
    import pytest
    from orderproc.engine import Rejected

    # firm-2 не входит в связь customer заказа so-1.
    with pytest.raises(Rejected):
        engine.handle_event(Event(name="customer_changed", source="firm-2", target="so-1"))
    assert engine.get_instance("so-1").state == "ready"
