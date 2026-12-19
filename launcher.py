#!/usr/bin/env python3
"""Tkinter launcher for dataroom_indexer - offline, no third-party deps."""
from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import indexer as idx


class Launcher(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"Data-Room Indexer {idx.APP_VERSION}")
        self.minsize(520, 320)
        self.geometry("640x480")
        self._out: Path | None = None
        self._busy = False
        self._build()

    def _build(self) -> None:
        pad = {"padx": 12, "pady": 6}
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Data-Room Folder").grid(row=0, column=0, sticky="w")
        self.src_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.src_var).grid(row=1, column=0, sticky="ew", **pad)
        ttk.Button(frm, text="Browse...", command=self._browse_src).grid(row=1, column=1, **pad)

        ttk.Label(frm, text="Output Folder").grid(row=2, column=0, sticky="w")
        self.out_var = tk.StringVar(value=str(Path.cwd() / "dataroom_out"))
        ttk.Entry(frm, textvariable=self.out_var).grid(row=3, column=0, sticky="ew", **pad)
        ttk.Button(frm, text="Browse...", command=self._browse_out).grid(row=3, column=1, **pad)

        self.deep_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            frm,
            text="Deep Full-Text Index (search inside files + content DD tagging)",
            variable=self.deep_var,
        ).grid(row=4, column=0, columnspan=2, sticky="w", **pad)

        ttk.Label(frm, text="Restricted Terms (comma-separated)").grid(row=5, column=0, sticky="w")
        self.terms_var = tk.StringVar(value=",".join(idx.DEFAULT_RESTRICTED))
        ttk.Entry(frm, textvariable=self.terms_var).grid(row=6, column=0, columnspan=2, sticky="ew", **pad)

        ttk.Label(frm, text="DD Taxonomy Preset").grid(row=7, column=0, sticky="w")
        self.preset_var = tk.StringVar(value="mining")
        ttk.Combobox(
            frm,
            textvariable=self.preset_var,
            values=("mining", "general", "basic"),
            state="readonly",
        ).grid(row=8, column=0, columnspan=2, sticky="ew", **pad)

        btns = ttk.Frame(frm)
        btns.grid(row=9, column=0, columnspan=2, sticky="w", **pad)
        self.run_btn = ttk.Button(btns, text="Run Indexer", command=self._run)
        self.run_btn.pack(side="left", padx=(0, 8))
        self.open_btn = ttk.Button(btns, text="Open Index", command=self._open, state="disabled")
        self.open_btn.pack(side="left")

        self.status = tk.StringVar(value="Ready.")
        ttk.Label(frm, textvariable=self.status, wraplength=580).grid(
            row=10, column=0, columnspan=2, sticky="w", **pad
        )
        self.progress = ttk.Progressbar(frm, mode="determinate")
        self.progress.grid(row=11, column=0, columnspan=2, sticky="ew", **pad)
        frm.columnconfigure(0, weight=1)

    def _browse_src(self) -> None:
        path = filedialog.askdirectory(title="Select data-room folder")
        if path:
            self.src_var.set(path)

    def _browse_out(self) -> None:
        path = filedialog.askdirectory(title="Select output folder")
        if path:
            self.out_var.set(path)

    def _run(self) -> None:
        if self._busy:
            return
        src, out = Path(self.src_var.get().strip()), Path(self.out_var.get().strip())
        if not src.is_dir():
            messagebox.showerror("Missing folder", "Choose a valid Data-Room Folder.")
            return
        if not out.as_posix():
            messagebox.showerror("Missing folder", "Choose an Output Folder.")
            return
        terms = [t.strip() for t in self.terms_var.get().split(",") if t.strip()]
        deep = bool(self.deep_var.get())
        preset = self.preset_var.get().strip() or "mining"
        self._busy = True
        self.run_btn.configure(state="disabled")
        self.open_btn.configure(state="disabled")
        self.progress.configure(value=0, maximum=100)
        self.status.set("Starting...")

        def on_progress(done: int, total: int, rel: str) -> None:
            def ui() -> None:
                self.progress.configure(maximum=max(total, 1), value=done)
                self.status.set(f"Indexed {done}/{total}: {rel}")

            self.after(0, ui)

        def worker() -> None:
            code = 1
            err: BaseException | None = None
            try:
                code = idx.run_indexer(
                    src, out, terms, deep=deep, on_progress=on_progress,
                    dd_preset=preset,
                )
            except Exception as exc:
                err = exc
                code = 1
            finally:
                def done() -> None:
                    self._busy = False
                    self.run_btn.configure(state="normal")
                    if err is not None:
                        self.status.set(f"Error: {err}")
                        messagebox.showerror("Indexer", str(err))
                    elif code == 0:
                        self._out = out.resolve()
                        self.open_btn.configure(state="normal")
                        self.progress.configure(value=self.progress["maximum"])
                        self.status.set(f"Done: {self._out / 'index.html'}")
                    else:
                        self.status.set("Indexer failed. Check the folder paths.")
                        messagebox.showerror("Indexer", "Indexing failed.")

                self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _open(self) -> None:
        if not self._out:
            return
        html = self._out / "index.html"
        if html.is_file():
            webbrowser.open(html.as_uri())
        else:
            messagebox.showerror("Missing file", f"Not found: {html}")


def main() -> None:
    Launcher().mainloop()


if __name__ == "__main__":
    main()
