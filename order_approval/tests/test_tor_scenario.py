"""Сквозной сценарий по журналу ТОР (задание 3-2, вариант 3).

Воспроизводится журнал ТО и ремонта насосов и компрессоров СУГ
(ГОСТ Р 54982-2012, Прил. Ц): плановое обслуживание без дефектов, выявление и
устранение дефекта, повторное обслуживание одной и той же единицы, работа
разных подвидов и взаимодействие процессов оборудования и узлов.

Проверяются обязательные сценарии из раздела 4 задания 3-2:
  * воспроизведение журнала (сквозной прогон) с получением JSONL-лога;
  * сценарий планового ТО без дефектов;
  * выявление и устранение дефекта с изменением замеров (было → стало);
  * повторный цикл над одной единицей (сбой узла автоматически выводит агрегат
    в ТОиР, возврат по замечаниям, повторная приёмка);
  * взаимодействие процессов оборудования и узлов (условия и события);
  * отказ и ошибки (роль, приёмка без испытаний, повторный запуск).
"""

import json
from pathlib import Path

from orderproc.audit import MemoryLog
from orderproc.service import ProcessService

DEMO = Path(__file__).resolve().parents[1] / "demo" / "tor_commands.jsonl"


def load_demo_commands():
    cmds = []
    for line in DEMO.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cmds.append(json.loads(line))
    return cmds


def make_service(tor_config):
    from orderproc.loader import build_engine

    engine = build_engine(tor_config)
    log = MemoryLog()
    return ProcessService(engine, log), engine, log


# --- Сквозной прогон всего журнала ------------------------------------------

def test_full_journal_scenario(tor_config):
    """Весь сценарий проходит без неожиданных отказов и завершается в работе."""
    svc, engine, log = make_service(tor_config)
    accepted = 0
    unexpected = []
    for cmd in load_demo_commands():
        entry = svc.send(cmd)
        if entry["result"] == "accepted":
            accepted += 1
        else:
            # Единственный ожидаемый отказ — команда пользователя без роли (dudin).
            if cmd.get("user") != "dudin":
                unexpected.append((cmd, entry["reason"]))
    assert not unexpected, unexpected
    # Все три агрегата и их узлы после журнала снова в работе.
    for oid in ["pump-n1", "comp-k2", "pump-n3"]:
        assert engine.get_instance(oid).state == "operating"
    # Изменения замеров видны в объектах.
    assert tor_config.objects["pump-n1"].values["casing_temp"] == 44
    assert tor_config.objects["bearing-pu01"].values["vibration"] == 2.1
    assert tor_config.objects["motor-ed55"].values["insulation"] == 18.5
    assert accepted >= 30


def test_planned_maintenance_without_defects(tor_config):
    """Плановое ТО без дефектов: цикл эксплуатация → ТОиР → приёмка → эксплуатация."""
    svc, engine, _ = make_service(tor_config)
    for cmd in [
        {"type": "start", "user": "morozov", "object": "pump-n3"},
        {"type": "start", "user": "ilyin", "object": "motor-ed62"},
        {"type": "start", "user": "morozov", "object": "bearing-pu14"},
        {"type": "action", "user": "morozov", "object": "pump-n3", "action": "start_maintenance"},
        {"type": "action", "user": "ilyin", "object": "motor-ed62", "action": "bench_test",
         "meta": {"insulation": 35}},
        {"type": "action", "user": "morozov", "object": "bearing-pu14", "action": "bench_test",
         "meta": {"vibration": 1.9}},
        {"type": "action", "user": "morozov", "object": "pump-n3", "action": "sign_work"},
        {"type": "action", "user": "egorov", "object": "pump-n3", "action": "sign_check"},
    ]:
        entry = svc.send(cmd)
        assert entry["result"] == "accepted", entry["reason"]
    assert engine.get_instance("pump-n3").state == "operating"


# --- Выявление и устранение дефекта ------------------------------------------

def test_defect_detection_and_fix_with_measurements(tor_config):
    """Дефект фиксируется замером и устраняется: в логе видно «было → стало»."""
    svc, engine, log = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "start_maintenance"})
    # Фиксация дефекта: перегрев корпуса 64 °C.
    r1 = svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
                   "action": "record_defect", "meta": {"casing_temp": 64}})
    assert r1["changes"][0] == {
        "object": "pump-n1", "param": "casing_temp", "before": 42, "after": 64
    }
    # Устранение: 64 → 44.
    r2 = svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
                   "action": "fix_defect", "meta": {"casing_temp": 44}})
    assert r2["changes"][0]["before"] == 64
    assert r2["changes"][0]["after"] == 44
    assert engine.objects["pump-n1"].values["casing_temp"] == 44


def test_defect_in_node_motor_insulation(tor_config):
    """Дефект узла-электродвигателя: просадка изоляции, ремонт, испытание."""
    svc, engine, _ = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "comp-k2"})
    svc.send({"type": "start", "user": "ilyin", "object": "motor-ed55"})
    svc.send({"type": "start", "user": "morozov", "object": "bearing-pu08"})
    # Сбой двигателя: изоляция падает до 2,1 МОм.
    r = svc.send({"type": "action", "user": "ilyin", "object": "motor-ed55",
                  "action": "record_fault", "meta": {"insulation": 2.1}})
    assert r["changes"][0] == {
        "object": "motor-ed55", "param": "insulation", "before": 35, "after": 2.1
    }
    # Сбой узла автоматически вывел компрессор из эксплуатации в ТОиР.
    assert engine.get_instance("comp-k2").state == "maintenance"
    # Ремонт восстанавливает изоляцию.
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed55",
              "action": "repair", "meta": {"insulation": 18.5}})
    assert engine.objects["motor-ed55"].values["insulation"] == 18.5


# --- Повторный цикл над одной единицей --------------------------------------

def test_repeated_cycle_over_same_unit(tor_config):
    """Повторный цикл: сбой узла → ТОиР → замечания → доработка → приёмка."""
    svc, engine, log = make_service(tor_config)
    # Первый цикл: плановое ТО насоса Н-1.
    for cmd in [
        {"type": "start", "user": "morozov", "object": "pump-n1"},
        {"type": "start", "user": "ilyin", "object": "motor-ed41"},
        {"type": "start", "user": "morozov", "object": "bearing-pu01"},
        {"type": "action", "user": "morozov", "object": "pump-n1", "action": "start_maintenance"},
        {"type": "action", "user": "ilyin", "object": "motor-ed41", "action": "bench_test",
         "meta": {"insulation": 28}},
        {"type": "action", "user": "morozov", "object": "bearing-pu01", "action": "bench_test",
         "meta": {"vibration": 2.3}},
        {"type": "action", "user": "morozov", "object": "pump-n1", "action": "sign_work"},
        {"type": "action", "user": "egorov", "object": "pump-n1", "action": "sign_check"},
    ]:
        assert svc.send(cmd)["result"] == "accepted"
    assert engine.get_instance("pump-n1").state == "operating"

    # Второй цикл: сбой подшипникового узла (вибрация 6,4).
    svc.send({"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "record_fault", "meta": {"vibration": 6.4}})
    # Сбой узла по событию node_fault вывел агрегат из эксплуатации.
    assert engine.get_instance("pump-n1").state == "maintenance"
    # Исполнитель подписал, проверяющий вернул по замечаниям.
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1", "action": "sign_work"})
    svc.send({"type": "action", "user": "egorov", "object": "pump-n1", "action": "return_defects"})
    assert engine.get_instance("pump-n1").state == "maintenance"
    # Доработка узлов и повторная приёмка.
    svc.send({"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "repair", "meta": {"vibration": 2.1}})
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "bench_test", "meta": {"insulation": 28}})
    svc.send({"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "bench_test", "meta": {"vibration": 2.1}})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1", "action": "sign_work"})
    entry = svc.send({"type": "action", "user": "egorov", "object": "pump-n1",
                      "action": "sign_check"})
    assert entry["result"] == "accepted"
    assert engine.get_instance("pump-n1").state == "operating"


# --- Разные подвиды -----------------------------------------------------------

def test_two_subtypes_in_one_session(tor_config):
    """Насос и компрессор (разные подвиды) работают в одной сессии."""
    svc, engine, _ = make_service(tor_config)
    assert svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})["result"] == "accepted"
    assert svc.send({"type": "start", "user": "morozov", "object": "comp-k2"})["result"] == "accepted"
    # У обоих один и тот же шаблон процесса (общий для подвидов).
    assert engine.get_instance("pump-n1").template_class == "pump_unit"
    assert engine.get_instance("comp-k2").template_class == "pump_unit"


# --- Взаимодействие процессов оборудования и узлов ---------------------------

def test_interaction_condition_and_events(tor_config):
    """События агрегат↔узлы и условия приёмки по состояниям узлов."""
    svc, engine, log = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    svc.send({"type": "start", "user": "ilyin", "object": "motor-ed41"})
    svc.send({"type": "start", "user": "morozov", "object": "bearing-pu01"})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "start_maintenance"})
    # Событие maintenance_started перевело оба узла в ревизию.
    events = [e for e in log.entries if e.get("kind") == "event"]
    assert {e["event"] for e in events} == {"maintenance_started"}
    assert {e["object"] for e in events} == {"motor-ed41", "bearing-pu01"}
    # Узлы прошли стенд, исполнитель подписал.
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "bench_test", "meta": {"insulation": 28}})
    svc.send({"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "bench_test", "meta": {"vibration": 2.3}})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "sign_work"})
    # Приёмка проходит: узлы исправны и последнее действие — bench_test.
    entry = svc.send({"type": "action", "user": "egorov", "object": "pump-n1",
                      "action": "sign_check"})
    assert entry["result"] == "accepted"


def test_acceptance_rejected_without_bench_test(tor_config):
    """Приёмка невозможна, пока узел не прошёл стендовое испытание."""
    svc, engine, _ = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    svc.send({"type": "start", "user": "ilyin", "object": "motor-ed41"})
    svc.send({"type": "start", "user": "morozov", "object": "bearing-pu01"})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "start_maintenance"})
    # Узлы исправны, но последним действием был НЕ стенд (внешний осмотр).
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "clear_defect"})
    svc.send({"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "clear_defect"})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "sign_work"})
    entry = svc.send({"type": "action", "user": "egorov", "object": "pump-n1",
                      "action": "sign_check"})
    # Отказ: требуется именно стендовое испытание (last_action = bench_test).
    assert entry["result"] == "rejected"
    assert entry["state_after"] == "inspection"


def test_fault_then_auto_maintenance_and_recheck_event(tor_config):
    """Сбой узла выводит агрегат в ТОиР; возврат шлёт узлам recheck_required."""
    svc, engine, log = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    svc.send({"type": "start", "user": "ilyin", "object": "motor-ed41"})
    svc.send({"type": "start", "user": "morozov", "object": "bearing-pu01"})
    # Сбой двигателя (в состоянии эксплуатации).
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "record_fault", "meta": {"insulation": 2.1}})
    assert engine.get_instance("pump-n1").state == "maintenance"
    # Узлы вовлечены в ревизию событием maintenance_started от владельца.
    assert engine.get_instance("motor-ed41").state == "maintenance"
    assert engine.get_instance("bearing-pu01").state == "maintenance"
    # Восстанавливаем узлы и подписываем.
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "repair", "meta": {"insulation": 18.5}})
    svc.send({"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "bench_test", "meta": {"insulation": 18.5}})
    svc.send({"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "bench_test", "meta": {"vibration": 2.3}})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1", "action": "sign_work"})
    # Возврат по замечаниям: событие recheck_required узлам.
    entry = svc.send({"type": "action", "user": "egorov", "object": "pump-n1",
                      "action": "return_defects"})
    assert entry["result"] == "accepted"
    recheck = [e for e in log.entries if e.get("event") == "recheck_required"]
    assert {e["object"] for e in recheck} == {"motor-ed41", "bearing-pu01"}


# --- Отказы и ошибки ----------------------------------------------------------

def test_role_rejection_on_start(tor_config):
    """Пользователь без роли запуска не может запустить процесс."""
    svc, engine, _ = make_service(tor_config)
    entry = svc.send({"type": "start", "user": "dudin", "object": "pump-n1"})
    assert entry["result"] == "rejected"
    assert engine.get_instance("pump-n1") is None


def test_role_rejection_on_action(tor_config):
    """Пользователь без нужной роли не может выполнить приёмку."""
    svc, engine, _ = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "start_maintenance"})
    svc.send({"type": "action", "user": "morozov", "object": "pump-n1", "action": "sign_work"})
    # Приёмку выполняет проверяющий (inspector), а не слесарь.
    entry = svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
                      "action": "sign_check"})
    assert entry["result"] == "rejected"
    assert "роль" in entry["reason"].lower()


def test_repeat_start_rejected(tor_config):
    """Повторный запуск процесса над объектом отклоняется."""
    svc, engine, _ = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    entry = svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    assert entry["result"] == "rejected"
    assert engine.get_instance("pump-n1").state == "operating"


# --- Завершение процесса ------------------------------------------------------

def test_decommission_reaches_final_state(tor_config):
    """Вывод из эксплуатации переводит процесс агрегата в конечное состояние."""
    svc, engine, _ = make_service(tor_config)
    for cmd in [
        {"type": "start", "user": "morozov", "object": "pump-n3"},
        {"type": "start", "user": "ilyin", "object": "motor-ed62"},
        {"type": "start", "user": "morozov", "object": "bearing-pu14"},
        {"type": "action", "user": "morozov", "object": "pump-n3", "action": "start_maintenance"},
        {"type": "action", "user": "ilyin", "object": "motor-ed62", "action": "bench_test",
         "meta": {"insulation": 35}},
        {"type": "action", "user": "morozov", "object": "bearing-pu14", "action": "bench_test",
         "meta": {"vibration": 1.9}},
        {"type": "action", "user": "morozov", "object": "pump-n3", "action": "sign_work"},
        {"type": "action", "user": "egorov", "object": "pump-n3", "action": "sign_check"},
    ]:
        assert svc.send(cmd)["result"] == "accepted"
    # Вывод из эксплуатации (роль проверяющего) — конечное состояние.
    entry = svc.send({"type": "action", "user": "egorov", "object": "pump-n3",
                      "action": "decommission"})
    assert entry["result"] == "accepted"
    assert entry["state_after"] == "decommissioned"
    template = tor_config.templates["pump_unit"]
    assert template.state("decommissioned").final is True
    # Из конечного состояния действия не выполняются.
    entry = svc.send({"type": "action", "user": "egorov", "object": "pump-n3",
                      "action": "decommission"})
    assert entry["result"] == "rejected"


def test_decommission_requires_role(tor_config):
    """Вывод из эксплуатации недоступен роли без прав (узел-процесс не завершён)."""
    from orderproc.loader import build_engine

    engine = build_engine(tor_config)
    svc = ProcessService(engine, MemoryLog())
    svc.send({"type": "start", "user": "morozov", "object": "pump-n3"})
    # ilyin — electrician; в состоянии operating нужны mechanic/inspector.
    entry = svc.send({"type": "action", "user": "ilyin", "object": "pump-n3",
                      "action": "decommission"})
    assert entry["result"] == "rejected"
    assert "роль" in entry["reason"].lower()


# --- Лог JSONL ----------------------------------------------------------------

def test_log_entries_link_commands_and_events(tor_config):
    svc, engine, log = make_service(tor_config)
    svc.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    svc.send({"type": "start", "user": "ilyin", "object": "motor-ed41"})
    svc.send({"type": "start", "user": "morozov", "object": "bearing-pu01"})
    cmd = svc.send({"type": "action", "user": "morozov", "object": "pump-n1",
                    "action": "start_maintenance"})
    events = [e for e in log.entries if e.get("kind") == "event"]
    assert events, "должно быть порождено событие"
    # Каждое событие ссылается на породившую команду по полю cause.
    assert all(e["cause"] == cmd["id"] for e in events)
    # Записи журнала сериализуются в JSON (один объект на строку).
    for entry in log.entries:
        json.dumps(entry, ensure_ascii=False)
