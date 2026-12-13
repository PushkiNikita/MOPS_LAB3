"""Сценарий завершения процесса агрегата (вывод из эксплуатации).

Прогоняет demo/tor_finish.jsonl и показывает, что процесс агрегата доходит до
конечного состояния «Выведен из эксплуатации», а узлы остаются циклическими.

Использование:
    python run_tor_finish.py [config_tor] [demo/tor_finish.jsonl] [tor_finish_log.jsonl]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from orderproc.audit import MemoryLog
from orderproc.loader import build_engine, load_configuration
from orderproc.service import ProcessService

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    config_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "config_tor"
    commands_file = Path(sys.argv[2]) if len(sys.argv) > 2 else here / "demo" / "tor_finish.jsonl"
    log_file = Path(sys.argv[3]) if len(sys.argv) > 3 else here / "tor_finish_log.jsonl"

    config = load_configuration(config_dir)
    engine = build_engine(config)
    log = MemoryLog()
    service = ProcessService(engine, log)

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    for line in commands_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        entry = service.send(json.loads(line))
        mark = {"accepted": "OK ", "rejected": "ОТКАЗ", "error": "ОШИБКА"}.get(entry["result"], "?")
        before, after = entry.get("state_before"), entry.get("state_after")
        who = entry.get("user") or entry.get("source")
        if entry.get("kind") == "event":
            print(f"[{mark}] event {entry['event']} {entry['source']} -> {entry['object']}  {before} -> {after}")
        else:
            action = entry["command"].get("action", "")
            print(f"[{mark}] {entry['id']} {entry['object']} {action}  {before} -> {after}")
        if after == "decommissioned":
            print("        >>> ПРОЦЕСС ЗАВЕРШЁН (конечное состояние) <<<")

    with open(log_file, "w", encoding="utf-8") as fh:
        for entry in log.entries:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    inst = engine.get_instance("pump-n3")
    print(f"\nИтоговое состояние процесса агрегата pump-n3: {inst.state}")
    print(f"Журнал записан в: {log_file.resolve()}")
