"""Тесты команд: запуск, действия, роли, условия, конечные состояния, лог.

Распределение ролей в конфигурации:
    kuznetsov — manager (запуск, submit, confirm)
    smirnov   — technologist (техническое согласование)
    popova    — economist (расчёт стоимости)
    volkova   — financier (финансовое согласование)
    orlov     — procurement (снабжение)
    sokolov   — director (утверждение)
    belova    — lawyer (подготовка договора)
    morozov   — director, financier
    gusev     — все роли
    Nikita    — nemosh (роль без прав)
"""

import json
from io import StringIO

from orderproc.audit import JsonLinesLog
from orderproc.service import ProcessService

from conftest import run

FULL_ROUTE_ORD1 = [
    {"type": "start", "user": "kuznetsov", "object": "ord-1"},
    {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "submit"},
    {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "confirm"},
    {"type": "action", "user": "smirnov", "object": "ord-1", "action": "approve"},
    {"type": "action", "user": "popova", "object": "ord-1", "action": "approve"},
    {"type": "action", "user": "volkova", "object": "ord-1", "action": "approve"},
    {"type": "action", "user": "orlov", "object": "ord-1", "action": "approve"},
]


def test_successful_route_to_final_state(service, engine, log):
    """Основной маршрут до конечного состояния approved."""
    entries = run(service, *FULL_ROUTE_ORD1)
    assert all(e["result"] == "accepted" for e in entries), [
        e["reason"] for e in entries
    ]
    assert engine.get_instance("ord-1").state == "approved"
    assert entries[0]["state_before"] is None
    assert entries[0]["state_after"] == "draft"
    assert entries[-1]["state_after"] == "approved"
    assert len(log.entries) == len(FULL_ROUTE_ORD1)


def test_return_to_previous_stage(service, engine):
    """Возврат на предыдущий этап."""
    run(
        service,
        {"type": "start", "user": "kuznetsov", "object": "ord-1"},
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "submit"},
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "confirm"},
        {"type": "action", "user": "smirnov", "object": "ord-1", "action": "approve"},
    )
    assert engine.get_instance("ord-1").state == "cost_estimation"
    entry = service.send(
        {"type": "action", "user": "popova", "object": "ord-1", "action": "return"}
    )
    assert entry["result"] == "accepted"
    assert engine.get_instance("ord-1").state == "technical_review"


def test_reject_without_required_role(service, engine):
    """Отказ пользователю без необходимой роли; состояние не меняется."""
    run(
        service,
        {"type": "start", "user": "kuznetsov", "object": "ord-1"},
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "submit"},
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "confirm"},
    )
    # kuznetsov — manager, а в состоянии technical_review нужна роль technologist.
    entry = service.send(
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "approve"}
    )
    assert entry["result"] == "rejected"
    assert "роль" in entry["reason"].lower()
    assert entry["state_before"] == "technical_review"
    assert entry["state_after"] == "technical_review"
    assert engine.get_instance("ord-1").state == "technical_review"


def test_reject_when_condition_fails(service, engine):
    """Отказ при невыполненном условии перехода (неполный состав)."""
    run(service, {"type": "start", "user": "kuznetsov", "object": "ord-incomplete"})
    entry = service.send(
        {"type": "action", "user": "kuznetsov", "object": "ord-incomplete", "action": "submit"}
    )
    assert entry["result"] == "rejected"
    assert "условие" in entry["reason"].lower()
    assert engine.get_instance("ord-incomplete").state == "draft"


def test_repeat_start_rejected(service, engine):
    """Повторный запуск над объектом отклоняется; состояние сохраняется."""
    service.send({"type": "start", "user": "kuznetsov", "object": "ord-1"})
    entry = service.send({"type": "start", "user": "kuznetsov", "object": "ord-1"})
    assert entry["result"] == "rejected"
    assert entry["state_before"] == "draft"
    assert entry["state_after"] == "draft"


def test_unknown_user_rejected(config, log):
    """Неизвестный пользователь — отказ с записью в лог."""
    from orderproc.loader import build_engine

    service = ProcessService(build_engine(config), log)
    entry = service.send({"type": "start", "user": "nobody", "object": "ord-1"})
    assert entry["result"] == "rejected"
    assert entry["user"] == "nobody"


def test_user_without_start_role_rejected(service, engine):
    """Пользователь с ролью без прав запуска не может запустить процесс."""
    # Nikita имеет только роль nemosh, create_roles = [manager].
    entry = service.send({"type": "start", "user": "Nikita", "object": "ord-1"})
    assert entry["result"] == "rejected"
    assert "роль" in entry["reason"].lower()
    assert engine.get_instance("ord-1") is None


def test_action_on_missing_process_rejected(service):
    """Действие без запущенного процесса — отказ."""
    entry = service.send(
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "submit"}
    )
    assert entry["result"] == "rejected"
    assert "не запущен" in entry["reason"]


def test_actions_forbidden_in_final_state(service, engine):
    """Из конечного состояния действия не выполняются."""
    run(service, *FULL_ROUTE_ORD1)
    entry = service.send(
        {"type": "action", "user": "orlov", "object": "ord-1", "action": "approve"}
    )
    assert entry["result"] == "rejected"
    assert engine.get_instance("ord-1").state == "approved"


def test_invalid_command_reports_error(service, log):
    """Некорректная команда — понятная ошибка и запись в лог."""
    entry = service.send({"type": "teleport", "user": "kuznetsov", "object": "ord-1"})
    assert entry["result"] == "error"
    assert "команд" in entry["reason"].lower()


def test_log_is_jsonl_serializable(config):
    """Записи журнала сериализуются в JSON (по одному объекту на строку)."""
    from orderproc.loader import build_engine

    buffer = StringIO()
    service = ProcessService(build_engine(config), JsonLinesLog(buffer))
    service.send({"type": "start", "user": "kuznetsov", "object": "ord-1"})
    service.send(
        {"type": "action", "user": "kuznetsov", "object": "ord-1", "action": "submit"}
    )
    lines = [ln for ln in buffer.getvalue().splitlines() if ln.strip()]
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert {
        "kind",
        "id",
        "command",
        "user",
        "object",
        "state_before",
        "state_after",
        "last_action",
        "result",
        "reason",
    }.issubset(set(first))
    assert first["kind"] == "command"
    assert first["result"] == "accepted"
