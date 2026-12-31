"""The desktop window. The agent runs in its own thread and talks to the window through a queue."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from .. import __version__, settings, spec
from ..agent.loop import SPENDING_LIMIT, Agent, Event, Result
from ..llm import pricing
from ..llm.deepseek import BASE_URL, MODEL, ApiError, DeepSeekClient
from ..tools.workspace import Workspace

INK, MUTED, LINE, PAPER, PANEL = "#1c2733", "#5b6875", "#d5dbe1", "#ffffff", "#f3f5f7"
ACCENT, ACCENT_DARK, GOOD, BAD, WARN = "#1f5fbf", "#174a96", "#1b7a43", "#b3261e", "#8a5a00"
MARK = {"completed": ("\u2713", GOOD), "in_progress": ("\u25b6", ACCENT), "pending": ("\u25cb", MUTED)}


def open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - opens Explorer or the default program
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.cancel = threading.Event()
        self.allow_all = False
        self.result: Result | None = None
        self.started = 0.0
        self._project: Path | None = None
        self.details: dict[str, dict] = {}
        self.streaming = ""       # which kind of streamed text the activity log ends with
        self.streamed = 0
        saved = settings.load()
        self.key = tk.StringVar(value=saved.get("api_key", ""))
        self.remember = tk.BooleanVar(value=bool(saved.get("api_key")))
        self.doc = tk.StringVar(value=saved.get("doc", ""))
        self.view = tk.StringVar(value=saved.get("view", ""))
        self.out = tk.StringVar(value=saved.get("out", ""))
        self.commands = tk.StringVar(value=saved.get("commands", "ask"))
        self.limit = tk.StringVar(value=saved.get("limit", f"{SPENDING_LIMIT:.2f}"))
        self.status = tk.StringVar(value="Ready")
        self.numbers = tk.StringVar()
        self.key_note = tk.StringVar()
        self._style()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(60, self.poll)

    # -- layout ---------------------------------------------------------------------
    def _style(self) -> None:
        root = self.root
        root.title(f"ArchCoder {__version__}")
        root.configure(bg=PANEL)
        icon = Path(getattr(sys, "_MEIPASS", Path(__file__).parents[2])) / "packaging" / "icon.png"
        if icon.is_file():
            self.icon = tk.PhotoImage(file=str(icon))
            root.iconphoto(True, self.icon)
        scale = root.winfo_fpixels("1i") / 96
        width = min(int(1120 * scale), root.winfo_screenwidth() - 40)
        height = min(int(760 * scale), root.winfo_screenheight() - 90)
        root.geometry(f"{width}x{height}")
        root.minsize(min(width, int(900 * scale)), min(height, int(600 * scale)))
        self.px = lambda n: int(n * scale)
        family = next((f for f in ("Segoe UI", "Noto Sans", "DejaVu Sans") if f in tkfont.families()), "TkDefaultFont")
        mono = next((f for f in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono") if f in tkfont.families()), "TkFixedFont")
        self.font, self.bold, self.mono = (family, 10), (family, 10, "bold"), (mono, 9)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=self.font, background=PANEL, foreground=INK, bordercolor=LINE,
                        lightcolor=PANEL, darkcolor=PANEL, troughcolor=PANEL, focuscolor=ACCENT)
        style.configure("Title.TLabel", font=(family, 16, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED, font=(family, 9))
        style.configure("Head.TLabel", font=self.bold)
        style.configure("TEntry", fieldbackground=PAPER, padding=self.px(5))
        style.configure("TButton", padding=(self.px(10), self.px(5)), background=PAPER)
        style.map("TButton", background=[("disabled", PANEL), ("active", "#e6ebf1")], foreground=[("disabled", "#98a2ad")])
        style.configure("Go.TButton", background=ACCENT, foreground="#ffffff", font=self.bold, padding=(self.px(14), self.px(8)))
        style.map("Go.TButton", background=[("disabled", "#b9c4d1"), ("active", ACCENT_DARK)], foreground=[("disabled", "#ffffff")])
        style.configure("Treeview", background=PAPER, fieldbackground=PAPER, rowheight=self.px(24), font=self.font)
        style.configure("Treeview.Heading", font=self.bold, background=PANEL)
        style.map("Treeview", background=[("selected", "#dbe7f8")], foreground=[("selected", INK)])
        for name in ("TCheckbutton", "TRadiobutton"):
            style.map(name, background=[("disabled", PANEL), ("active", PANEL)], foreground=[("disabled", "#98a2ad")])
        style.configure("TNotebook", background=PANEL)
        style.configure("TNotebook.Tab", padding=(self.px(14), self.px(6)), background=PANEL)
        style.map("TNotebook.Tab", background=[("selected", PAPER)])

    def _build(self) -> None:
        px, root = self.px, self.root
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)

        form = ttk.Frame(root, padding=(px(20), px(16)))
        form.grid(row=0, column=0, sticky="nsw")
        form.columnconfigure(0, weight=1, minsize=px(330))
        ttk.Label(form, text="ArchCoder", style="Title.TLabel").grid(sticky="w")
        ttk.Label(form, text=f"Architecture documents in, working project out.\nModel: {MODEL}", style="Muted.TLabel",
                  justify="left").grid(sticky="w", pady=(px(2), px(14)))
        self.inputs: list[tk.Widget] = []

        self._label(form, "DeepSeek API key")
        row = self._row(form)
        self.key_entry = ttk.Entry(row, textvariable=self.key, show="\u2022")
        self.key_entry.grid(row=0, column=0, sticky="ew")
        test = ttk.Button(row, text="Test", command=self.test_key, width=6)
        test.grid(row=0, column=1, padx=(px(6), 0))
        if settings.can_store_key():
            remember = ttk.Checkbutton(form, text="Remember on this computer (encrypted)", variable=self.remember)
            remember.grid(sticky="w", pady=(px(4), 0))
            self.inputs.append(remember)
        ttk.Label(form, textvariable=self.key_note, style="Muted.TLabel", wraplength=px(330)).grid(sticky="w", pady=(0, px(8)))
        self.inputs += [self.key_entry, test]

        for label, variable, pick in (
            ("Architecture documentation (.md)", self.doc, lambda: self.pick_file(self.doc)),
            ("Architecture views, PlantUML (.md)", self.view, lambda: self.pick_file(self.view)),
            ("Output folder", self.out, self.pick_folder),
        ):
            self._label(form, label)
            row = self._row(form, bottom=12)
            entry = ttk.Entry(row, textvariable=variable)
            entry.grid(row=0, column=0, sticky="ew")
            button = ttk.Button(row, text="Browse", command=pick, width=8)
            button.grid(row=0, column=1, padx=(px(6), 0))
            self.inputs += [entry, button]

        self._label(form, "Install and test commands")
        ttk.Label(form, text="They run on this computer, in the new project's folder.", style="Muted.TLabel").grid(sticky="w")
        for text, value in (("Ask me before each command", "ask"), ("Allow all", "allow"), ("Never run commands", "never")):
            radio = ttk.Radiobutton(form, text=text, value=value, variable=self.commands)
            radio.grid(sticky="w", pady=(px(2), 0))
            self.inputs.append(radio)

        row = ttk.Frame(form)
        row.grid(sticky="w", pady=(px(12), 0))
        ttk.Label(row, text="Spending limit (US$)", style="Head.TLabel").grid(row=0, column=0)
        limit = ttk.Entry(row, textvariable=self.limit, width=7, justify="right")
        limit.grid(row=0, column=1, padx=(px(8), px(8)))
        rate = "Peak hours: prices are doubled now" if pricing.is_peak() else "Off-peak prices now"
        ttk.Label(row, text=rate, style="Muted.TLabel").grid(row=0, column=2)
        self.inputs.append(limit)

        buttons = ttk.Frame(form)
        buttons.grid(sticky="ew", pady=(px(14), 0))
        buttons.columnconfigure(0, weight=1)
        self.go = ttk.Button(buttons, text="Generate project", style="Go.TButton", command=self.start)
        self.go.grid(row=0, column=0, sticky="ew")
        self.stop_button = ttk.Button(buttons, text="Stop", command=self.stop, state="disabled")
        self.stop_button.grid(row=0, column=1, padx=(px(8), 0), sticky="ns")
        self.start_program = ttk.Button(form, text="Start the generated application", state="disabled",
                                        command=lambda: self.result and self.result.program and open_path(self.result.program))
        self.start_program.grid(sticky="ew", pady=(px(10), 0))
        self.open_project = ttk.Button(form, text="Open project folder", state="disabled",
                                       command=lambda: self.result and open_path(self.result.project))
        self.open_project.grid(sticky="ew", pady=(px(6), 0))
        self.open_report = ttk.Button(form, text="Open run report", state="disabled",
                                      command=lambda: self.result and open_path(self.result.log / "report.md"))
        self.open_report.grid(sticky="ew", pady=(px(6), 0))

        self.tabs = ttk.Notebook(root)
        self.tabs.grid(row=0, column=1, sticky="nsew", padx=(0, px(16)), pady=(px(16), px(6)))
        work = ttk.Frame(self.tabs)
        work.rowconfigure(1, weight=1)
        work.columnconfigure(0, weight=1)
        self.plan = tk.Text(work, height=7, wrap="word", font=self.font, bg=PAPER, fg=INK, relief="flat",
                            padx=px(12), pady=px(8), state="disabled", cursor="arrow")
        self.plan.grid(row=0, column=0, sticky="ew", pady=(0, 1))
        self.log = self._text(work, 1)
        self.tabs.add(work, text="Progress")
        self.findings = self._tree(("severity", "message"), ("Severity", "Finding in the input design"), (90, 620), "Design check")
        self.finding = tk.StringVar(value="Gaps and contradictions found in the two input files appear here. The agent has to settle each one.")
        detail = ttk.Label(self.findings.master, textvariable=self.finding, padding=(px(12), px(10)), justify="left")
        detail.grid(row=1, column=0, columnspan=2, sticky="ew")
        detail.bind("<Configure>", lambda event: detail.configure(wraplength=event.width - px(24)))
        self.findings.bind("<<TreeviewSelect>>", self.show_finding)
        self.files = self._tree(("size",), ("Size",), (90,), "Files", first="File")
        self._put(self.plan, "The agent's plan appears here once it starts.", "muted")
        for box in (self.plan, self.log):
            for tag, options in (("muted", {"foreground": MUTED}), ("tool", {"foreground": ACCENT, "font": self.bold}),
                                 ("good", {"foreground": GOOD}), ("bad", {"foreground": BAD}), ("warn", {"foreground": WARN}),
                                 ("code", {"font": self.mono, "foreground": MUTED}), ("now", {"foreground": ACCENT, "font": self.bold})):
                box.tag_configure(tag, **options)

        bar = ttk.Frame(root, padding=(px(20), px(4), px(16), px(10)))
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar.columnconfigure(0, weight=1)
        ttk.Label(bar, textvariable=self.status).grid(row=0, column=0, sticky="w")
        ttk.Label(bar, textvariable=self.numbers, style="Muted.TLabel").grid(row=0, column=1, sticky="e")

    def _label(self, parent: ttk.Frame, text: str) -> None:
        ttk.Label(parent, text=text, style="Head.TLabel").grid(sticky="w", pady=(0, self.px(4)))

    def _row(self, parent: ttk.Frame, bottom: int = 0) -> ttk.Frame:
        row = ttk.Frame(parent)
        row.grid(sticky="ew", pady=(0, self.px(bottom)))
        row.columnconfigure(0, weight=1)
        return row

    def _text(self, parent: ttk.Frame, row: int) -> tk.Text:
        holder = ttk.Frame(parent)
        holder.grid(row=row, column=0, sticky="nsew")
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        box = tk.Text(holder, wrap="word", font=self.font, bg=PAPER, fg=INK, relief="flat", padx=self.px(12),
                      pady=self.px(8), state="disabled", spacing1=self.px(2))
        bar = ttk.Scrollbar(holder, command=box.yview)
        box.configure(yscrollcommand=bar.set)
        box.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        return box

    def _tree(self, columns, titles, widths, tab: str, first: str = "ID") -> ttk.Treeview:
        frame = ttk.Frame(self.tabs)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=columns, show="tree headings", selectmode="browse")
        tree.heading("#0", text=first, anchor="w")
        tree.column("#0", width=self.px(70 if first == "ID" else 520), stretch=first != "ID", anchor="w")
        for name, title, width in zip(columns, titles, widths):
            tree.heading(name, text=title, anchor="w")
            tree.column(name, width=self.px(width), stretch=name == "message", anchor="w")
        bar = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        for tag, colour in (("high", BAD), ("medium", WARN), ("low", MUTED)):
            tree.tag_configure(tag, foreground=colour)
        self.tabs.add(frame, text=tab)
        return tree

    # -- form -----------------------------------------------------------------------
    def pick_file(self, variable: tk.StringVar) -> None:
        name = filedialog.askopenfilename(parent=self.root, initialdir=os.path.dirname(variable.get()) or None,
                                          filetypes=[("Markdown", "*.md"), ("All files", "*.*")])
        if not name:
            return
        variable.set(os.path.normpath(name))
        # The two input files usually sit side by side, so fill in the other one.
        other, wanted = (self.view, "Architecture_View.md") if variable is self.doc else (self.doc, "Architecture_Documentation.md")
        beside = Path(name).with_name(wanted)
        if not other.get() and beside.is_file() and beside != Path(name):
            other.set(str(beside))

    def pick_folder(self) -> None:
        name = filedialog.askdirectory(parent=self.root, initialdir=self.out.get() or None)
        if name:
            self.out.set(os.path.normpath(name))

    def client(self) -> DeepSeekClient:
        return DeepSeekClient(self.key.get(), os.environ.get("ARCHCODER_BASE_URL", BASE_URL))

    def test_key(self) -> None:
        if not self.key.get().strip():
            self.key_note.set("Enter a key first.")
            return
        self.key_note.set("Checking the key...")
        client = self.client()

        def work() -> None:
            try:
                models = client.check_key()
                note = ("The key works." if MODEL in models
                        else f"The key works, but {MODEL} is not in its model list: {', '.join(models) or 'empty'}.")
            except ApiError as error:
                note = str(error)
            self.events.put(lambda: self.key_note.set(note))

        threading.Thread(target=work, daemon=True).start()

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        try:
            key = self.key.get().strip()
            if not key:
                raise ValueError("Enter your DeepSeek API key.")
            if not key.isascii() or any(c.isspace() for c in key):
                raise ValueError("The API key contains characters that do not belong there. Copy it again.")
            for name, variable in (("architecture documentation file", self.doc), ("architecture view file", self.view),
                                   ("output folder", self.out)):
                if not variable.get().strip():
                    raise ValueError(f"Choose the {name}.")
            try:
                limit = float(self.limit.get().strip().lstrip("$").replace(",", "."))
            except ValueError:
                limit = 0
            if not 0.05 <= limit <= 50:
                raise ValueError("Enter a spending limit between 0.05 and 50 US dollars.")
            design = spec.load(self.doc.get().strip(), self.view.get().strip())
            output = Path(self.out.get().strip())
            output.mkdir(parents=True, exist_ok=True)
            values = {"api_key": key, "doc": self.doc.get(), "view": self.view.get(), "out": self.out.get(),
                      "commands": self.commands.get(), "limit": self.limit.get()}
            try:
                settings.save(values, self.remember.get())
            except OSError as error:
                self.key_note.set(f"The settings could not be saved: {error}")
            self.cancel, self.allow_all, self.result = threading.Event(), self.commands.get() == "allow", None
            agent = Agent(self.client(), design, output, on_event=self.events.put, cancel=self.cancel,
                          allow_command=self.ask_command, commands_enabled=self.commands.get() != "never", limit=limit)
        except (ValueError, OSError) as error:
            messagebox.showerror("ArchCoder", str(error), parent=self.root)
            return
        for box in (self.plan, self.log):
            box.configure(state="normal")
            box.delete("1.0", "end")
            box.configure(state="disabled")
        self.files.delete(*self.files.get_children())
        self.findings.delete(*self.findings.get_children())
        self.streaming, self.started, self._project = "", time.monotonic(), agent.workspace.root
        self.numbers.set("")
        self.running(True)
        counts = f"{len(design['diagrams'])} diagrams, {len(design['requirements'])} requirements, {len(design['contracts'])} contracts"
        self._put(self.log, f"Read the design of {design['system']['name']}: {counts}.\nWriting to {agent.workspace.root}\n")

        def work() -> None:
            try:
                agent.run()
            except Exception as error:  # last resort: the window must never wait for a dead thread
                self.events.put(Event("error", f"Unexpected problem: {type(error).__name__}: {error}"))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def stop(self) -> None:
        self.cancel.set()
        self.stop_button.configure(state="disabled")
        self.status.set("Stopping...")

    def running(self, on: bool) -> None:
        for widget in self.inputs:
            widget.configure(state="disabled" if on else "normal")
        self.go.configure(state="disabled" if on else "normal", text="Generating..." if on else "Generate project")
        self.stop_button.configure(state="normal" if on else "disabled")
        for button in (self.open_project, self.open_report):
            button.configure(state="normal" if self.result else "disabled")
        self.start_program.configure(state="normal" if self.result and self.result.program else "disabled")

    def close(self) -> None:
        if self.worker and self.worker.is_alive():
            if not messagebox.askyesno("ArchCoder", "The project is still being generated. Stop and close?", parent=self.root):
                return
            self.cancel.set()
            self.worker.join(3)
        self.root.destroy()

    # -- permission -----------------------------------------------------------------
    def ask_command(self, text: str) -> bool:
        """Called from the agent thread; waits until the user has answered in the window."""
        if self.allow_all:
            return True
        answer: dict = {}
        ready = threading.Event()
        self.events.put(lambda: self._command_dialog(text, answer, ready))
        while not ready.wait(0.2):
            if self.cancel.is_set():
                return False
        self.allow_all = self.allow_all or answer.get("all", False)
        return answer.get("allow", False)

    def _command_dialog(self, text: str, answer: dict, ready: threading.Event) -> None:
        px = self.px
        self.status.set("Waiting for your answer")
        box = tk.Toplevel(self.root, bg=PANEL)
        box.title("Allow this command?")
        box.transient(self.root)
        box.resizable(False, False)
        frame = ttk.Frame(box, padding=px(20))
        frame.grid()
        ttk.Label(frame, text="The agent wants to run this in the project folder:").grid(sticky="w")
        tk.Label(frame, text=text, font=self.mono, bg=PAPER, fg=INK, anchor="w", justify="left", wraplength=px(480),
                 padx=px(10), pady=px(8), relief="solid", bd=1).grid(sticky="ew", pady=px(10))
        ttk.Label(frame, text="Install and test commands run code from the new project and from the packages it uses.",
                  style="Muted.TLabel", wraplength=px(480)).grid(sticky="w", pady=(0, px(14)))
        buttons = ttk.Frame(frame)
        buttons.grid(sticky="e")

        def finish(allow: bool, everything: bool = False) -> None:
            answer.update(allow=allow, all=everything)
            ready.set()
            box.destroy()

        for column, (label, action) in enumerate((("Don't allow", lambda: finish(False)), ("Allow all in this run", lambda: finish(True, True)),
                                                  ("Allow", lambda: finish(True)))):
            button = ttk.Button(buttons, text=label, command=action)
            button.grid(row=0, column=column, padx=(px(8), 0))
        button.focus_set()
        box.bind("<Return>", lambda _: finish(True))
        box.bind("<Escape>", lambda _: finish(False))
        box.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        box.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - box.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - box.winfo_height()) // 3
        box.geometry(f"+{max(0, x)}+{max(0, y)}")
        box.grab_set()

        def follow_stop() -> None:
            if self.cancel.is_set() and box.winfo_exists():
                finish(False)
            elif box.winfo_exists():
                box.after(200, follow_stop)

        follow_stop()

    # -- events ---------------------------------------------------------------------
    def poll(self) -> None:
        for _ in range(400):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            event() if callable(event) else self.show(event)
        if self.worker and self.worker.is_alive() and not self.cancel.is_set() and self.streaming:
            word = {"thinking": "thinking", "text": "answering", "tool_stream": "writing"}[self.streaming]
            self.status.set(f"DeepSeek is {word} ({self.streamed:,} characters)")
        self.root.after(60, self.poll)

    def _put(self, box: tk.Text, text: str, tag: str = "") -> None:
        at_end = box.yview()[1] > 0.99
        box.configure(state="normal")
        box.insert("end", text, tag)
        box.configure(state="disabled")
        if at_end:
            box.see("end")

    def show(self, event: Event) -> None:
        kind = event.kind
        if kind in ("thinking", "text", "tool_stream"):
            if self.streaming != kind:
                if "text" in (kind, self.streaming):
                    self._put(self.log, "\n")
                self.streaming, self.streamed = kind, 0
            self.streamed += len(event.text)
            if kind == "text":
                self._put(self.log, event.text)
            return
        if self.streaming == "text":
            self._put(self.log, "\n")
        self.streaming = ""
        if kind == "status":
            self.status.set(event.text)
            if event.text.startswith("Check"):
                self._put(self.log, f"{event.text}\n", "now")
        elif kind == "retry":
            self._put(self.log, f"{event.text}\n", "warn")
        elif kind == "tool":
            self._put(self.log, f"{event.text}  ", "tool")
            self._put(self.log, f"{self.describe(event)}\n", "code")
        elif kind == "result":
            if not event.data["ok"]:
                self._put(self.log, f"    {event.text.strip()[:400]}\n", "bad")
            elif event.data["name"] in ("run_command", "check_project"):
                self._put(self.log, f"    {event.text.strip()[-600:]}\n", "code")
        elif kind == "plan":
            self.plan.configure(state="normal")
            self.plan.delete("1.0", "end")
            for step in event.data["steps"]:
                mark, _ = MARK.get(step["status"], MARK["pending"])
                tag = {"completed": "good", "in_progress": "now"}.get(step["status"], "muted")
                self.plan.insert("end", f"{mark}  {step['title']}\n", tag)
            self.plan.configure(state="disabled", height=min(12, max(4, len(event.data["steps"]) + 1)))
            now = next((i for i, s in enumerate(event.data["steps"], 1) if s["status"] == "in_progress"), 1)
            self.plan.see(f"{now}.0")
        elif kind == "findings":
            self.details = {item["id"]: item for item in event.data["findings"]}
            self.finding.set("Select a finding to read it in full. The decision for each one is in docs/DESIGN_DECISIONS.md.")
            for item in event.data["findings"]:
                self.findings.insert("", "end", text=item["id"], values=(item["severity"], item["message"]), tags=(item["severity"],))
            self.tabs.tab(1, text=f"Design check ({len(event.data['findings'])})")
        elif kind == "usage":
            usage = event.data["usage"]
            minutes = (time.monotonic() - self.started) / 60
            self.numbers.set(f"{minutes:.0f} min    {usage.prompt:,} tokens in ({usage.cached:,} cached), {usage.completion:,} out    "
                             f"${event.data['spent']:.2f} of ${event.data['limit']:.2f}")
        elif kind in ("done", "error"):
            self.finish(event)
        if kind in ("file", "done", "error"):
            self.list_files()

    def show_finding(self, _event: tk.Event) -> None:
        chosen = self.findings.selection()
        item = self.details.get(self.findings.item(chosen[0], "text")) if chosen else None
        if item:
            self.finding.set(f"{item['id']} ({item['severity']}): {item['message']}\nWhere: {item['where']}")

    @staticmethod
    def describe(event: Event) -> str:
        try:
            args = json.loads(event.data["arguments"] or "{}")
        except ValueError:
            return ""
        if not isinstance(args, dict):
            return ""
        return str(args.get("command") or args.get("path") or args.get("pattern") or "")[:160]

    def list_files(self) -> None:
        folder = self.result.project if self.result else self._project
        if not folder:
            return
        space = Workspace(folder)
        self.files.delete(*self.files.get_children())
        names = space.files()
        for name in names:
            self.files.insert("", "end", text=name, values=(f"{(space.root / name).stat().st_size:,}",))
        self.tabs.tab(2, text=f"Files ({len(names)})")

    def finish(self, event: Event) -> None:
        self.result = event.data.get("result")
        self.running(False)
        status = self.result.status if self.result else "failed"
        done = ("Finished. The design check, the project's tests, the window check and the build passed." if self.result and self.result.tested
                else "Finished. The design check passed, but the project was not run on this computer.")
        title, tag = {"complete": (done, "good" if self.result and self.result.tested else "warn"),
                      "incomplete": ("Finished, but some checks are still open. See the run report.", "warn"),
                      "stopped": ("Stopped.", "warn")}.get(status, ("The run failed.", "bad"))
        self.status.set(title)
        self._put(self.log, f"\n{title}\n", tag)
        if status in ("stopped", "failed") or event.text.endswith(("are kept.", "was restored.")):
            self._put(self.log, f"{event.text}\n", tag)
        if self.result and not self.result.report.ok and status == "incomplete":
            self._put(self.log, self.result.report.as_text(20) + "\n", "warn")
        if self.result:
            for name, text in self.result.checks.items():
                self._put(self.log, f"Project's {name}: {text}\n", "muted")
            self._put(self.log, f"Estimated cost: ${self.result.spent:.2f}\n", "muted")


def main() -> int:
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on high-resolution screens
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0
