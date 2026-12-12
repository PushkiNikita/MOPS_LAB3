"""Графический интерфейс (Tkinter) для ручной проверки системы.

Позволяет выбрать пользователя и объект, запустить процесс, выполнять
доступные в текущем состоянии действия и наблюдать состояние, причину отказа
и журнал записей. Графический интерфейс не требуется заданием, но удобен для
демонстрации; вся бизнес-логика остаётся в orderproc.service / engine.

Запуск:
    python -m orderproc.gui
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from .audit import MemoryLog
from .loader import Configuration, build_engine, load_configuration
from .service import ProcessService

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config"

RESULT_LABEL = {
    "accepted": "выполнено",
    "rejected": "отказ",
    "error": "ошибка",
}


class ProcessApp:
    def __init__(self, root: tk.Tk, config: Configuration) -> None:
        self.root = root
        self.config = config
        self.engine = build_engine(config)
        self.log = MemoryLog()
        self.service = ProcessService(self.engine, self.log)

        self.root.title("Согласование заказа клиента — исполнитель процессов")
        self.root.geometry("1100x720")

        self.user_ids = sorted(config.users)
        self.object_ids = sorted(config.objects)
        # По умолчанию — первый объект класса с шаблоном процесса.
        template_classes = set(config.templates)
        self._default_object = next(
            (o for o in self.object_ids if config.objects[o].class_id in template_classes),
            self.object_ids[0],
        )

        self._build_top()
        self._build_center()
        self._build_log()
        self._build_status()

        self.refresh()

    # --- построение интерфейса ------------------------------------------------
    def _build_top(self) -> None:
        frame = ttk.LabelFrame(self.root, text="Запуск процесса")
        frame.pack(fill="x", padx=8, pady=6)

        ttk.Label(frame, text="Пользователь:").grid(row=0, column=0, padx=6, pady=6, sticky="w")
        self.user_var = tk.StringVar()
        self.user_combo = ttk.Combobox(
            frame, textvariable=self.user_var, values=self.user_ids, state="readonly", width=22
        )
        self.user_combo.grid(row=0, column=1, padx=6, pady=6, sticky="w")
        self.user_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Label(frame, text="Объект:").grid(row=0, column=2, padx=6, pady=6, sticky="w")
        self.object_var = tk.StringVar()
        self.object_combo = ttk.Combobox(
            frame, textvariable=self.object_var, values=self.object_ids, state="readonly", width=26
        )
        self.object_combo.grid(row=0, column=3, padx=6, pady=6, sticky="w")
        self.object_combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        self.start_button = ttk.Button(frame, text="Запустить процесс", command=self.on_start)
        self.start_button.grid(row=0, column=4, padx=10, pady=6)

        self.state_label = ttk.Label(frame, text="", font=("Segoe UI", 10, "bold"))
        self.state_label.grid(row=1, column=0, columnspan=5, padx=6, pady=(0, 6), sticky="w")

        self.user_var.set(self.user_ids[0] if self.user_ids else "")
        self.object_var.set(self._default_object)

    def _build_center(self) -> None:
        center = ttk.Frame(self.root)
        center.pack(fill="both", expand=False, padx=8, pady=4)

        actions_frame = ttk.LabelFrame(center, text="Действия в текущем состоянии")
        actions_frame.pack(side="left", fill="both", expand=True)
        self.actions_container = ttk.Frame(actions_frame)
        self.actions_container.pack(fill="both", expand=True, padx=6, pady=6)

        info_frame = ttk.LabelFrame(center, text="Объект")
        info_frame.pack(side="right", fill="both", expand=True)
        self.info_text = tk.Text(info_frame, width=46, height=10, wrap="word", state="disabled")
        self.info_text.pack(fill="both", expand=True, padx=6, pady=6)

    def _build_log(self) -> None:
        log_frame = ttk.LabelFrame(self.root, text="Журнал (JSONL)")
        log_frame.pack(fill="both", expand=True, padx=8, pady=6)

        toolbar = ttk.Frame(log_frame)
        toolbar.pack(fill="x", padx=6, pady=(6, 0))
        ttk.Button(toolbar, text="Сохранить журнал в файл…", command=self.on_save_log).pack(
            side="left"
        )
        ttk.Button(
            toolbar, text="Сбросить процессы", command=self.on_reset
        ).pack(side="left", padx=6)

        columns = ("n", "command", "user", "object", "before", "after", "result", "reason")
        headings = {
            "n": "№",
            "command": "Команда / событие",
            "user": "Пользователь",
            "object": "Объект",
            "before": "До",
            "after": "После",
            "result": "Результат",
            "reason": "Причина",
        }
        widths = {
            "n": 40,
            "command": 150,
            "user": 110,
            "object": 130,
            "before": 110,
            "after": 110,
            "result": 90,
            "reason": 300,
        }
        body = ttk.Frame(log_frame)
        body.pack(fill="both", expand=True, padx=6, pady=6)
        self.tree = ttk.Treeview(body, columns=columns, show="headings", height=11)
        for col in columns:
            self.tree.heading(col, text=headings[col])
            self.tree.column(col, width=widths[col], anchor="w")
        self.tree.tag_configure("accepted", foreground="#0a6b0a")
        self.tree.tag_configure("rejected", foreground="#a15c00")
        self.tree.tag_configure("error", foreground="#b00020")

        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _build_status(self) -> None:
        self.status_var = tk.StringVar(value="Готово")
        status = ttk.Label(self.root, textvariable=self.status_var, anchor="w", relief="sunken")
        status.pack(fill="x", side="bottom")

    # --- обработчики ----------------------------------------------------------
    def on_start(self) -> None:
        message = {
            "type": "start",
            "user": self.user_var.get(),
            "object": self.object_var.get(),
        }
        self.service.send(message)
        self.refresh()

    def on_action(self, action_id: str) -> None:
        message = {
            "type": "action",
            "user": self.user_var.get(),
            "object": self.object_var.get(),
            "action": action_id,
        }
        self.service.send(message)
        self.refresh()

    def on_save_log(self) -> None:
        from tkinter import filedialog

        path = filedialog.asksaveasfilename(
            title="Сохранить журнал",
            defaultextension=".jsonl",
            initialfile="log_gui.jsonl",
            filetypes=[("JSON Lines", "*.jsonl"), ("Все файлы", "*.*")],
        )
        if not path:
            return
        import json

        with open(path, "w", encoding="utf-8") as fh:
            for entry in self.log.entries:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self.status_var.set(f"Журнал сохранён: {path}")

    def on_reset(self) -> None:
        """Сбросить состояние: перечитать конфигурацию (как перезапуск программы)."""
        self.engine = build_engine(self.config)
        self.log.clear()
        self.service = ProcessService(self.engine, self.log)
        self.refresh()

    # --- обновление представления --------------------------------------------
    def refresh(self) -> None:
        object_id = self.object_var.get()
        instance = self.engine.get_instance(object_id) if object_id else None

        # Состояние процесса.
        if instance is None:
            self.state_label.configure(text=f"Процесс над «{object_id}» не запущен")
        else:
            template = self.engine.template_for(object_id)
            state = template.state(instance.state) if template else None
            title = state.title if state else instance.state
            final = " — конечное" if state and state.final else ""
            last = instance.last_action or "—"
            self.state_label.configure(
                text=(
                    f"Текущее состояние: {title} ({instance.state}){final}"
                    f"   |   последнее действие: {last}"
                )
            )

        # Доступные действия.
        for widget in self.actions_container.winfo_children():
            widget.destroy()
        if instance is None:
            template = self.engine.resolve_template(self.config.objects[object_id].class_id) \
                if object_id else None
            if template is not None:
                ttk.Label(
                    self.actions_container,
                    text="Процесс не запущен. Нажмите «Запустить процесс».",
                ).pack(anchor="w")
            else:
                ttk.Label(
                    self.actions_container,
                    text="Для класса объекта нет шаблона процесса.",
                ).pack(anchor="w")
        else:
            template = self.engine.template_for(object_id)
            state = template.state(instance.state)
            if state and state.final:
                ttk.Label(
                    self.actions_container,
                    text="Процесс завершён; действия не выполняются.",
                ).pack(anchor="w")
            else:
                actions = template.actions(instance.state)
                for action_id in actions:
                    definition = template.action_titles.get(action_id, "")
                    text = f"{definition} ({action_id})" if definition else action_id
                    ttk.Button(
                        self.actions_container,
                        text=text,
                        width=30,
                        command=lambda a=action_id: self.on_action(a),
                    ).pack(anchor="w", pady=2)

        self._update_object_info(object_id)
        self._update_log()
        self._update_status()

    def _update_object_info(self, object_id: str) -> None:
        self.info_text.configure(state="normal")
        self.info_text.delete("1.0", "end")
        if not object_id:
            self.info_text.configure(state="disabled")
            return
        obj = self.config.objects[object_id]
        object_class = self.config.registry.get(obj.class_id)
        lines = [
            f"id: {obj.id}",
            f"класс: {object_class.title if object_class else obj.class_id} ({obj.class_id})",
            "",
        ]
        for param in self.config.registry.params(obj.class_id):
            value = obj.values.get(param.id)
            if param.is_composition:
                refs = value if isinstance(value, (list, tuple)) else []
                lo, hi = param.bounds()
                rng = f"{lo}..{hi}" if lo is not None or hi is not None else "—"
                rendered = f"[{', '.join(refs)}] ({len(refs)} шт., норма {rng})"
            elif value is None:
                rendered = "null"
            else:
                rendered = str(value)
            lines.append(f"{param.id} ({param.type}): {rendered}")
        if obj.links:
            lines.append("")
            lines.append("Связи:")
            for name, refs in obj.links.items():
                rendered = f"[{', '.join(refs)}]" if refs else "[] (пусто)"
                lines.append(f"  {name}: {rendered}")
        self.info_text.insert("1.0", "\n".join(lines))
        self.info_text.configure(state="disabled")

    def _update_log(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, entry in enumerate(self.log.entries, 1):
            if entry.get("kind") == "event":
                command_text = f"event {entry.get('event')}"
                user_text = f"{entry.get('source')} →"
                object_text = entry.get("object")
            else:
                command = entry.get("command", {})
                command_text = command.get("type", "")
                if command.get("action"):
                    command_text += f" {command['action']}"
                user_text = entry.get("user")
                object_text = entry.get("object")
            self.tree.insert(
                "",
                "end",
                values=(
                    index,
                    command_text,
                    user_text,
                    object_text,
                    entry.get("state_before"),
                    entry.get("state_after"),
                    RESULT_LABEL.get(entry.get("result"), entry.get("result")),
                    entry.get("reason") or "",
                ),
                tags=(entry.get("result", ""),),
            )
        if self.tree.get_children():
            self.tree.yview_moveto(1.0)

    def _update_status(self) -> None:
        if self.log.entries:
            last = self.log.entries[-1]
            label = RESULT_LABEL.get(last.get("result"), last.get("result"))
            reason = last.get("reason") or "команда выполнена"
            self.status_var.set(f"Последняя команда: {label}. {reason}")
        else:
            self.status_var.set("Готово. Выберите пользователя и объект.")


def main() -> None:
    config = load_configuration(DEFAULT_CONFIG)
    root = tk.Tk()
    # Небольшое масштабирование на экранах с высоким DPI.
    try:
        root.tk.call("tk", "scaling", 1.3)
    except Exception:
        pass
    ProcessApp(root, config)
    root.mainloop()


if __name__ == "__main__":
    main()
