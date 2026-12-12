"""Загрузка конфигурации и сборка исполняемой модели.

Читает YAML-файлы, строит реестр классов (Type Object), готовые объекты
(с подстановкой default), их именованные связи, пользователей и шаблоны
процессов (с компиляцией условий в дерево Expression).

Задание 3-1-2 добавило:
  * разбор блока ``links`` у объектов (именованные связи);
  * разбор переходов по событию (``on_event``, ``source``) в отдельную таблицу;
  * разбор блока ``emit`` у переходов (порождение событий).

Лабораторная 3-2 добавляет:
  * наследование классов (``parent``): параметры подкласса дополняют и
    переопределяют унаследованные;
  * строгую композицию узлов (``strict``/``inverse`` у параметра-состава):
    проверка единственного владельца, отсутствие циклов и построение обратной
    связи «узел → владелец»;
  * разбор блока ``set`` у переходов (обновление технических замеров).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml

from .engine import ProcessEngine, User
from .expressions import ParamPredicate, build_predicate, compile_condition
from .model import (
    DEFAULT_INVERSE_LINK,
    SCALAR_TYPES,
    ClassRegistry,
    Obj,
    ObjectClass,
    Param,
)
from .statemachine import State, StateMachine, Transition


class ConfigurationError(Exception):
    """Некорректная конфигурация (например, нарушена строгая композиция)."""


def _load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _parse_param(raw: dict) -> Param:
    ptype = raw.get("type", "string")
    is_composition = ptype not in SCALAR_TYPES
    kw = dict(
        id=raw["id"],
        title=raw.get("title", ""),
        type=ptype,
        min=raw.get("min"),
        max=raw.get("max"),
        quantity_min=raw.get("quantity_min"),
        quantity_max=raw.get("quantity_max"),
        is_composition=is_composition,
        strict=bool(raw.get("strict", False)),
        inverse=raw.get("inverse", DEFAULT_INVERSE_LINK),
    )
    if "default" in raw:
        kw["default"] = raw["default"]
    return Param(**kw)


def load_classes(path: Path) -> ClassRegistry:
    data = _load_yaml(path)
    registry = ClassRegistry()
    for raw in data.get("classes", []):
        params = [_parse_param(p) for p in raw.get("parameters", [])]
        registry.add(
            ObjectClass(
                id=raw["id"],
                title=raw.get("title", ""),
                params=params,
                parent=raw.get("parent"),
            )
        )
    return registry


def _normalize_value(param: Param, given: dict, registry: ClassRegistry, class_id: str):
    """Значение параметра с подстановкой default и нормализацией состава."""
    if param.id in given:
        value = given[param.id]
        if value is None and param.is_composition:
            return []
        return value
    if param.is_composition:
        return []
    if param.has_default():
        return param.default
    return None


def load_objects(path: Path, registry: ClassRegistry) -> dict[str, Obj]:
    """Загрузить объекты, применив default/наследование, составы и связи.

    Пропущенное скалярное поле получает default; явный null остаётся
    незаданным. Незаданный состав -> пустой список. Блок ``links`` читается
    как есть (имя связи -> список id объектов).
    """
    data = _load_yaml(path)
    objects: dict[str, Obj] = {}
    for raw in data.get("objects", []):
        class_id = raw["class"]
        given = dict(raw.get("values") or {})
        # Параметры с учётом наследования: у подкласса видны параметры родителя.
        params = registry.params(class_id)
        values: dict = {}
        for param in params:
            values[param.id] = _normalize_value(param, given, registry, class_id)
        # Сохраняем также параметры, которых нет в описании (на случай расширений).
        for key, value in given.items():
            values.setdefault(key, value)
        links: dict = {}
        for name, refs in (raw.get("links") or {}).items():
            links[name] = list(refs) if isinstance(refs, (list, tuple)) else []
        objects[raw["id"]] = Obj(
            id=raw["id"], class_id=class_id, values=values, links=links
        )
    return objects


def build_strict_composition(
    registry: ClassRegistry, objects: dict[str, Obj]
) -> None:
    """Проверить и оформить строгую композицию узлов (3-2).

    Для каждого параметра-состава со ``strict: true``:
      * узел не может входить сразу в два агрегата (единственный владелец);
      * запрещены циклы (узел не может (косвенно) владеть сам собой);
      * у каждого узла появляется обратная связь на владельца
        (``Param.inverse``, по умолчанию ``owner``), если она ещё не задана.

    Так физический узел связан с владельцем, а доступ к процессу узла из
    процесса агрегата не требует дублирования связей в конфигурации.
    """
    owners: dict[str, str] = {}  # child_id -> owner_id (единственный владелец)

    for obj in objects.values():
        for param in registry.params(obj.class_id):
            if not (param.is_composition and param.strict):
                continue
            refs = obj.values.get(param.id)
            if not isinstance(refs, (list, tuple)):
                continue
            for child_id in refs:
                child = objects.get(child_id)
                if child is None:
                    raise ConfigurationError(
                        f"Строгая композиция: узел '{child_id}' из '{obj.id}'."
                        f"{param.id} не найден среди объектов"
                    )
                previous = owners.get(child_id)
                if previous is not None and previous != obj.id:
                    raise ConfigurationError(
                        f"Строгая композиция: узел '{child_id}' принадлежит "
                        f"сразу двум владельцам: '{previous}' и '{obj.id}'"
                    )
                owners[child_id] = obj.id

    # Запрет циклов: поднимаемся по обратной связи (owner) и ищем повтор.
    for child_id, owner_id in owners.items():
        seen = {child_id}
        current = owner_id
        while current is not None:
            if current in seen:
                raise ConfigurationError(
                    f"Строгая композиция: обнаружен цикл владения через '{child_id}'"
                )
            seen.add(current)
            current = owners.get(current)

    # Обратная связь «узел → владелец».
    for child_id, owner_id in owners.items():
        child = objects[child_id]
        link_name = _inverse_name(registry, objects[owner_id], child_id)
        if not child.link(link_name):
            child.links[link_name] = [owner_id]


def _inverse_name(registry: ClassRegistry, owner: Obj, child_id: str) -> str:
    """Имя обратной связи для узла по строгому параметру владельца."""
    for param in registry.params(owner.class_id):
        if not (param.is_composition and param.strict):
            continue
        refs = owner.values.get(param.id)
        if isinstance(refs, (list, tuple)) and child_id in refs:
            return param.inverse
    return DEFAULT_INVERSE_LINK


def load_users(
    path: Path,
) -> tuple[dict[str, User], dict[str, str]]:
    """Загрузить пользователей и справочник «роль → название».

    Возвращает пару (пользователи, названия ролей). Названия ролей нужны
    интерфейсу, чтобы показывать, кто может выполнить шаг.
    """
    data = _load_yaml(path)
    users: dict[str, User] = {}
    for raw in data.get("users", []):
        users[raw["id"]] = User(
            id=raw["id"], name=raw.get("name", ""), roles=set(raw.get("roles", []))
        )
    role_titles = {
        raw["id"]: raw.get("title", raw["id"]) for raw in data.get("roles", [])
    }
    return users, role_titles


def load_template(path: Path, registry: ClassRegistry) -> StateMachine:
    data = _load_yaml(path)

    # Предикаты как дерево-лист.
    predicates = {
        p["id"]: build_predicate(p) for p in data.get("predicates", [])
    }

    states: dict[str, State] = {}
    for raw in data.get("states", []):
        states[raw["id"]] = State(
            id=raw["id"],
            title=raw.get("title", ""),
            initial=bool(raw.get("initial", False)),
            final=bool(raw.get("final", False)),
            roles=set(raw.get("roles", [])),
        )

    table: dict[tuple, list[Transition]] = {}
    event_table: dict[tuple, list[Transition]] = {}
    for raw in data.get("transitions", []):
        condition = compile_condition(raw.get("condition"), predicates)
        emit = [
            {"event": item.get("event"), "to": item.get("to")}
            for item in (raw.get("emit") or [])
        ]
        sets = []
        for item in (raw.get("set") or []):
            record = {"param": item.get("param")}
            if "meta" in item:
                record["meta"] = item["meta"]
            else:
                record["value"] = item.get("value")
            sets.append(record)
        on_event = raw.get("on_event")
        transition = Transition(
            source=raw["from"],
            action=raw.get("action"),
            target=raw["to"],
            condition=condition,
            on_event=on_event,
            source_link=raw.get("source") if on_event else None,
            emit=emit,
            sets=sets,
        )
        if on_event:
            event_table.setdefault((raw["from"], on_event), []).append(transition)
        else:
            table.setdefault((raw["from"], raw["action"]), []).append(transition)

    return StateMachine(
        process_id=data["process"],
        title=data.get("title", ""),
        class_id=data["class"],
        create_roles=set(data.get("create_roles", [])),
        states=states,
        table=table,
        action_titles={a["id"]: a.get("title", "") for a in data.get("actions", [])},
        event_table=event_table,
    )


class Configuration:
    """Собранная конфигурация: реестр, объекты, пользователи, шаблоны."""

    def __init__(self, registry, objects, users, templates, role_titles=None):
        self.registry = registry
        self.objects = objects
        self.users = users
        self.templates = templates  # class_id -> StateMachine
        self.role_titles = role_titles or {}  # role_id -> человекочитаемое название


def load_configuration(config_dir: str | Path) -> Configuration:
    config_dir = Path(config_dir)
    registry = load_classes(config_dir / "classes.yaml")
    objects = load_objects(config_dir / "objects.yaml", registry)
    build_strict_composition(registry, objects)
    users, role_titles = load_users(config_dir / "users.yaml")

    templates: dict[str, StateMachine] = {}
    # Каждый *.yaml кроме служебных с process: считается шаблоном процесса.
    reserved = {"classes.yaml", "objects.yaml", "users.yaml"}
    for yaml_path in sorted(config_dir.glob("*.yaml")):
        if yaml_path.name in reserved:
            continue
        data = _load_yaml(yaml_path)
        if "process" in data:
            template = load_template(yaml_path, registry)
            templates[template.class_id] = template
    return Configuration(registry, objects, users, templates, role_titles)


def build_engine(config: Configuration) -> ProcessEngine:
    return ProcessEngine(config.registry, config.objects, config.templates, config.users)
