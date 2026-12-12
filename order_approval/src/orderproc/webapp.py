"""Веб-интерфейс для ручной проверки системы.

Поднимает небольшой HTTP-сервер на стандартной библиотеке (http.server) и
отдаёт одностраничный интерфейс, который вызывает тот же сервис
(orderproc.service), что и консольный/GUI-клиенты. Вся бизнес-логика остаётся
в engine/service; веб-слой только показывает состояние и передаёт команды.

Внешние зависимости не требуются: используется только стандартная библиотека.

Запуск:
    python -m orderproc.webapp
    python run_web.py
    python -m orderproc.webapp --host 127.0.0.1 --port 8000

API:
    GET  /              — страница интерфейса;
    GET  /api/state     — снимок конфигурации, процессов и журнала;
    POST /api/command   — выполнить команду (тело — JSON-сообщение);
    POST /api/reset     — сбросить состояние (перечитать конфигурацию).
"""

from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from .audit import MemoryLog
from .loader import Configuration, build_engine, load_configuration
from .service import ProcessService

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config"
WEB_DIR = Path(__file__).resolve().parent / "web"


class WebApp:
    """Состояние веб-сессии: конфигурация, движок, журнал и сервис.

    Доступ к сервису синхронизируется блокировкой: снимок состояния и команда
    не должны выполняться одновременно (сервер многопоточный).
    """

    def __init__(self, config: Configuration) -> None:
        self.config = config
        self.lock = threading.Lock()
        self._build()

    def _build(self) -> None:
        self.engine = build_engine(self.config)
        self.log = MemoryLog()
        self.service = ProcessService(self.engine, self.log)

    def reset(self) -> None:
        """Сбросить состояние: перечитать конфигурацию (как перезапуск)."""
        with self.lock:
            self._build()

    # --- построение снимка ----------------------------------------------------
    def _param_view(self, param, value) -> dict:
        if param.is_composition:
            refs = value if isinstance(value, (list, tuple)) else []
            lo, hi = param.bounds()
            return {
                "id": param.id,
                "title": param.title,
                "type": param.type,
                "is_composition": True,
                "value": list(refs),
                "count": len(refs),
                "min": lo,
                "max": hi,
            }
        return {
            "id": param.id,
            "title": param.title,
            "type": param.type,
            "is_composition": False,
            "value": value,
            "min": param.min,
            "max": param.max,
        }

    def _role_view(self, roles: set, titles: dict) -> dict:
        """Требуемые роли и списки пользователей, которые могут/не могут их.

        Используется и для шага запуска (create_roles), и для действий
        (роли состояния): интерфейс показывает, какая роль нужна и какие ФИО
        ей соответствуют.
        """
        allowed, denied = [], []
        for user in sorted(self.config.users.values(), key=lambda u: u.id):
            view = {
                "id": user.id,
                "name": user.name,
                "roles": sorted(user.roles),
                "has_role": bool(user.roles & roles),
            }
            (allowed if view["has_role"] else denied).append(view)
        return {
            "required_roles": [
                {"id": r, "title": titles.get(r, r)} for r in sorted(roles)
            ],
            "allowed": allowed,
            "denied": denied,
        }

    def _start_view(self, template) -> dict:
        """Кто может запустить процесс над объектом (роли запуска шаблона)."""
        return self._role_view(template.create_roles, self.config.role_titles)

    def _action_view(self, template, action_id: str, state, object_id: str) -> dict:
        """Описание действия с ролями, списком исполнителей и условиями.

        ``allowed`` — пользователи, у которых есть хотя бы одна из ролей
        состояния; ``denied`` — остальные. ``conditions`` — человекочитаемые
        условия переходов (какие условия должны быть выполнены, чтобы пройти),
        ``satisfied`` — выполнено ли действие прямо сейчас.
        """
        roles_view = self._role_view(state.roles, self.config.role_titles)

        # Условия переходов по паре (состояние, действие).
        obj = self.engine.objects.get(object_id)
        ctx = self.engine._context()
        transitions = template.transitions(state.id, action_id)
        conditions = []
        satisfied = False
        for transition in transitions:
            target = template.state(transition.target)
            conditions.append(
                {
                    "target": transition.target,
                    "target_title": target.title if target else transition.target,
                    "description": transition.condition.describe(obj, ctx),
                }
            )
            if obj is not None and transition.condition.eval(obj, ctx):
                satisfied = True

        # Объекты того же класса, для которых условие выполнится: нужно, чтобы
        # подсказка показывала, на каком объекте пройти без отказа.
        suitable: list = []
        if not satisfied and obj is not None:
            suitable = self.engine._suitable_objects(template, action_id, obj, ctx)

        object_class = self.config.registry.get(obj.class_id) if obj is not None else None
        suitable_class = (
            {
                "id": obj.class_id,
                "title": object_class.title if object_class else obj.class_id,
            }
            if obj is not None
            else None
        )

        return {
            "id": action_id,
            "title": template.action_titles.get(action_id, action_id),
            "required_roles": roles_view["required_roles"],
            "allowed": roles_view["allowed"],
            "denied": roles_view["denied"],
            "conditions": conditions,
            "condition_satisfied": satisfied,
            "suitable_objects": suitable,
            "suitable_class": suitable_class,
        }

    def _actions_for(self, instance) -> list[dict]:
        template = self.engine.templates.get(instance.template_class)
        if template is None:
            return []
        state = template.state(instance.state)
        if state is None or state.final:
            return []
        return [
            self._action_view(template, aid, state, instance.object_id)
            for aid in template.actions(instance.state)
        ]

    def _process_view(self, object_id: str) -> dict:
        instance = self.engine.get_instance(object_id)
        template = self.engine.templates.get(instance.template_class)
        state = template.state(instance.state) if template else None
        return {
            "object": object_id,
            "state": instance.state,
            "state_title": state.title if state else instance.state,
            "final": bool(state and state.final),
            "last_action": instance.last_action,
            "process": template.process_id if template else None,
            "state_roles": sorted(state.roles) if state else [],
            "actions": self._actions_for(instance),
        }

    def snapshot(self) -> dict:
        """Полный снимок: пользователи, объекты, процессы, журнал."""
        with self.lock:
            users = []
            for user in self.config.users.values():
                users.append(
                    {
                        "id": user.id,
                        "name": user.name,
                        "roles": sorted(user.roles),
                    }
                )
            users.sort(key=lambda u: u["id"])

            roles = sorted(self.config.role_titles) or sorted(
                {r for u in self.config.users.values() for r in u.roles}
            )

            # Справочник классов предметной области: интерфейс объясняет, что
            # значит «тот же класс» и какие классы вообще есть.
            classes = []
            for object_class in self.config.registry.classes.values():
                template = self.engine.resolve_template(object_class.id)
                count = sum(
                    1 for o in self.config.objects.values()
                    if o.class_id == object_class.id
                )
                classes.append(
                    {
                        "id": object_class.id,
                        "title": object_class.title,
                        "parent": object_class.parent,
                        "has_template": template is not None,
                        "process_title": template.title if template else "",
                        "param_count": len(self.config.registry.params(object_class.id)),
                        "objects": count,
                    }
                )
            classes.sort(key=lambda c: (not c["has_template"], c["id"]))

            objects = []
            for obj in self.config.objects.values():
                object_class = self.config.registry.get(obj.class_id)
                template = self.engine.resolve_template(obj.class_id)
                params = []
                for param in self.config.registry.params(obj.class_id):
                    params.append(self._param_view(param, obj.values.get(param.id)))
                # Кто может запустить процесс над объектом (роли запуска шаблона).
                start_info = self._start_view(template) if template else None
                objects.append(
                    {
                        "id": obj.id,
                        "class_id": obj.class_id,
                        "class_title": object_class.title if object_class else obj.class_id,
                        "has_template": template is not None,
                        "process_title": template.title if template else "",
                        "start_info": start_info,
                        "params": params,
                        "links": {name: list(refs) for name, refs in obj.links.items()},
                    }
                )
            objects.sort(key=lambda o: (o["class_id"], o["id"]))

            processes = {
                oid: self._process_view(oid) for oid in sorted(self.engine.processes)
            }

            return {
                "users": users,
                "roles": roles,
                "role_titles": dict(self.config.role_titles),
                "classes": classes,
                "objects": objects,
                "processes": processes,
                "log": list(self.log.entries),
            }

    def send(self, message: dict) -> dict:
        """Выполнить команду и вернуть записи, созданные этим вызовом."""
        with self.lock:
            self.service.send(message)
            entries = list(self.service.recent)
        return {"entries": entries, "state": self.snapshot()}


# --- HTTP-обработчик ---------------------------------------------------------

class _Handler(BaseHTTPRequestHandler):
    app: WebApp  # проставляется фабрикой
    quiet = False

    # --- утилиты --------------------------------------------------------------
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data: dict, code: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def _read_json(self) -> Optional[dict]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        if not self.quiet:
            super().log_message(fmt, *args)

    # --- маршруты -------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            index = WEB_DIR / "index.html"
            if not index.exists():
                self._send(500, b"index.html not found", "text/plain; charset=utf-8")
                return
            self._send(200, index.read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/state":
            self._send_json(self.app.snapshot())
        else:
            self._send_json({"error": "not found", "path": path}, code=404)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/command":
                message = self._read_json() or {}
                if not isinstance(message, dict):
                    self._send_json({"error": "ожидается JSON-объект"}, code=400)
                    return
                self._send_json(self.app.send(message))
            elif path == "/api/reset":
                self.app.reset()
                self._send_json({"ok": True, "state": self.app.snapshot()})
            else:
                self._send_json({"error": "not found", "path": path}, code=404)
        except json.JSONDecodeError as exc:
            self._send_json({"error": f"Некорректный JSON: {exc}"}, code=400)
        except Exception as exc:  # pragma: no cover - защитная ветка
            self._send_json(
                {"error": f"{type(exc).__name__}: {exc}"}, code=500
            )


def make_server(
    config: Configuration,
    host: str = "127.0.0.1",
    port: int = 8000,
    quiet: bool = False,
) -> ThreadingHTTPServer:
    """Создать HTTP-сервер с привязанным приложением (без запуска)."""
    app = WebApp(config)
    handler = type(
        "BoundHandler",
        (_Handler,),
        {"app": app, "quiet": quiet},
    )
    server = ThreadingHTTPServer((host, port), handler)
    server.webapp = app  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Веб-интерфейс исполнителя процессов")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="каталог конфигурации")
    parser.add_argument("--host", default="127.0.0.1", help="адрес прослушивания")
    parser.add_argument("--port", type=int, default=8000, help="порт")
    args = parser.parse_args(argv)

    config = load_configuration(args.config)
    server = make_server(config, args.host, args.port)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"Веб-интерфейс запущен: {url}")
    print("Остановка — Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
