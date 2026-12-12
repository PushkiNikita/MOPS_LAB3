"""Тесты веб-интерфейса: снимок состояния, команды, события, сброс.

Проверяем прикладной слой WebApp (snapshot/send/reset) и один сквозной запрос
через реальный HTTP-сервер, чтобы убедиться, что маршруты работают.
"""

import json
import threading
import urllib.request

import pytest

from orderproc.webapp import WebApp, make_server


@pytest.fixture
def app(config):
    return WebApp(config)


def test_snapshot_lists_configuration(app):
    """Снимок содержит пользователей, роли, объекты и связи."""
    snap = app.snapshot()
    assert snap["users"]
    assert snap["roles"]
    assert len(snap["objects"]) == len(app.config.objects)
    assert snap["processes"] == {}
    assert snap["log"] == []
    # Связи объектов присутствуют в снимке.
    so1 = next(o for o in snap["objects"] if o["id"] == "so-1")
    assert so1["links"]["customer"] == ["firm-1"]
    assert so1["has_template"] is True


def test_snapshot_lists_classes(app):
    """Снимок содержит справочник классов предметной области."""
    snap = app.snapshot()
    classes = {c["id"]: c for c in snap["classes"]}
    assert set(classes) == {
        "customer_order", "unit", "component", "firm", "supply_order"
    }
    assert classes["supply_order"]["title"] == "Заказ на поставку"
    assert classes["supply_order"]["has_template"] is True
    # Класс без шаблона (входит только в состав).
    assert classes["component"]["has_template"] is False
    # Число объектов класса совпадает с конфигурацией.
    n_supply = sum(1 for o in snap["objects"] if o["class_id"] == "supply_order")
    assert classes["supply_order"]["objects"] == n_supply


def test_start_returns_process_state(app):
    """Команда start запускает процесс, снимок отражает состояние."""
    result = app.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    assert result["entries"][-1]["result"] == "accepted"
    proc = result["state"]["processes"]["so-1"]
    assert proc["state"] == "preparing"
    assert proc["last_action"] is None
    # Действия текущего состояния доступны интерфейсу.
    assert any(a["id"] == "submit" for a in proc["actions"])


def test_condition_then_event_through_app(app):
    """Полный сценарий взаимодействия через прикладной слой веб-сервера."""
    app.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    app.send({"type": "start", "user": "fedorov", "object": "firm-1"})

    r = app.send({"type": "action", "user": "kuznetsov", "object": "so-1",
                  "action": "submit"})
    assert r["entries"][-1]["result"] == "rejected"

    app.send({"type": "action", "user": "fedorov", "object": "firm-1",
              "action": "approve"})
    r = app.send({"type": "action", "user": "kuznetsov", "object": "so-1",
                  "action": "submit"})
    assert r["state"]["processes"]["so-1"]["state"] == "ready"

    # Событие от заказчика возвращает заказ и пишется отдельной записью.
    r = app.send({"type": "action", "user": "fedorov", "object": "firm-1",
                  "action": "revise"})
    evs = [e for e in r["entries"] if e["kind"] == "event"]
    assert evs and evs[-1]["event"] == "customer_changed"
    assert r["state"]["processes"]["so-1"]["state"] == "preparing"


def test_reset_clears_processes_and_log(app):
    app.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    app.reset()
    snap = app.snapshot()
    assert snap["processes"] == {}
    assert snap["log"] == []


def test_invalid_command_reports_error(app):
    r = app.send({"type": "teleport", "user": "x", "object": "y"})
    assert r["entries"][-1]["result"] == "error"


def test_snapshot_exposes_role_hints(app):
    """Снимок сообщает требуемые роли и тех, кто может выполнить действие."""
    app.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    proc = app.snapshot()["processes"]["so-1"]
    submit = next(a for a in proc["actions"] if a["id"] == "submit")
    assert submit["required_roles"] == [{"id": "manager", "title": "Менеджер"}]
    allowed_ids = {u["id"] for u in submit["allowed"]}
    assert {"kuznetsov", "gusev"} <= allowed_ids
    # У каждого допустимого пользователя есть имя (ФИО) и признак роли.
    for u in submit["allowed"]:
        assert u["has_role"] is True
    # Пользователь без прав попадает в denied.
    denied_ids = {u["id"] for u in submit["denied"]}
    assert "Nikita" in denied_ids and "belova" in denied_ids


def test_role_titles_are_exposed(app):
    """Названия ролей доступны интерфейсу."""
    snap = app.snapshot()
    assert snap["role_titles"]["manager"] == "Менеджер"
    assert snap["role_titles"]["inspector"] == "Проверяющий заказчиков"


def test_snapshot_exposes_required_conditions(app):
    """Снимок сообщает условия перехода и выполнены ли они."""
    app.send({"type": "start", "user": "kuznetsov", "object": "so-1"})
    app.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    proc = app.snapshot()["processes"]["so-1"]
    submit = next(a for a in proc["actions"] if a["id"] == "submit")
    assert submit["condition_satisfied"] is False  # заказчик ещё не проверен
    assert submit["conditions"], "условия перехода должны быть описаны"
    desc = submit["conditions"][0]["description"]
    assert "customer" in desc and "verified" in desc and "approve" in desc
    assert submit["conditions"][0]["target"] == "ready"

    # После approve заказчика условие выполнено.
    app.send({"type": "action", "user": "fedorov", "object": "firm-1",
              "action": "approve"})
    proc = app.snapshot()["processes"]["so-1"]
    submit = next(a for a in proc["actions"] if a["id"] == "submit")
    assert submit["condition_satisfied"] is True


def test_snapshot_exposes_suitable_objects(app):
    """Снимок сообщает объекты, на которых условие выполнится."""
    app.send({"type": "start", "user": "fedorov", "object": "firm-1"})
    app.send({"type": "action", "user": "fedorov", "object": "firm-1",
              "action": "approve"})
    app.send({"type": "start", "user": "fedorov", "object": "firm-2"})
    app.send({"type": "action", "user": "fedorov", "object": "firm-2",
              "action": "approve"})
    app.send({"type": "start", "user": "kuznetsov", "object": "so-3"})
    proc = app.snapshot()["processes"]["so-3"]
    submit = next(a for a in proc["actions"] if a["id"] == "submit")
    assert submit["condition_satisfied"] is False
    assert set(submit["suitable_objects"]) == {"so-1", "so-2"}


def test_object_exposes_start_roles(config):
    """Объект сообщает роли запуска и ФИО тех, кто может запустить процесс.

    Подсказка нужна, пока процесс ещё не запущен (после смены объекта).
    """
    app = WebApp(config)
    snap = app.snapshot()
    so1 = next(o for o in snap["objects"] if o["id"] == "so-1")
    info = so1["start_info"]
    assert info is not None
    assert info["required_roles"] == [{"id": "manager", "title": "Менеджер"}]
    allowed_ids = {u["id"] for u in info["allowed"]}
    assert {"kuznetsov", "gusev"} <= allowed_ids
    for u in info["allowed"]:
        assert u["has_role"] is True
    denied_ids = {u["id"] for u in info["denied"]}
    assert "Nikita" in denied_ids
    # У объекта без шаблона подсказки нет.
    comp = next(o for o in snap["objects"] if o["id"] == "comp-1")
    assert comp["start_info"] is None


def test_http_endpoints(config):
    """Сквозная проверка HTTP-маршрутов на реальном сервере."""
    server = make_server(config, "127.0.0.1", 0, quiet=True)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/") as resp:
            html = resp.read().decode("utf-8")
        assert "Исполнитель процессов" in html

        with urllib.request.urlopen(base + "/api/state") as resp:
            state = json.loads(resp.read().decode("utf-8"))
        assert state["objects"]

        payload = json.dumps(
            {"type": "start", "user": "kuznetsov", "object": "so-1"}
        ).encode("utf-8")
        req = urllib.request.Request(
            base + "/api/command", data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        assert result["entries"][-1]["result"] == "accepted"
    finally:
        server.shutdown()
        server.server_close()
