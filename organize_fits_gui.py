#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from organize_fits_by_target import organize


class FitsOrganizerApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("FITS Header 归档工具")
        self.geometry("980x680")
        self.minsize(820, 560)

        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: threading.Thread | None = None
        self.cancel_event = threading.Event()

        self.src_var = tk.StringVar()
        self.dst_var = tk.StringVar()
        self.keyword_var = tk.StringVar(value="OBJECT")
        self.mode_var = tk.StringVar(value="move")
        self.conflict_var = tk.StringVar(value="subdir")
        self.recursive_var = tk.BooleanVar(value=True)
        self.dry_run_var = tk.BooleanVar(value=True)
        self.keep_structure_var = tk.BooleanVar(value=False)
        self.debug_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="请选择 FITS 源目录")

        self._build_ui()
        self.after(100, self._drain_events)

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=14)
        root.pack(fill=tk.BOTH, expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)

        paths = ttk.LabelFrame(root, text="路径", padding=10)
        paths.grid(row=0, column=0, sticky="ew")
        paths.columnconfigure(1, weight=1)

        ttk.Label(paths, text="源目录").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(paths, textvariable=self.src_var).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Button(paths, text="选择", command=self._choose_src).grid(row=0, column=2, padx=(8, 0), pady=4)

        ttk.Label(paths, text="输出目录").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(paths, textvariable=self.dst_var).grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Button(paths, text="选择", command=self._choose_dst).grid(row=1, column=2, padx=(8, 0), pady=4)
        ttk.Label(paths, text="留空时使用：源目录/organized").grid(row=2, column=1, sticky="w", pady=(0, 2))

        options = ttk.LabelFrame(root, text="归档选项", padding=10)
        options.grid(row=1, column=0, sticky="ew", pady=(12, 12))
        for col in range(6):
            options.columnconfigure(col, weight=1)

        ttk.Label(options, text="Header 关键字").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        keyword = ttk.Combobox(
            options,
            textvariable=self.keyword_var,
            values=("OBJECT", "AUTO", "OBJNAME", "TARGNAME", "TARGET", "FIELD", "NAME"),
            width=14,
        )
        keyword.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=4)

        ttk.Label(options, text="模式").grid(row=0, column=2, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(
            options,
            textvariable=self.mode_var,
            values=("move", "copy"),
            state="readonly",
            width=10,
        ).grid(row=0, column=3, sticky="ew", padx=(0, 12), pady=4)

        ttk.Label(options, text="同名处理").grid(row=0, column=4, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(
            options,
            textvariable=self.conflict_var,
            values=("subdir", "skip", "overwrite", "error"),
            state="readonly",
            width=12,
        ).grid(row=0, column=5, sticky="ew", pady=4)

        ttk.Checkbutton(options, text="递归扫描", variable=self.recursive_var).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Checkbutton(options, text="预演 dry-run", variable=self.dry_run_var).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Checkbutton(options, text="保留原子目录", variable=self.keep_structure_var).grid(row=1, column=2, sticky="w", pady=4)
        ttk.Checkbutton(options, text="输出调试信息", variable=self.debug_var).grid(row=1, column=3, sticky="w", pady=4)

        log_frame = ttk.LabelFrame(root, text="运行日志", padding=10)
        log_frame.grid(row=2, column=0, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=18, state=tk.DISABLED)
        self.log_text.grid(row=0, column=0, sticky="nsew")

        footer = ttk.Frame(root)
        footer.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        footer.columnconfigure(1, weight=1)

        self.run_button = ttk.Button(footer, text="开始", command=self._start)
        self.run_button.grid(row=0, column=0, padx=(0, 8))

        self.cancel_button = ttk.Button(footer, text="取消", command=self._cancel, state=tk.DISABLED)
        self.cancel_button.grid(row=0, column=1, sticky="w")

        ttk.Button(footer, text="清空日志", command=self._clear_log).grid(row=0, column=2, padx=(8, 0))

        self.progress = ttk.Progressbar(footer, mode="determinate", maximum=1)
        self.progress.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 4))

        ttk.Label(footer, textvariable=self.status_var).grid(row=2, column=0, columnspan=3, sticky="w")

    def _choose_src(self) -> None:
        selected = filedialog.askdirectory(title="选择 FITS 源目录")
        if not selected:
            return
        self.src_var.set(selected)
        if not self.dst_var.get().strip():
            self.status_var.set("输出目录留空时会自动使用源目录/organized")

    def _choose_dst(self) -> None:
        selected = filedialog.askdirectory(title="选择输出目录")
        if selected:
            self.dst_var.set(selected)

    def _start(self) -> None:
        src_text = self.src_var.get().strip()
        if not src_text:
            messagebox.showerror("缺少源目录", "请先选择 FITS 源目录。")
            return

        src = Path(src_text)
        dst_text = self.dst_var.get().strip()
        dst = Path(dst_text) if dst_text else src / "organized"

        keyword_text = self.keyword_var.get().strip() or "OBJECT"
        keyword = None if keyword_text.upper() == "AUTO" else keyword_text

        self.cancel_event.clear()
        self._set_running(True)
        self.progress.configure(value=0, maximum=1)
        self.status_var.set("正在扫描和归档...")
        self._append_log("")
        self._append_log("=== New run ===")

        args = {
            "src": src,
            "dst": dst,
            "recursive": self.recursive_var.get(),
            "mode": self.mode_var.get(),
            "keyword": keyword,
            "dry_run": self.dry_run_var.get(),
            "keep_structure": self.keep_structure_var.get(),
            "debug_object": self.debug_var.get(),
            "on_conflict": self.conflict_var.get(),
        }

        self.worker = threading.Thread(target=self._run_worker, args=(args,), daemon=True)
        self.worker.start()

    def _run_worker(self, args: dict[str, object]) -> None:
        try:
            result = organize(
                **args,
                log=lambda msg: self.events.put(("log", msg)),
                progress=lambda done, total: self.events.put(("progress", (done, total))),
                stop_requested=self.cancel_event.is_set,
            )
        except Exception as exc:
            self.events.put(("error", f"{type(exc).__name__}: {exc}"))
        else:
            self.events.put(("finished", result))

    def _cancel(self) -> None:
        self.cancel_event.set()
        self.status_var.set("正在取消，当前文件处理完后停止...")
        self.cancel_button.configure(state=tk.DISABLED)

    def _drain_events(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "progress":
                    done, total = payload  # type: ignore[misc]
                    self.progress.configure(maximum=max(int(total), 1), value=int(done))
                    self.status_var.set(f"进度：{done}/{total}")
                elif kind == "error":
                    self._append_log(f"ERROR: {payload}")
                    self.status_var.set("运行失败")
                    self._set_running(False)
                    messagebox.showerror("运行失败", str(payload))
                elif kind == "finished":
                    result = payload if isinstance(payload, dict) else {}
                    status = "已取消" if result.get("cancelled") else "完成"
                    self.status_var.set(
                        f"{status}：processed={result.get('processed', 0)}, "
                        f"skipped={result.get('skipped', 0)}, total={result.get('total', 0)}"
                    )
                    self._set_running(False)
        except queue.Empty:
            pass

        self.after(100, self._drain_events)

    def _set_running(self, running: bool) -> None:
        self.run_button.configure(state=tk.DISABLED if running else tk.NORMAL)
        self.cancel_button.configure(state=tk.NORMAL if running else tk.DISABLED)

    def _append_log(self, line: str) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, line + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _clear_log(self) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)


def main() -> None:
    app = FitsOrganizerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
