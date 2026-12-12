"""Тесты добавленных механизмов ядра (задание 3-2).

Проверяются именно доработки поверх 3-1-2 — общие механизмы, не привязанные к
предметной области ТОР:

  1. Наследование параметров классов (parent): унаследованные параметры,
     переопределение допуска у подкласса, принадлежность подклассу.
  2. Общий шаблон процесса для подвидов: шаблон базового класса применяется к
     объекту подкласса; у подкласса может быть свой шаблон.
  3. Строгая композиция узлов: обратная связь «узел → владелец», запрет двух
     владельцев, запрет циклов (негативные случаи).
  4. Обновление технических замеров по ходу процесса (блок set, в т. ч. из
     метаданных команды) и запись изменений «было → стало» в журнал.
  5. Журнальные метаданные команды (meta) в записи журнала.
  6. Разрешение ссылок по составу (Context.refs): предикаты и emit по
     параметру-составу без дублирования связей.
"""

from pathlib import Path

import pytest

from orderproc.audit import MemoryLog
from orderproc.engine import ProcessEngine, Rejected
from orderproc.expressions import Context, build_predicate
from orderproc.loader import (
    ConfigurationError,
    build_engine,
    build_strict_composition,
    load_classes,
    load_configuration,
    load_objects,
)
from orderproc.model import ClassRegistry, Obj, ObjectClass, Param
from orderproc.service import ProcessService


# --- 1. Наследование параметров ---------------------------------------------

def test_inherited_params_and_override(tor_config):
    """Подкласс видит унаследованный параметр и переопределяет его допуск."""
    reg = tor_config.registry
    # serial_no унаследован от pump_unit.
    assert reg.param("liquid_pump", "serial_no") is not None
    # casing_temp переопределён: у насоса <= 60, у компрессора <= 80.
    assert reg.param("liquid_pump", "casing_temp").bounds() == (0, 60)
    assert reg.param("gas_compressor", "casing_temp").bounds() == (0, 80)
    # Порядок параметров: унаследованные идут первыми.
    ids = [p.id for p in reg.params("liquid_pump")]
    assert ids[:5] == ["brand", "serial_no", "position", "year", "casing_temp"]


def test_is_subclass():
    """Принадлежность подклассу с учётом цепочки родителей."""
    reg = ClassRegistry()
    reg.add(ObjectClass("base", params=[]))
    reg.add(ObjectClass("mid", parent="base"))
    reg.add(ObjectClass("leaf", parent="mid"))
    assert reg.is_subclass("leaf", "base") is True
    assert reg.is_subclass("leaf", "leaf") is True
    assert reg.is_subclass("base", "leaf") is False
    assert reg.ancestors("leaf") == ["mid", "base"]


def test_in_range_uses_subclass_bounds(tor_config):
    """in_range берёт диапазон подкласса: 64 °C в норме насоса и вне нормы."""
    ctx = Context(tor_config.registry, tor_config.objects)
    pred = build_predicate({"parameter": "casing_temp", "operator": "in_range"})
    # pump-n1 (насос, <= 60): 64 — вне допуска; сделаем временно 64.
    obj = tor_config.objects["pump-n1"]
    obj.values["casing_temp"] = 64
    assert pred.eval(obj, ctx) is False
    # comp-k2 (компрессор, <= 80): 64 — в допуске.
    assert pred.eval(tor_config.objects["comp-k2"], ctx) is True


# --- 2. Общий шаблон процесса для подвидов ----------------------------------

def test_base_template_applies_to_subtypes(tor_engine):
    """Шаблон базового класса применяется к объектам подвидов."""
    assert tor_engine.resolve_template("liquid_pump").process_id == "equipment_operation"
    assert tor_engine.resolve_template("gas_compressor").process_id == "equipment_operation"
    # У узлов — собственные шаблоны.
    assert tor_engine.resolve_template("electric_motor").process_id == "motor_operation"
    assert tor_engine.resolve_template("bearing_unit").process_id == "bearing_operation"


def test_start_subtype_uses_base_template(tor_service, tor_engine):
    """Процесс над объектом подвида запускается по общему шаблону."""
    entry = tor_service.send({"type": "start", "user": "morozov", "object": "pump-n3"})
    assert entry["result"] == "accepted"
    inst = tor_engine.get_instance("pump-n3")
    assert inst.template_class == "pump_unit"   # сохранён базовый класс шаблона
    assert inst.state == "operating"


# --- 3. Строгая композиция узлов --------------------------------------------

def test_strict_composition_creates_inverse_link(tor_config):
    """У узла появляется обратная связь owner → владелец."""
    assert tor_config.objects["motor-ed41"].links["owner"] == ["pump-n1"]
    assert tor_config.objects["bearing-pu01"].links["owner"] == ["pump-n1"]
    assert tor_config.objects["motor-ed55"].links["owner"] == ["comp-k2"]


def test_strict_composition_rejects_two_owners(tmp_path):
    """Узел не может принадлежать двум агрегатам (единственный владелец)."""
    classes = tmp_path / "classes.yaml"
    classes.write_text(
        "classes:\n"
        "  - id: unit\n"
        "    parameters:\n"
        "      - { id: nodes, type: node, strict: true, inverse: owner }\n"
        "  - id: node\n"
        "    parameters:\n"
        "      - { id: name, type: string }\n",
        encoding="utf-8",
    )
    objects = tmp_path / "objects.yaml"
    objects.write_text(
        "objects:\n"
        "  - { id: a, class: unit, values: { nodes: [n1] } }\n"
        "  - { id: b, class: unit, values: { nodes: [n1] } }\n"
        "  - { id: n1, class: node, values: { name: N } }\n",
        encoding="utf-8",
    )
    reg = load_classes(classes)
    objs = load_objects(objects, reg)
    with pytest.raises(ConfigurationError):
        build_strict_composition(reg, objs)


def test_strict_composition_rejects_cycles(tmp_path):
    """Цикл владения (узел владеет сам собой) запрещён."""
    classes = tmp_path / "classes.yaml"
    classes.write_text(
        "classes:\n"
        "  - id: unit\n"
        "    parameters:\n"
        "      - { id: nodes, type: unit, strict: true, inverse: owner }\n",
        encoding="utf-8",
    )
    objects = tmp_path / "objects.yaml"
    objects.write_text(
        "objects:\n"
        "  - { id: a, class: unit, values: { nodes: [b] } }\n"
        "  - { id: b, class: unit, values: { nodes: [a] } }\n",
        encoding="utf-8",
    )
    reg = load_classes(classes)
    objs = load_objects(objects, reg)
    with pytest.raises(ConfigurationError):
        build_strict_composition(reg, objs)


# --- 4. Обновление технических замеров --------------------------------------

def test_transition_updates_measurement_and_logs_change(tor_service, tor_engine):
    """Переход фиксирует замер из метаданных и пишет «было → стало» в журнал."""
    tor_service.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    # Начинаем ТОиР, затем фиксируем дефект перегрева 64 °C.
    tor_service.send({"type": "action", "user": "morozov", "object": "pump-n1",
                      "action": "start_maintenance"})
    entry = tor_service.send({
        "type": "action", "user": "morozov", "object": "pump-n1",
        "action": "record_defect", "meta": {"casing_temp": 64},
    })
    assert entry["result"] == "accepted"
    assert entry["changes"] == [
        {"object": "pump-n1", "param": "casing_temp", "before": 42, "after": 64}
    ]
    assert tor_engine.objects["pump-n1"].values["casing_temp"] == 64


def test_measurement_update_without_meta_skipped(tor_service, tor_engine):
    """Без ключа метаданных замер не меняется и изменение не пишется."""
    tor_service.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    tor_service.send({"type": "action", "user": "morozov", "object": "pump-n1",
                      "action": "start_maintenance"})
    before = tor_engine.objects["pump-n1"].values["casing_temp"]
    entry = tor_service.send({
        "type": "action", "user": "morozov", "object": "pump-n1",
        "action": "record_defect",  # meta отсутствует
    })
    assert entry["result"] == "accepted"
    assert "changes" not in entry
    assert tor_engine.objects["pump-n1"].values["casing_temp"] == before


# --- 5. Журнальные метаданные ------------------------------------------------

def test_command_metadata_recorded_in_log(tor_service):
    """Метаданные команды попадают в запись журнала."""
    entry = tor_service.send({
        "type": "start", "user": "morozov", "object": "pump-n1",
        "meta": {"plan_date": "2026-02-12", "work": "ТО-1"},
    })
    assert entry["meta"] == {"plan_date": "2026-02-12", "work": "ТО-1"}


# --- 6. Разрешение ссылок по составу -----------------------------------------

def test_refs_resolves_composition(tor_config, tor_engine):
    """Context.refs находит адресатов и по связи, и по параметру-составу."""
    ctx = Context(tor_config.registry, tor_config.objects, tor_engine.get_instance)
    pump = tor_config.objects["pump-n1"]
    # motors/bearings — строгая композиция (параметры-составы).
    assert ctx.refs(pump, "motors") == ["motor-ed41"]
    assert ctx.refs(pump, "bearings") == ["bearing-pu01"]
    # У узла — обратная связь owner.
    assert ctx.refs(tor_config.objects["motor-ed41"], "owner") == ["pump-n1"]


def test_process_predicate_over_composition(tor_config, tor_engine):
    """Предикат связанного процесса работает по составным узлам."""
    reg = tor_config.registry
    ctx = Context(reg, tor_config.objects, tor_engine.get_instance)
    pred = build_predicate({
        "process": "motors", "field": "state", "operator": "=",
        "value": "serviceable", "aggregate": "all",
    })
    pump = tor_config.objects["pump-n1"]
    # Процесс узла не запущен -> предикат ложен.
    assert pred.eval(pump, ctx) is False
    tor_engine.start("ilyin", "motor-ed41")
    assert pred.eval(pump, ctx) is True


def test_emit_over_composition_sends_event(tor_service, tor_engine):
    """Событие по параметру-составу доставляется узлам агрегата."""
    tor_service.send({"type": "start", "user": "morozov", "object": "pump-n1"})
    tor_service.send({"type": "start", "user": "ilyin", "object": "motor-ed41"})
    tor_service.send({"type": "start", "user": "morozov", "object": "bearing-pu01"})
    entry = tor_service.send({
        "type": "action", "user": "morozov", "object": "pump-n1",
        "action": "start_maintenance",
    })
    assert entry["result"] == "accepted"
    # Узлы получили событие maintenance_started и ушли в ревизию.
    assert tor_engine.get_instance("motor-ed41").state == "maintenance"
    assert tor_engine.get_instance("bearing-pu01").state == "maintenance"


def test_unknown_aggregate_still_errors(config):
    """Заменяемая стратегия агрегатора сохранена: неверное имя — ошибка."""
    from orderproc.aggregates import make_aggregate

    with pytest.raises(ValueError):
        make_aggregate("nope")
