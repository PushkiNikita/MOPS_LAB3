"""orderproc — система описания и исполнения процессов над объектами.

Механизм объектной модели: составность (композиция) объектов.
Паттерны: Type Object, табличный конечный автомат, Interpreter, Strategy,
Command, внедрение зависимости журнала.

Задание 3-1-2 добавляет взаимодействие процессов: именованные связи объектов
(Obj.links), предикаты связанных процессов (ProcessPredicate), события между
процессами (Event, EventQueue, переходы on_event/emit).
"""

from .aggregates import AGGREGATES, Aggregate, make_aggregate, register_aggregate
from .audit import AuditLog, JsonLinesLog, MemoryLog, open_jsonlines_log
from .engine import (
    AmbiguousTransition,
    Change,
    ProcessEngine,
    ProcessInstance,
    Rejected,
    User,
)
from .events import Event, EventQueue
from .expressions import (
    And,
    Always,
    ClassPredicate,
    Context,
    Expression,
    Not,
    Or,
    ParamPredicate,
    ProcessPredicate,
    build_predicate,
    compile_condition,
)
from .loader import (
    Configuration,
    ConfigurationError,
    build_engine,
    build_strict_composition,
    load_configuration,
    load_objects,
    load_classes,
    load_template,
    load_users,
)
from .model import ClassRegistry, Obj, ObjectClass, Param
from .service import Action, Command, ProcessService, Start, make_command
from .statemachine import State, StateMachine, Transition
from .webapp import WebApp, make_server

__all__ = [
    "AGGREGATES",
    "Aggregate",
    "make_aggregate",
    "register_aggregate",
    "AuditLog",
    "JsonLinesLog",
    "MemoryLog",
    "open_jsonlines_log",
    "AmbiguousTransition",
    "Change",
    "ProcessEngine",
    "ProcessInstance",
    "Rejected",
    "User",
    "Event",
    "EventQueue",
    "And",
    "Always",
    "ClassPredicate",
    "Context",
    "Expression",
    "Not",
    "Or",
    "ParamPredicate",
    "ProcessPredicate",
    "build_predicate",
    "compile_condition",
    "Configuration",
    "ConfigurationError",
    "build_engine",
    "build_strict_composition",
    "load_configuration",
    "load_objects",
    "load_classes",
    "load_template",
    "load_users",
    "ClassRegistry",
    "Obj",
    "ObjectClass",
    "Param",
    "Action",
    "Command",
    "ProcessService",
    "Start",
    "make_command",
    "State",
    "StateMachine",
    "Transition",
    "WebApp",
    "make_server",
]
