"""Simple three-action GUI for the N647 ECG generator and classifier."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import zlib

# Resolve the shared serial modules in the adjacent runnable package.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "NPU_AI"))

import matplotlib
import numpy as np
import serial.tools.list_ports
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from ecg250_link import Link, canonical_int8, load_package, open_serial
from ecg250_viewer import SessionLog, annotate, serial_port_options

matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False


def enable_high_dpi():
    """Enable per-monitor DPI scaling before Tk creates its first window."""
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


enable_high_dpi()

PHASES = {
    "upload": "上传心电", "generation": "板内生成", "wave_readback": "读取波形",
    "input_checking": "标准预处理", "inference": "NPU 分类", "readback": "核对量化输入",
    "connection": "连接与身份核对", "lead": "切换 LCD 导联",
}
SUPPORTED_EXTENSIONS = ("E2BP_LCD_SDE_V1", "E2BP_LCD_SDE_V2", "E2BP_LCD_SDE_V3",
                        "E2BP_LCD_SDE_V4", "E2BP_LCD_AI_ITO_V1", "E2BP_LCD_AI_ITO_V2",
                        "E2BP_LCD_AI_ITO_V3", "E2BP_LCD_AI_ITO_V4")
STANDARD_EXTENSION = "E2BP_LCD_AI_ITO_V4"


SOURCE_NAMES = {"generated": "生成波形", "builtin": "自带波形", "imported": "导入文件"}


def classification_summary(source, target, predicted):
    """Format a result with an explicit waveform source and locked target."""
    prefix = SOURCE_NAMES[source]
    if target is None:
        return f"{prefix} · 预测 {predicted}", None
    correct = predicted == target
    text = f"{prefix} · 目标 {target} · 预测 {predicted} · {'一致' if correct else '不一致'}"
    return text, correct


def load_waveform_csv(path, lead_names):
    """Load the project's 500 Hz, 10 s, 12-lead CSV without changing samples."""
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.reader(stream)
        try:
            header = next(reader)
        except StopIteration as error:
            raise ValueError("CSV 文件为空。") from error
        normalized = {name.strip().lower(): i for i, name in enumerate(header)}
        missing = [lead for lead in lead_names if lead.lower() not in normalized]
        if missing:
            raise ValueError("CSV 缺少导联列：" + "、".join(missing))
        indices = [normalized[lead.lower()] for lead in lead_names]
        rows = []
        for line_number, row in enumerate(reader, start=2):
            if not row or all(not value.strip() for value in row):
                continue
            try:
                rows.append([float(row[index]) for index in indices])
            except (IndexError, ValueError) as error:
                raise ValueError(f"CSV 第 {line_number} 行导联数据无效。") from error
    if len(rows) != 5000:
        raise ValueError(f"CSV 必须恰好包含 5000 个采样点，当前为 {len(rows)} 个。")
    raw = np.asarray(rows, dtype=np.float32).T
    if raw.shape != (12, 5000) or not np.isfinite(raw).all():
        raise ValueError("CSV 必须是有限数值的 12 导联 × 5000 点心电数据。")
    return raw


class App:
    def __init__(self, hidden=False):
        self.package = Path(__file__).resolve().parent
        self.manifest, self.samples = load_package()
        self.labels = self.manifest["labels"]
        self.leads = self.manifest["lead_names"]
        single = self.samples["targets"].sum(axis=1) == 1
        truth = np.argmax(self.samples["targets"], axis=1)
        reference = self.samples["reference_probabilities"]
        predicted = np.argmax(reference, axis=1)
        ordered = np.sort(reference, axis=1)
        margin = ordered[:, -1] - ordered[:, -2]
        # The target selector is a demonstration set, so use single-label
        # records that the frozen classifier recognizes with a robust margin.
        self.eligible = []
        for label_index in range(len(self.labels)):
            candidates = np.flatnonzero(single & (truth == label_index) &
                                        (predicted == label_index) & (margin >= 0.05))
            self.eligible.extend(sorted(candidates.tolist(), key=lambda i: -float(margin[i])))
        self.sample_rows = [self._sample_name(i) for i in self.eligible]
        self.sample_lookup = dict(zip(self.sample_rows, self.eligible))

        self.root = tk.Tk()
        self.root.title("STM32N647 心电信号发生与分类")
        dpi = max(96.0, float(self.root.winfo_fpixels("1i")))
        self.root.tk.call("tk", "scaling", dpi / 72.0)
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        width = min(1500, max(1050, int(screen_width * 0.86)))
        height = min(1000, max(720, int(screen_height * 0.84)))
        left = max(0, (screen_width - width) // 2)
        top = max(0, (screen_height - height) // 2)
        self.root.geometry(f"{width}x{height}+{left}+{top}")
        self.root.minsize(960, 680)
        if hidden:
            self.root.withdraw()
        self.queue = queue.Queue()
        self.link = None
        self.closed = False
        self.busy = False
        self.worker = None
        self.phase = "idle"
        self.phase_start = time.monotonic()
        self.fraction = None
        self.log = SessionLog(self.manifest, "physical_serial")
        self.index = self.eligible[0]
        self.generated = None
        self.generated_reusable = False
        self.imported = None
        # This is the single source of truth for both the plot and classify.
        # Never infer it from button state or a sample combobox selection.
        self.display_source = "builtin"
        self.last_csv_path = None
        self.streaming = False
        self.stream_ready = False
        self.stream_params = None
        self.stream_sample_id = None
        self.stream_lead_index = 1
        self.stream_values = np.empty(0, dtype=np.float32)
        self.stream_times = np.empty(0, dtype=np.float64)
        self.stream_last_end = None
        self.stream_first_chunk = True
        self.stream_auto_view = True
        self.stream_history_limit = 150000  # five minutes at 500 Hz
        self.stream_stop_event = threading.Event()
        self.stream_thread = None
        self.stream_preview_paused = False

        self.port = tk.StringVar()
        self.category = tk.StringVar(value="NORM")
        self.bpm = tk.StringVar(value="75")
        self.noise = tk.StringVar(value="120")
        self.seed = tk.StringVar(value="1234")
        self.lead = tk.StringVar(value="II")
        self.sample_choice = tk.StringVar(value=self.sample_rows[0])
        self.status = tk.StringVar(value="未连接")
        self.operation = tk.StringVar(value="未连接")
        self.controls = []
        self.generation_controls = []
        self._build_menu()
        self._build_ui()
        self.refresh_ports()
        self.draw()
        self.set_busy(False)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.poll)

    def _sample_name(self, index):
        label = self.labels[int(np.argmax(self.samples["targets"][index]))]
        return f"{index:03d}  |  ECG {int(self.samples['ecg_id'][index])}  |  {label}"

    def _build_menu(self):
        menu = tk.Menu(self.root)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="导入心电 CSV…", command=self.import_waveform)
        file_menu.add_command(label="当前波形另存为 CSV…", command=self.save_current_csv)
        file_menu.add_command(label="查看最近日志位置", command=self.show_log_path)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.close)
        menu.add_cascade(label="文件", menu=file_menu)
        self.root.configure(menu=menu)

    def _build_ui(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        page = "#f2f5f7"
        card = "#ffffff"
        ink = "#243744"
        muted = "#6c7f8a"
        blue = "#16789a"
        border = "#d5dee3"
        self.root.configure(background=page)
        style.configure("Page.TFrame", background=page)
        style.configure("Card.TFrame", background=card)
        style.configure("Card.TLabel", background=card, foreground=ink,
                        font=("Microsoft YaHei", 9))
        style.configure("Muted.Card.TLabel", background=card, foreground=muted,
                        font=("Microsoft YaHei", 9))
        style.configure("Connected.Card.TLabel", background=card, foreground="#237a57",
                        font=("Microsoft YaHei", 9, "bold"))
        style.configure("Card.TLabelframe", background=card, bordercolor=border,
                        lightcolor=border, darkcolor=border, relief="solid", borderwidth=1)
        style.configure("Card.TLabelframe.Label", background=card, foreground=ink,
                        font=("Microsoft YaHei", 9, "bold"), padding=(2, 1))
        style.configure("Primary.TButton", background=blue, foreground="white", bordercolor=blue,
                        font=("Microsoft YaHei", 9, "bold"), padding=(13, 8), relief="flat")
        style.map("Primary.TButton", background=[("active", "#126987"),
                                                  ("pressed", "#0e5871"),
                                                  ("disabled", "#b4c5cc")])
        style.configure("Action.TButton", background="#e9f1f4", foreground=ink,
                        bordercolor="#cbd9df", font=("Microsoft YaHei", 9),
                        padding=(13, 8), relief="flat")
        style.map("Action.TButton", background=[("active", "#dce9ee"),
                                                 ("pressed", "#ccdfe6"),
                                                 ("disabled", "#eef1f2")],
                  foreground=[("disabled", "#a1adb3")])
        style.configure("Tool.TButton", background=card, foreground=ink, bordercolor=border,
                        font=("Microsoft YaHei", 8), padding=(8, 4), relief="flat")
        style.map("Tool.TButton", background=[("active", "#eaf1f4"), ("pressed", "#dce8ed")])
        style.configure("PlotTitle.TLabel", background=card, foreground=ink,
                        font=("Microsoft YaHei", 10, "bold"))
        style.configure("Neutral.Result.TLabel", background=card, foreground=muted,
                        font=("Microsoft YaHei", 13, "bold"))
        style.configure("Consistent.Result.TLabel", background=card, foreground="#19734f",
                        font=("Microsoft YaHei", 13, "bold"))
        style.configure("Mismatch.Result.TLabel", background=card, foreground="#b54a45",
                        font=("Microsoft YaHei", 13, "bold"))
        style.configure("Operation.Card.TLabel", background=card, foreground=muted,
                        font=("Microsoft YaHei", 10, "bold"))
        style.configure("TEntry", fieldbackground="white", foreground=ink,
                        bordercolor=border, lightcolor=border, darkcolor=border, padding=5)
        style.configure("TCombobox", fieldbackground="white", foreground=ink,
                        bordercolor=border, lightcolor=border, darkcolor=border, padding=4)
        style.configure("Blue.Horizontal.TProgressbar", troughcolor="#dfe7eb", background=blue,
                        bordercolor="#dfe7eb", lightcolor=blue, darkcolor=blue)

        outer = ttk.Frame(self.root, padding=(12, 10), style="Page.TFrame")
        outer.pack(fill="both", expand=True)

        connection = ttk.LabelFrame(outer, text="连接", padding=(9, 7), style="Card.TLabelframe")
        connection.pack(fill="x")
        self.port_box = ttk.Combobox(connection, textvariable=self.port, width=34, state="readonly")
        self.port_box.pack(side="left")
        self.controls.append(self.port_box)
        self.refresh = ttk.Button(connection, text="刷新", command=self.refresh_ports, style="Tool.TButton")
        self.refresh.pack(side="left", padx=6)
        self.controls.append(self.refresh)
        self.connect = ttk.Button(connection, text="连接", command=self.connection, style="Tool.TButton")
        self.connect.pack(side="left")
        self.device_state = ttk.Label(connection, text="未连接", style="Muted.Card.TLabel")
        self.device_state.pack(side="right")

        settings = ttk.LabelFrame(outer, text="参数", padding=(9, 7), style="Card.TLabelframe")
        settings.pack(fill="x", pady=(8, 4))
        ttk.Label(settings, text="类别", style="Card.TLabel").pack(side="left")
        self.category_box = ttk.Combobox(settings, textvariable=self.category, values=self.labels,
                                         width=7, state="readonly")
        self.category_box.pack(side="left", padx=(5, 16))
        self.controls.append(self.category_box)
        self.generation_controls.append(self.category_box)
        for title, variable, width, unit in (
            ("心率", self.bpm, 6, "bpm"), ("噪声", self.noise, 6, "‰"),
            ("随机种子", self.seed, 10, ""),
        ):
            ttk.Label(settings, text=title, style="Card.TLabel").pack(side="left")
            entry = ttk.Entry(settings, textvariable=variable, width=width)
            entry.pack(side="left", padx=(5, 3))
            self.controls.append(entry)
            self.generation_controls.append(entry)
            if unit:
                ttk.Label(settings, text=unit, style="Muted.Card.TLabel").pack(side="left", padx=(0, 14))

        operations = ttk.LabelFrame(outer, text="操作", padding=(9, 8), style="Card.TLabelframe")
        operations.pack(fill="x", pady=4)
        self.generate_button = ttk.Button(operations, text="开始生成", style="Primary.TButton",
                                          command=self.generate_waveform)
        self.generate_button.pack(side="left", padx=(0, 9))
        self.sample_box = ttk.Combobox(operations, textvariable=self.sample_choice,
                                       values=self.sample_rows, width=31, state="readonly")
        self.sample_box.pack(side="left", padx=(0, 7))
        self.controls.append(self.sample_box)
        self.show_button = ttk.Button(operations, text="显示目标心电", style="Action.TButton",
                                      command=self.show_selected_sample)
        self.show_button.pack(side="left", padx=(0, 9))
        self.classify_button = ttk.Button(operations, text="分类当前心电", style="Action.TButton",
                                          command=self.classify_current)
        self.classify_button.pack(side="left")

        plot_card = ttk.Frame(outer, padding=(9, 7), style="Card.TFrame")
        plot_card.pack(fill="both", expand=True, pady=(4, 6))
        plot_bar = ttk.Frame(plot_card, style="Card.TFrame")
        plot_bar.pack(fill="x", pady=(0, 5))
        self.caption = ttk.Label(plot_bar, style="PlotTitle.TLabel")
        self.caption.pack(side="left")
        self.lead_box = ttk.Combobox(plot_bar, textvariable=self.lead, values=self.leads,
                                     width=6, state="readonly")
        self.lead_box.pack(side="right", padx=(6, 0))
        self.controls.append(self.lead_box)
        self.lead_box.bind("<<ComboboxSelected>>", lambda _event: self.change_lead())
        ttk.Label(plot_bar, text="导联", style="Card.TLabel").pack(side="right")
        ttk.Button(plot_bar, text="二维框选缩放", style="Tool.TButton",
                   command=self.activate_zoom).pack(side="right", padx=(4, 8))
        ttk.Button(plot_bar, text="拖动", style="Tool.TButton",
                   command=self.activate_pan).pack(side="right", padx=4)
        ttk.Button(plot_bar, text="复位", style="Tool.TButton",
                   command=self.reset_plot_view).pack(side="right", padx=4)

        figure = Figure(figsize=(11, 4.8), dpi=100, facecolor=card)
        self.axes = figure.add_subplot(111)
        self.axes.set_facecolor(card)
        self.canvas = FigureCanvasTkAgg(figure, master=plot_card)
        canvas_widget = self.canvas.get_tk_widget()
        canvas_widget.configure(background=card, highlightthickness=0)
        canvas_widget.pack(fill="both", expand=True)
        self.nav_toolbar = NavigationToolbar2Tk(self.canvas, plot_card, pack_toolbar=False)
        self.nav_toolbar.update()
        self.canvas.mpl_connect("scroll_event", self.zoom_with_wheel)

        bottom = ttk.Frame(outer, padding=(10, 7), style="Card.TFrame")
        bottom.pack(fill="x")
        ttk.Label(bottom, text="分类结果", style="Card.TLabel").pack(side="left")
        self.result = ttk.Label(bottom, text="—", style="Neutral.Result.TLabel")
        self.result.pack(side="left", padx=(14, 0))
        self.progress = ttk.Progressbar(bottom, maximum=100, length=260,
                                        style="Blue.Horizontal.TProgressbar")
        self.progress.pack(side="right", fill="x", expand=True, padx=(12, 0))
        self.operation_label = ttk.Label(bottom, textvariable=self.operation,
                                         style="Operation.Card.TLabel", width=12, anchor="e")
        self.operation_label.pack(side="right", padx=(28, 0))

    def refresh_ports(self):
        records = [dict(device=p.device, description=p.description, vid=p.vid, pid=p.pid)
                   for p in serial.tools.list_ports.comports()]
        self.port_choices, default = serial_port_options(records)
        self.port_box["values"] = list(self.port_choices)
        if self.port.get() not in self.port_choices:
            self.port.set(default)

    def set_busy(self, value):
        self.busy = value
        for control in self.controls:
            control["state"] = "disabled" if value else "readonly" if isinstance(control, ttk.Combobox) else "normal"
        for control in self.generation_controls:
            if self.streaming: control["state"] = "disabled"
        if self.streaming: self.sample_box["state"] = "disabled"
        self.connect["state"] = "disabled" if value or self.streaming else "normal"
        linked = self.link is not None
        ready = linked and self.link.identity.get("model_status") == 0
        standard = linked and self.link.identity.get("lcd_extension") == STANDARD_EXTENSION
        self.generate_button["state"] = "normal" if standard and not value else "disabled"
        self.show_button["state"] = "normal" if not value and not self.streaming else "disabled"
        classify_ready = ready and (not self.streaming or self.stream_ready)
        if not self.streaming and self.display_source == "generated" and self.generated is None:
            classify_ready = False
        self.classify_button["state"] = "normal" if classify_ready and not value else "disabled"

    def launch(self, phase, task):
        self.set_busy(True)
        self.phase = phase
        self.phase_start = time.monotonic()
        self.fraction = None
        operation_text = {
            "connection": "正在连接", "generation": "正在生成",
            "wave_readback": "正在停止", "upload": "正在传输",
            "lead": "正在切换", "inference": "正在分类",
        }
        self.operation.set(operation_text.get(phase, "正在处理"))
        if phase == "inference":
            self.result.configure(text="—", style="Neutral.Result.TLabel")
        self.progress.stop()
        self.progress.configure(mode="indeterminate")
        self.progress.start(15)
        def work():
            try:
                task()
            except Exception as error:
                self.queue.put(("error", str(error)))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def connection(self):
        if self.busy:
            return
        if self.link:
            self.link.transport.close()
            self.link = None
            self.connect["text"] = "连接"
            self.device_state["text"] = "未连接"
            self.device_state.configure(style="Muted.Card.TLabel")
            self.status.set("已断开。")
            self.operation.set("未连接")
            self.result.configure(text="—", style="Neutral.Result.TLabel")
            self.set_busy(False)
            return
        port = self.port_choices.get(self.port.get())
        if not port:
            messagebox.showinfo("串口", "请选择板载 CH340 串口。")
            return
        def task():
            transport = open_serial(port)
            try:
                link = Link(transport, self.manifest)
                link.handshake()
                if self.closed:
                    transport.close()
                    return
                self.queue.put(("connected", link))
            except Exception:
                transport.close()
                raise
        self.log.data.update(port=port, baudrate=921600)
        self.launch("connection", task)

    def _current_raw(self):
        if self.display_source == "generated":
            if self.generated is None:
                raise ValueError("当前显示的是连续生成预览，但还没有可分类的完整十二导联快照。")
            return self.generated[0]
        if self.display_source == "imported":
            if self.imported is None:
                raise ValueError("导入文件已经失效，请重新导入。")
            return self.imported[0]
        return self.samples["raw_mv"][self.index]

    def _current_source(self):
        return self.display_source

    def _target_label(self):
        if self.display_source == "generated" and self.stream_params:
            return self.stream_params["category"]
        if self.display_source == "generated" and self.generated:
            return self.generated[1]["category"]
        if self.display_source == "imported":
            return None
        return self.labels[int(np.argmax(self.samples["targets"][self.index]))]

    def draw(self):
        lead_index = self.leads.index(self.lead.get())
        raw = self._current_raw()
        if self.display_source == "generated" and self.generated:
            params = self.generated[1]
            title = f"{params['category']} · {params['bpm']} bpm · seed {params['seed']}"
        elif self.display_source == "imported" and self.imported:
            title = f"{self.imported[1]} · 导入文件"
        else:
            title = f"ECG {int(self.samples['ecg_id'][self.index])} · {self._target_label()}"
        self.caption["text"] = title
        self.axes.clear()
        self.axes.set_facecolor("#ffffff")
        self.wave_line, = self.axes.plot(np.arange(5000) / 500.0, raw[lead_index],
                                         linewidth=1.05, color="#087fa5")
        self.axes.set(xlabel="时间 / 秒", ylabel="mV", title=self.lead.get(), xlim=(0, 10))
        self.axes.grid(color="#dce9ef", linewidth=0.75, alpha=0.75)
        self.axes.tick_params(colors="#526f7f", labelsize=9)
        self.axes.xaxis.label.set_color("#38596b")
        self.axes.yaxis.label.set_color("#38596b")
        self.axes.title.set_color("#17364a")
        for spine in self.axes.spines.values():
            spine.set_color("#bcd1db")
            spine.set_linewidth(0.8)
        self.canvas.figure.tight_layout()
        self.canvas.draw()

    def apply_stream_chunk(self, lead, first, values):
        if not self.streaming or lead != self.stream_lead_index or not len(values):
            return
        values = np.asarray(values, dtype=np.float32)
        end = int(first) + len(values)
        first = int(first)
        if self.stream_last_end is None:
            new_values = values
            new_times = np.arange(first, end, dtype=np.float64) / 500.0
        else:
            if end <= self.stream_last_end:
                return
            if first > self.stream_last_end:
                gap = min(self.stream_history_limit, first - self.stream_last_end)
                gap_start = first - gap
                self.stream_times = np.concatenate((self.stream_times,
                    np.arange(gap_start, first, dtype=np.float64) / 500.0))
                self.stream_values = np.concatenate((self.stream_values,
                    np.full(gap, np.nan, dtype=np.float32)))
            offset = max(0, self.stream_last_end - first)
            new_values = values[offset:]
            new_times = np.arange(first + offset, end, dtype=np.float64) / 500.0
        if len(new_values):
            self.stream_values = np.concatenate((self.stream_values, new_values))
            self.stream_times = np.concatenate((self.stream_times, new_times))
        if len(self.stream_values) > self.stream_history_limit:
            self.stream_values = self.stream_values[-self.stream_history_limit:]
            self.stream_times = self.stream_times[-self.stream_history_limit:]
        self.stream_last_end = end
        self.stream_ready = end >= 5000
        self.caption["text"] = (f"{self.stream_params['category']} · {self.stream_params['bpm']} bpm · "
                                f"连续 {end / 500.0:.1f} s")
        self.wave_line.set_data(self.stream_times, self.stream_values)
        if self.stream_auto_view:
            finite = self.stream_values[np.isfinite(self.stream_values)]
            if finite.size:
                margin = max(0.1, float(np.ptp(finite)) * 0.08)
                self.axes.set_ylim(float(np.min(finite)) - margin, float(np.max(finite)) + margin)
            left = float(self.stream_times[0]) if len(self.stream_times) else 0.0
            self.axes.set_xlim(left, max(10.0, end / 500.0))
            self.stream_first_chunk = False
        self.canvas.draw_idle()
        if not self.busy:
            self.progress.configure(mode="determinate")
            self.progress["value"] = min(100.0, end / 50.0)
            self.set_busy(False)

    def reset_plot_view(self):
        self.stream_auto_view = True
        self.axes.relim()
        self.axes.autoscale_view()
        if len(self.stream_times):
            self.axes.set_xlim(float(self.stream_times[0]), max(10.0, float(self.stream_times[-1])))
        else:
            self.axes.set_xlim(0, 10)
        self.canvas.draw_idle()

    def activate_pan(self):
        self.stream_auto_view = False
        self.nav_toolbar.pan()

    def activate_zoom(self):
        self.stream_auto_view = False
        self.nav_toolbar.zoom()

    def zoom_with_wheel(self, event):
        if event.inaxes is not self.axes or event.xdata is None or event.ydata is None:
            return
        factor = 0.80 if event.button == "up" else 1.25
        x0, x1 = self.axes.get_xlim()
        y0, y1 = self.axes.get_ylim()
        x = event.xdata
        y = event.ydata
        self.stream_auto_view = False
        key = (getattr(event, "key", None) or "").lower()
        if "control" not in key and "ctrl" not in key:
            self.axes.set_xlim(x - (x - x0) * factor, x + (x1 - x) * factor)
        if "shift" not in key:
            self.axes.set_ylim(y - (y - y0) * factor, y + (y1 - y) * factor)
        self.canvas.draw_idle()

    def show_selected_sample(self):
        if self.busy:
            return
        index = self.sample_lookup.get(self.sample_choice.get())
        if index is None:
            messagebox.showinfo("样本", "请先选择目标心电。")
            return
        self.index = index
        self.stream_values = np.empty(0, dtype=np.float32)
        self.stream_times = np.empty(0, dtype=np.float64)
        self.stream_last_end = None
        self.generated = None
        self.generated_reusable = False
        self.imported = None
        self.display_source = "builtin"
        self.draw()
        self.result.configure(text="—", style="Neutral.Result.TLabel")
        if not self.link:
            self.status.set("目标心电已在电脑显示；连接开发板后再次点击可同步到 LCD。")
            self.set_busy(False)
            return
        link = self.link
        lead = self.leads.index(self.lead.get())
        q = canonical_int8(self.samples["ecg"][index], self.manifest)
        def task():
            if link.identity.get("lcd_extension") in SUPPORTED_EXTENSIONS:
                link.display_lead(lead)
            result = link.predict(self.samples["raw_mv"][index], q, int(self.samples["ecg_id"][index]),
                                  preprocess_only=True, progress=self.on_progress)
            self.queue.put(("sample_displayed", result))
        self.launch("upload", task)

    def import_waveform(self):
        if self.busy or self.streaming:
            return
        selected = filedialog.askopenfilename(
            title="导入十二导联心电 CSV",
            filetypes=(("CSV 文件", "*.csv"), ("所有文件", "*.*")),
        )
        if not selected:
            return
        try:
            raw = load_waveform_csv(selected, self.leads)
        except (OSError, ValueError) as error:
            messagebox.showerror("导入失败", str(error))
            return
        self.generated = None
        self.generated_reusable = False
        self.imported = (raw, Path(selected).name)
        self.display_source = "imported"
        self.stream_values = np.empty(0, dtype=np.float32)
        self.stream_times = np.empty(0, dtype=np.float64)
        self.stream_last_end = None
        self.draw()
        self.result.configure(text="—", style="Neutral.Result.TLabel")
        self.operation.set("文件已导入")
        self.progress["value"] = 0
        self.status.set(f"已导入：{selected}")
        self.set_busy(False)

    def _read_generation_parameters(self):
        try:
            result = dict(category=self.category.get(), bpm=int(self.bpm.get()),
                          noise=int(self.noise.get()), seed=int(self.seed.get()))
        except ValueError as error:
            raise ValueError("心率、噪声和随机种子必须是整数。") from error
        if not 30 <= result["bpm"] <= 220:
            raise ValueError("心率范围为 30–220 bpm。")
        if not 0 <= result["noise"] <= 1000:
            raise ValueError("噪声范围为 0–1000‰。")
        if not 0 <= result["seed"] <= 0xFFFFFFFF:
            raise ValueError("随机种子范围为 0–4294967295。")
        return result

    def generate_waveform(self):
        if self.busy or not self.link:
            return
        if self.link.identity.get("lcd_extension") != STANDARD_EXTENSION:
            messagebox.showerror("固件版本", "当前固件不支持板内心电生成。")
            return
        try:
            params = self._read_generation_parameters()
        except ValueError as error:
            messagebox.showerror("参数", str(error))
            return
        link = self.link
        lead = self.leads.index(self.lead.get())
        def task():
            link.display_lead(lead)
            # Generate one complete classifier-sized record, read the exact
            # 12-lead record back, cache it on the PC, then stop.  The next
            # classification reuses this same board record and CRC.
            raw, sample_id = link.generate(self.labels.index(params["category"]), params["bpm"],
                                           params["noise"], params["seed"], self.on_progress)
            self.queue.put(("generated", (raw, params, sample_id)))
        self.launch("generation", task)

    def start_stream_reader(self):
        self.stream_stop_event.clear()
        link = self.link
        def reader():
            while not self.stream_stop_event.wait(0.12):
                if self.closed or not self.streaming or self.link is not link:
                    return
                lead = self.stream_lead_index
                try:
                    first, values = link.read_stream(lead)
                    self.queue.put(("stream_chunk", (lead, first, values)))
                except Exception as error:
                    if not self.stream_stop_event.is_set():
                        self.queue.put(("stream_error", str(error)))
                    return
                self.stream_stop_event.wait(0.30)
        self.stream_thread = threading.Thread(target=reader, daemon=True)
        self.stream_thread.start()

    def classify_current(self):
        if self.busy or not self.link:
            return
        link = self.link
        lead = self.leads.index(self.lead.get())
        if self.streaming:
            if not self.stream_ready:
                return
            params = dict(self.stream_params)
            expected_target = params["category"]
            # The preview reader and classification share one UART. Pause the
            # preview requests while taking the 12-lead snapshot and running
            # NPU inference, but keep the board-side generator running.
            self.stream_preview_paused = True
            self.stream_stop_event.set()
            def stream_task():
                if self.stream_thread and self.stream_thread.is_alive():
                    self.stream_thread.join(timeout=12.0)
                    if self.stream_thread.is_alive():
                        raise TimeoutError('预览读取尚未结束，生成仍保持运行，请再试一次。')
                link.display_lead(lead)
                raw, sample_id = link.snapshot_stream(self.on_progress)
                result = link.predict(raw, None, sample_id, readback=True,
                                      progress=self.on_progress, reuse_generated=True)
                result.update(generator=params, mode="physical_serial", target_is_synthetic_preset=True,
                              generator_profile=link.identity.get("generator_profile"),
                              preset_matches_prediction=result["predicted_labels"] == [params["category"]])
                self.queue.put(("classified", (result, raw, params, sample_id,
                                                "generated", expected_target)))
            self.launch("inference", stream_task)
            return
        source = self._current_source()
        try:
            raw = self._current_raw().copy()
        except ValueError as error:
            messagebox.showerror("无法分类", str(error))
            return
        if source == "generated":
            sample_id = int(self.generated[2])
            expected_q = None
            params = dict(self.generated[1])
            reuse = self.generated_reusable
            expected_target = params["category"]
        elif source == "imported":
            raw_crc = zlib.crc32(raw.astype("<f4", copy=False).tobytes())
            sample_id = 0xE0000000 | (raw_crc & 0x0FFFFFFF)
            expected_q = None
            params = None
            reuse = False
            expected_target = None
        else:
            sample_id = int(self.samples["ecg_id"][self.index])
            expected_q = canonical_int8(self.samples["ecg"][self.index], self.manifest)
            params = None
            reuse = False
            expected_target = self._target_label()
        def task():
            if link.identity.get("lcd_extension") in SUPPORTED_EXTENSIONS:
                link.display_lead(lead)
            result = link.predict(raw, expected_q, sample_id, readback=True,
                                  progress=self.on_progress, reuse_generated=reuse)
            if params:
                result.update(generator=params, mode="physical_serial", target_is_synthetic_preset=True,
                              generator_profile=link.identity.get("generator_profile"),
                              preset_matches_prediction=result["predicted_labels"] == [params["category"]])
            elif source == "builtin":
                result = annotate(result, self.manifest, self.samples, self.index, "physical_serial")
            else:
                result.update(mode="physical_serial", input_source="imported_csv",
                              target_is_known=False)
            self.queue.put(("classified", (result, None, None, None, source, expected_target)))
        self.generated_reusable = False
        self.launch("inference", task)

    def change_lead(self):
        if self.busy:
            return
        if self.streaming:
            self.stream_lead_index = self.leads.index(self.lead.get())
            self.stream_values = np.empty(0, dtype=np.float32)
            self.stream_times = np.empty(0, dtype=np.float64)
            self.stream_last_end = None
            self.stream_first_chunk = True
            self.stream_auto_view = True
            self.wave_line.set_data([], [])
            self.axes.set_title(self.lead.get())
            self.canvas.draw_idle()
        else:
            self.draw()
        if self.link and self.link.identity.get("lcd_extension") in SUPPORTED_EXTENSIONS:
            lead = self.leads.index(self.lead.get())
            def task():
                self.link.display_lead(lead)
                self.queue.put(("lead_done", None))
            self.launch("lead", task)

    def _write_csv(self, path, raw):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream)
            writer.writerow(["time_s", *self.leads])
            for i in range(5000):
                writer.writerow([f"{i / 500.0:.3f}", *[f"{float(raw[j, i]):.6f}" for j in range(12)]])
        return path

    def _auto_export_generated(self):
        raw, params, _sample_id = self.generated
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        filename = f"ECG_{params['category']}_{params['bpm']}bpm_seed{params['seed']}_{stamp}.csv"
        self.last_csv_path = self._write_csv(self.package / "Exports" / filename, raw)
        return self.last_csv_path

    def save_current_csv(self):
        if self.streaming:
            messagebox.showinfo("保存", "连续生成时请先停止生成或完成一次分类，再保存完整十二导联数据。")
            return
        if self.last_csv_path:
            default = self.last_csv_path.name
        elif self.imported:
            default = f"{Path(self.imported[1]).stem}_copy.csv"
        else:
            default = f"ECG_{self._target_label()}_{datetime.now():%Y%m%d_%H%M%S}.csv"
        selected = filedialog.asksaveasfilename(title="保存当前十二导联心电", defaultextension=".csv",
                                                initialfile=default,
                                                filetypes=(("CSV 文件", "*.csv"), ("所有文件", "*.*")))
        if selected:
            try:
                raw = self._current_raw()
            except ValueError as error:
                messagebox.showerror("无法保存", str(error))
                return
            path = self._write_csv(selected, raw)
            self.status.set(f"当前波形已保存：{path}")

    def show_log_path(self):
        messagebox.showinfo("日志位置", str(self.log.save()))

    def on_progress(self, phase, fraction):
        self.queue.put(("progress", (phase, fraction)))

    def finish(self):
        self.phase = "idle"
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.set_busy(False)

    def poll(self):
        if self.closed:
            return
        while not self.queue.empty():
            kind, value = self.queue.get()
            if kind == "connected":
                self.link = value
                self.log.data["identity"] = value.identity
                self.log.save()
                self.connect["text"] = "断开"
                extension = value.identity.get("lcd_extension")
                self.device_state["text"] = "已连接"
                self.device_state.configure(style="Connected.Card.TLabel")
                self.finish()
                self.operation.set("就绪")
                self.status.set("连接成功。AI+伊藤生成、LCD 和 NPU 分类均已就绪。" if extension == STANDARD_EXTENSION
                                else "连接成功，但不是 AI+伊藤生成固件；原样本分类可用，生成按钮已禁用。")
            elif kind == "lead_done":
                self.finish()
                self.operation.set("已切换")
                self.status.set("电脑与 LCD 显示导联已切换。")
            elif kind == "progress":
                phase, fraction = value
                if phase != self.phase:
                    self.phase = phase
                    self.phase_start = time.monotonic()
                self.fraction = fraction
                self.progress.stop()
                if fraction is None:
                    self.progress.configure(mode="indeterminate")
                    self.progress.start(15)
                else:
                    self.progress.configure(mode="determinate")
                    self.progress["value"] = 100 * fraction
            elif kind == "stream_started":
                params, sample_id, lead = value
                self.streaming = True
                self.stream_ready = False
                self.stream_params = dict(params)
                self.stream_sample_id = sample_id
                self.stream_lead_index = lead
                self.stream_values = np.empty(0, dtype=np.float32)
                self.stream_times = np.empty(0, dtype=np.float64)
                self.stream_last_end = None
                self.stream_first_chunk = True
                self.stream_auto_view = True
                self.generated = None
                self.generated_reusable = False
                self.imported = None
                self.display_source = "generated"
                self.generate_button["text"] = "停止生成"
                self.wave_line.set_data([], [])
                self.caption["text"] = f"{params['category']} · {params['bpm']} bpm · 连续 0.0 s"
                self.result.configure(text="—", style="Neutral.Result.TLabel")
                self.finish()
                self.progress["value"] = 0
                self.operation.set("正在生成")
                self.start_stream_reader()
            elif kind == "stream_chunk":
                lead, first, values = value
                self.apply_stream_chunk(lead, first, values)
            elif kind == "stream_stopped":
                raw, params, sample_id = value
                self.streaming = False
                self.stream_preview_paused = False
                self.stream_ready = False
                self.generate_button["text"] = "开始生成"
                if raw is not None:
                    self.generated = (raw, params, sample_id)
                    self.generated_reusable = False
                    self.imported = None
                    self.display_source = "generated"
                    path = self._auto_export_generated()
                    self.log.data.setdefault("generated", []).append(
                        dict(parameters=params, continuous=True, raw_crc_verified=True,
                             baseline_locked=True, post_generation_filter=False, csv=str(path)))
                    self.log.save()
                else:
                    self.generated = None
                    self.caption["text"] += " · 快照失败"
                self.finish()
                self.progress["value"] = 100 if raw is not None else 0
                self.operation.set("已停止")
            elif kind == "stream_error":
                self.stream_stop_event.set()
                self.streaming = False
                self.stream_ready = False
                self.generate_button["text"] = "开始生成"
                self.log.data["errors"].append(dict(phase="stream", message=value))
                self.log.save()
                self.finish()
                self.operation.set("通信中断")
                if self.generated is not None:
                    self.draw()
                else:
                    self.caption["text"] += " · 通信中断"
            elif kind == "generated":
                raw, params, sample_id = value
                self.generated = (raw, params, sample_id)
                self.generated_reusable = True
                self.imported = None
                self.display_source = "generated"
                self.draw()
                path = self._auto_export_generated()
                self.log.data.setdefault("generated", []).append(
                    dict(parameters=params, raw_crc_verified=True, baseline_locked=True,
                         post_generation_filter=False,
                         generator_backend="conditional_vae_morphology_plus_ito_phase",
                         csv=str(path)))
                self.log.save()
                self.finish()
                self.progress["value"] = 100
                self.result.configure(text="—", style="Neutral.Result.TLabel")
                self.operation.set("生成完成")
                self.status.set(f"波形已同步 LCD 并保存到：{path}")
            elif kind == "sample_displayed":
                self.finish()
                self.progress["value"] = 100
                verified = bool(value["quantized_values_identical"] and value["quantized_crc_matches"])
                self.result.configure(text="—", style="Neutral.Result.TLabel")
                self.operation.set("显示完成")
                self.status.set(f"电脑与 LCD 已显示所选样本；板端预处理 {value['preprocessing_ms']} ms。")
            elif kind == "classified":
                value, snapshot_raw, snapshot_params, snapshot_id, source, expected_target = value
                if snapshot_raw is not None:
                    self.generated = (snapshot_raw, snapshot_params, snapshot_id)
                    self.generated_reusable = False
                    self.imported = None
                    self.display_source = "generated"
                    # Classification uses a 10 s snapshot but the visible
                    # continuous history must not collapse back to 10 s.
                    self.canvas.draw_idle()
                    path = self._auto_export_generated()
                    value["csv"] = str(path)
                value["input_source"] = source
                value["comparison_target"] = expected_target
                self.log.data["results"].append(value)
                self.log.save()
                self.finish()
                self.progress["value"] = 100
                predicted = value["predicted_labels"][0] if value["predicted_labels"] else "无"
                summary, correct = classification_summary(source, expected_target, predicted)
                self.result.configure(text=summary,
                                      style=("Neutral.Result.TLabel" if correct is None else
                                             "Consistent.Result.TLabel" if correct else
                                             "Mismatch.Result.TLabel"))
                self.operation.set("分类完成")
                if self.stream_preview_paused:
                    self.stream_preview_paused = False
                    if self.streaming:
                        self.start_stream_reader()
                self.status.set(f"板端预处理 {value['preprocessing_ms']} ms；NPU 流程 {value['inference_ms']} ms；完整 CRC 已核对。")
            elif kind == "error":
                failed_phase = self.phase
                # A failed stop/snapshot must not leave the controls in a false
                # "still streaming" state after the reader has already exited.
                if self.streaming and self.stream_stop_event.is_set() and not self.stream_preview_paused:
                    self.streaming = False
                    self.stream_ready = False
                    self.generate_button["text"] = "开始生成"
                self.log.data["errors"].append(dict(phase=self.phase, message=value))
                self.log.save()
                self.finish()
                if failed_phase == "inference":
                    self.result.configure(text="分类失败", style="Mismatch.Result.TLabel")
                    self.operation.set("分类失败")
                    if self.stream_preview_paused:
                        self.stream_preview_paused = False
                        if self.streaming:
                            self.start_stream_reader()
                elif failed_phase in ("generation", "wave_readback"):
                    if self.stream_preview_paused and self.streaming:
                        self.stream_preview_paused = False
                        self.operation.set("正在生成")
                        self.start_stream_reader()
                    else:
                        self.operation.set("生成中断")
                else:
                    self.operation.set("操作失败")
                self.status.set(value + "；错误已写入日志。")
        if self.busy:
            elapsed = time.monotonic() - self.phase_start
            progress = "等待完成" if self.fraction is None else f"{100 * self.fraction:.1f}%"
            self.status.set(f"{PHASES.get(self.phase, self.phase)} · {progress} · {elapsed:.1f} 秒")
        self.root.after(50, self.poll)

    def close(self):
        self.closed = True
        self.stream_stop_event.set()
        if self.link:
            if self.streaming:
                try:
                    self.link.stop_stream()
                except Exception:
                    pass
            self.link.transport.close()
        if self.log.data["identity"] or self.log.data["results"] or self.log.data["errors"]:
            self.log.save()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ui-check", action="store_true")
    args = parser.parse_args()
    app = App(hidden=args.ui_check)
    if args.ui_check:
        app.root.update()
        summary, correct = classification_summary("generated", "STTC", "NORM")
        assert summary == "生成波形 · 目标 STTC · 预测 NORM · 不一致" and not correct
        summary, correct = classification_summary("imported", None, "MI")
        assert summary == "导入文件 · 预测 MI" and correct is None
        app.display_source = "generated"
        for label in app.labels:
            app.generated = (app.samples["raw_mv"][0], dict(category=label, bpm=75, seed=1234, noise=120),
                             0xF0000000 + app.labels.index(label))
            app.draw()
            assert app._target_label() == label
        x_width_before = app.axes.get_xlim()[1] - app.axes.get_xlim()[0]
        wheel_event = type("WheelEvent", (), {"inaxes": app.axes, "xdata": 5.0,
                                                "ydata": 0.0, "button": "up"})()
        app.zoom_with_wheel(wheel_event)
        assert app.axes.get_xlim()[1] - app.axes.get_xlim()[0] < x_width_before
        app.reset_plot_view()
        assert np.allclose(app.axes.get_xlim(), (0.0, 10.0))
        app.canvas.figure.savefig(app.package / "Evidence" / "waveform_layout_check_ai_ito.png")
        csv_path = app._write_csv(app.package / "Evidence" / "csv_export_smoke_ai_ito.csv",
                                  app.samples["raw_mv"][0])
        with csv_path.open("r", encoding="utf-8-sig") as stream:
            lines = stream.readlines()
        assert lines[0].strip() == "time_s,I,II,III,aVR,aVL,aVF,V1,V2,V3,V4,V5,V6"
        assert len(lines) == 5001
        imported = load_waveform_csv(csv_path, app.leads)
        assert imported.shape == (12, 5000)
        assert np.allclose(imported, app.samples["raw_mv"][0], atol=5e-7)
        app.close()
        print("PASS: cached 10 s generated record, free 2D zoom and 5000-row CSV")
    else:
        app.root.mainloop()


if __name__ == "__main__":
    main()
