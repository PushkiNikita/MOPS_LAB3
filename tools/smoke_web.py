"""Проверка веб-интерфейса на конфигурации ТОР: поднимает сервер и дёргает API.

Запуск:
    python tools/smoke_web.py
Печатает результат проверок и завершается кодом 1 при ошибке.
"""

from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "order_approval" / "src"))

from orderproc.loader import load_configuration  # noqa: E402
from orderproc.webapp import make_server  # noqa: E402


def get(base: str, path: str) -> dict:
    with urllib.request.urlopen(base + path) as r:
        return json.loads(r.read().decode("utf-8"))


def post(base: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(
        base + path, data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    config = load_configuration(ROOT / "order_approval" / "config_tor")
    server = make_server(config, "127.0.0.1", 0, quiet=True)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    ok = True
    try:
        with urllib.request.urlopen(base + "/") as r:
            html = r.read().decode("utf-8")
        assert "Исполнитель процессов" in html
        print("OK  GET / — страница интерфейса")

        state = get(base, "/api/state")
        assert state["users"] and state["objects"]
        assert state["log"] == []
        print(f"OK  GET /api/state — {len(state['objects'])} объектов, "
              f"{len(state['users'])} пользователей")

        # Запуск агрегата и узлов; плановое ТО без дефектов.
        r = post(base, "/api/command",
                 {"type": "start", "user": "morozov", "object": "pump-n1"})
        assert r["entries"][-1]["result"] == "accepted"
        r = post(base, "/api/command",
                 {"type": "start", "user": "ilyin", "object": "motor-ed41"})
        r = post(base, "/api/command",
                 {"type": "start", "user": "morozov", "object": "bearing-pu01"})
        r = post(base, "/api/command",
                 {"type": "action", "user": "morozov", "object": "pump-n1",
                  "action": "start_maintenance"})
        evs = [e for e in r["entries"] if e["kind"] == "event"]
        assert len(evs) == 2 and all(e["event"] == "maintenance_started" for e in evs)
        print("OK  POST /api/command — событие maintenance_started дошло до узлов")

        post(base, "/api/command",
             {"type": "action", "user": "ilyin", "object": "motor-ed41",
              "action": "bench_test", "meta": {"insulation": 28}})
        post(base, "/api/command",
             {"type": "action", "user": "morozov", "object": "bearing-pu01",
              "action": "bench_test", "meta": {"vibration": 2.3}})
        post(base, "/api/command",
             {"type": "action", "user": "morozov", "object": "pump-n1",
              "action": "sign_work"})
        r = post(base, "/api/command",
                 {"type": "action", "user": "egorov", "object": "pump-n1",
                  "action": "sign_check"})
        assert r["state"]["processes"]["pump-n1"]["state"] == "operating"
        print("OK  POST /api/command — приёмка вернула агрегат в эксплуатацию")

        # Сброс.
        r = post(base, "/api/reset")
        assert r["state"]["processes"] == {} and r["state"]["log"] == []
        print("OK  POST /api/reset — состояние сброшено")
    except AssertionError as exc:
        ok = False
        print(f"FAIL {exc}")
    finally:
        server.shutdown()
        server.server_close()

    print("ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ" if ok else "ЕСТЬ ОШИБКИ")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
