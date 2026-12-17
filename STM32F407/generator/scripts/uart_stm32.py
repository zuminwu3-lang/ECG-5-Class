"""STM32 ECG generator, five-label classifier, and serial-debug GUI.

Open this file in VSCode and run it with the project virtual environment.
The window keeps one serial connection, switches between waveform generation
and classification, plots twelve leads, and shows effective Ito parameters.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import queue
from pathlib import Path
import re
import sys
import threading
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.generation import ECGGenerator, GeneratorConfig, LABEL_BITS, LEAD_NAMES, generate_ecg
from src.generation.profile import GeneratorProfile
from src.generation.optimization import (optimize, FrozenLocalClassifier, OptimizationCancelled,
                                          check_cancel)
from src.generation import SINGLE_LABELS as LABEL_CHOICES, parse_single_label as parse_label_mask
from src.generation import validate_single_label_mask
from src.generation.math_display import render_parameter_figure, render_compact_equations
from src.generation.serial_link import STM32GeneratorLink
from src.inference.serial_link import STM32Link, load_serial_manifest
from src.inference.classification import (select_class, target_class, classification_samples,
                                           ClassificationStats)
from src.signal_processing.filters import FilterConfig, preprocess_ecg

MANIFEST_PATH = ROOT / "outputs/distillation/distilled_export/serial_manifest.json"
def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_+-]", "_", text)


def score_prediction(predicted_mask: int, target_mask: int, classes: int = 5) -> tuple[list[bool], float, bool]:
    """Compare all independent labels and return per-label, label accuracy, exact match."""
    correct = [bool(predicted_mask & (1 << index)) == bool(target_mask & (1 << index))
               for index in range(classes)]
    return correct, sum(correct) / classes, predicted_mask == target_mask


class LoggingTransport:
    """Transparent serial wrapper that keeps the debug log readable."""

    def __init__(self, transport, emit):
        self.transport = transport
        self.emit = emit
        self.binary_rx_bytes = 0

    def write(self, payload: bytes) -> int:
        try:
            line = payload.decode("ascii").strip()
        except UnicodeDecodeError:
            line = f"<binary TX {len(payload)} bytes>"
        if line.startswith("$D,"):
            fields = line.split(",", 4)
            if len(fields) == 5:
                line = ",".join(fields[:4]) + ",<float values omitted>"
        self.emit("TX  " + line)
        return self.transport.write(payload)

    def readline(self, *args, **kwargs) -> bytes:
        payload = self.transport.readline(*args, **kwargs)
        if payload:
            try:
                text = payload.decode("ascii").strip()
            except UnicodeDecodeError:
                text = f"<binary line {len(payload)} bytes>"
            self.emit("RX  " + text)
        return payload

    def read(self, *args, **kwargs) -> bytes:
        payload = self.transport.read(*args, **kwargs)
        self.binary_rx_bytes += len(payload)
        return payload

    def take_binary_count(self) -> int:
        value = self.binary_rx_bytes
        self.binary_rx_bytes = 0
        return value

    def __getattr__(self, name):
        return getattr(self.transport, name)


def load_validation_samples(manifest: dict) -> dict[str, np.ndarray]:
    path = MANIFEST_PATH.parent / manifest["sample_file"]
    if file_sha256(path) != manifest["sample_sha256"]:
        raise ValueError("PTB-XL串口验证样本哈希不匹配。")
    with np.load(path, allow_pickle=False) as data:
        result = {name: data[name].copy() for name in data.files}
    count = int(manifest["sample_count"])
    if result["raw_mv"].shape != (count, 12, 1000) or result["ecg"].shape != (count, 12, 1000):
        raise ValueError("PTB-XL串口验证样本尺寸无效。")
    return result


def run_gui(args: argparse.Namespace) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    import matplotlib
    import serial
    import serial.tools.list_ports
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure

    matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False

    manifest = load_serial_manifest(MANIFEST_PATH)
    samples = classification_samples(load_validation_samples(manifest))
    filter_config = FilterConfig.from_mapping(manifest["preprocessing"])

    class App:
        def __init__(self) -> None:
            self.root = tk.Tk()
            self.root.title("STM32 心电分类与波形发生调试平台")
            self.root.geometry("1580x940")
            self.root.minsize(1240, 760)
            self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
            self.serial_lock = threading.Lock()
            self.raw_serial = None
            self.transport: LoggingTransport | None = None
            self.generator_link: STM32GeneratorLink | None = None
            self.classifier_link: STM32Link | None = None
            self.busy = False
            self.closing = False
            self.current_signal: np.ndarray | None = None
            self.current_signal_title = ""
            self.current_target_mask: int | None = None
            self.last_image: Path | None = None
            self.classification_stats = ClassificationStats()
            self.parameter_update_id = None
            self.optimizing = False
            self.optimization_cancel = threading.Event()
            self.optimization_result = None
            self.optimization_report_path = None
            self.local_classifier = None
            self.active_profiles = {}
            self.profile_path = ROOT / "outputs/generator/optimization/active_profiles.json"
            self.profile_load_error = None
            if self.profile_path.exists():
                try:
                    saved = json.loads(self.profile_path.read_text(encoding="utf-8"))
                    if saved.get("model_sha256") != manifest["model_sha256"] or saved.get("version") != 1:
                        raise ValueError("参数文件版本或模型不匹配")
                    self.active_profiles = {name: GeneratorProfile.from_dict(values)
                                            for name, values in saved["profiles"].items() if name in LABEL_CHOICES}
                except (ValueError, KeyError, TypeError) as error:
                    self.profile_load_error = str(error)

            self.port = tk.StringVar(value=args.port or "")
            self.connection = tk.StringVar(value="未连接")
            self.status = tk.StringVar(value="先关闭其他串口助手，然后选择COM口并连接。")
            self.generator_source = tk.StringVar(value="STM32串口")
            self.label = tk.StringVar(value=args.labels)
            self.heart_rate = tk.StringVar(value=str(args.heart_rate))
            self.duration = tk.StringVar(value=str(args.duration))
            self.seed = tk.StringVar(value=str(args.seed))
            self.noise = tk.StringVar(value=str(args.noise))
            self.class_source = tk.StringVar(value="当前发生波形")
            self.sample_index = tk.StringVar(value="0")
            self.manual_command = tk.StringVar(value="$P")
            self.judgement = tk.StringVar(value="分类判断：等待发送")
            self.parameter_status = tk.StringVar(value="")
            self.optimization_backend = tk.StringVar(value="电脑模型 FP32")
            self.optimization_rounds = tk.StringVar(value="8")
            self.optimization_status = tk.StringVar(value="未开始优化；每次仅搜索当前分类，复核通过后才能应用。")

            outer = ttk.Frame(self.root, padding=10)
            outer.pack(fill="both", expand=True)
            self.build_connection_bar(outer)
            panes = ttk.Panedwindow(outer, orient="horizontal")
            panes.pack(fill="both", expand=True, pady=(8, 0))
            left = ttk.Frame(panes, padding=(0, 0, 8, 0))
            right = ttk.Frame(panes, width=460)
            panes.add(left, weight=4)
            panes.add(right, weight=2)
            self.build_function_tabs(left)
            self.build_optimization_panel(left)
            self.build_plot(left)
            self.build_parameter_panel(right)
            self.build_serial_panel(right, scrolledtext)
            self.progress = ttk.Progressbar(outer, maximum=100)
            self.progress.pack(fill="x", pady=(8, 3))
            ttk.Label(outer, textvariable=self.status, wraplength=1500).pack(anchor="w")

            self.root.protocol("WM_DELETE_WINDOW", self.close)
            self.refresh_ports()
            if self.profile_load_error:
                self.status.set("优化参数未加载，使用默认值：" + self.profile_load_error)
            self.update_ito_parameters()
            # Do not preload a possibly multi-label database sample on the
            # single-class generator tab, or imply it came from the board.
            for name, axis in zip(LEAD_NAMES, self.axes.flat):
                axis.set_title(name, loc="left", fontsize=9)
                axis.grid(alpha=0.25)
            self.figure.suptitle("请选择一个类别，然后点击“生成并绘图”", fontsize=12)
            self.figure.tight_layout(rect=(0, 0, 1, 0.97))
            self.canvas.draw()
            for variable in (self.label, self.heart_rate, self.noise, self.seed, self.duration):
                variable.trace_add("write", self.schedule_parameter_update)
            self.root.after(50, self.poll)

        def build_connection_bar(self, parent) -> None:
            bar = ttk.LabelFrame(parent, text="串口连接", padding=8)
            bar.pack(fill="x")
            ttk.Label(bar, text="端口").pack(side="left")
            self.port_box = ttk.Combobox(bar, textvariable=self.port, width=12)
            self.port_box.pack(side="left", padx=6)
            self.refresh_button = ttk.Button(bar, text="刷新串口", command=self.refresh_ports)
            self.refresh_button.pack(side="left")
            self.connect_button = ttk.Button(bar, text="连接", command=self.toggle_connection)
            self.connect_button.pack(side="left", padx=8)
            ttk.Label(bar, text="115200-8-N-1").pack(side="left", padx=(4, 16))
            ttk.Label(bar, textvariable=self.connection, font=("Microsoft YaHei", 10, "bold")).pack(side="left")
            ttk.Label(bar, text="seed44 INT8 · [12,1000] · NORM/MI/STTC/CD/HYP").pack(side="right")

        def build_function_tabs(self, parent) -> None:
            self.notebook = ttk.Notebook(parent)
            self.notebook.pack(fill="x")
            generator_tab = ttk.Frame(self.notebook, padding=10)
            classifier_tab = ttk.Frame(self.notebook, padding=10)
            self.notebook.add(generator_tab, text="波形发生")
            self.notebook.add(classifier_tab, text="分类")

            ttk.Label(generator_tab, text="发生来源").grid(row=0, column=0, sticky="w")
            self.generator_source_box = ttk.Combobox(
                generator_tab, textvariable=self.generator_source,
                values=("STM32串口", "电脑本地模拟"), state="readonly", width=13,
            )
            self.generator_source_box.grid(row=0, column=1, padx=(5, 14), sticky="ew")
            ttk.Label(generator_tab, text="分类").grid(row=0, column=2, sticky="w")
            self.label_box = ttk.Combobox(generator_tab, textvariable=self.label, values=LABEL_CHOICES,
                                          state="readonly", width=12)
            self.label_box.grid(row=0, column=3, padx=(5, 14), sticky="ew")
            ttk.Label(generator_tab, text="心率/bpm").grid(row=0, column=4, sticky="w")
            self.bpm_box = ttk.Spinbox(generator_tab, from_=30, to=220, textvariable=self.heart_rate, width=8)
            self.bpm_box.grid(row=0, column=5, padx=5, sticky="ew")
            ttk.Label(generator_tab, text="时长/s").grid(row=1, column=0, pady=(8, 0), sticky="w")
            self.duration_box = ttk.Spinbox(generator_tab, from_=1, to=60, textvariable=self.duration, width=8)
            self.duration_box.grid(row=1, column=1, padx=(5, 14), pady=(8, 0), sticky="ew")
            ttk.Label(generator_tab, text="随机种子").grid(row=1, column=2, pady=(8, 0), sticky="w")
            self.seed_box = ttk.Entry(generator_tab, textvariable=self.seed, width=12)
            self.seed_box.grid(row=1, column=3, padx=(5, 14), pady=(8, 0), sticky="ew")
            ttk.Label(generator_tab, text="扩散强度").grid(row=1, column=4, pady=(8, 0), sticky="w")
            self.noise_box = ttk.Entry(generator_tab, textvariable=self.noise, width=8)
            self.noise_box.grid(row=1, column=5, padx=5, pady=(8, 0), sticky="ew")
            actions = ttk.Frame(generator_tab)
            actions.grid(row=0, column=6, rowspan=2, padx=(18, 0), sticky="ns")
            self.generate_button = ttk.Button(actions, text="生成并绘图", command=self.generate_waveform, width=16)
            self.generate_button.pack(fill="x", pady=(0, 6))
            self.save_button = ttk.Button(actions, text="另存图像", command=self.save_image, state="disabled", width=16)
            self.save_button.pack(fill="x")
            ttk.Label(generator_tab, text="选择目标后生成波形；分类结果由模型概率决定，不使用目标标签推断。",
                      foreground="#6B7280").grid(row=2, column=0, columnspan=7, sticky="w", pady=(8, 0))
            for column in (1, 3, 5):
                generator_tab.columnconfigure(column, weight=1)

            ttk.Label(classifier_tab, text="分类输入").grid(row=0, column=0, sticky="w")
            self.class_source_box = ttk.Combobox(
                classifier_tab, textvariable=self.class_source,
                values=("当前发生波形", "PTB-XL验证样本"), state="readonly", width=16,
            )
            self.class_source_box.grid(row=0, column=1, padx=(5, 14), sticky="ew")
            ttk.Label(classifier_tab, text="样本序号").grid(row=0, column=2, sticky="w")
            self.sample_box = ttk.Spinbox(
                classifier_tab, from_=0, to=len(samples["ecg_id"]) - 1,
                textvariable=self.sample_index, width=8,
            )
            self.sample_box.grid(row=0, column=3, padx=5, sticky="ew")
            self.preview_button = ttk.Button(classifier_tab, text="预览样本", command=self.preview_class_source)
            self.preview_button.grid(row=0, column=4, padx=8)
            self.classify_button = ttk.Button(classifier_tab, text="发送到STM32分类", command=self.classify, width=18)
            self.classify_button.grid(row=0, column=5, padx=(8, 0))
            self.result_table = ttk.Treeview(
                classifier_tab,
                columns=("target", "probability", "rank", "decision", "correct", "accuracy"),
                show="tree headings", height=5,
            )
            self.result_table.heading("#0", text="分类")
            self.result_table.column("#0", width=70)
            for column, title, width in (
                ("target", "目标", 70),
                ("probability", "芯片概率", 105),
                ("rank", "概率排名", 80),
                ("decision", "预测", 70),
                ("correct", "是否正确", 85),
                ("accuracy", "该类正确率", 135),
            ):
                self.result_table.heading(column, text=title)
                self.result_table.column(column, width=width, anchor="center")
            for name in manifest["labels"]:
                self.result_table.insert(
                    "", "end", iid=name, text=name,
                    values=("—", "—", "—", "—", "—", "—"),
                )
            self.result_table.tag_configure("correct", foreground="#167A3F")
            self.result_table.tag_configure("wrong", foreground="#B42318")
            self.result_table.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(8, 0))
            self.judgement_label = ttk.Label(
                classifier_tab, textvariable=self.judgement,
                font=("Microsoft YaHei", 10, "bold"), wraplength=820, justify="left",
            )
            self.judgement_label.grid(row=2, column=0, columnspan=6, sticky="w", pady=(6, 0))
            classifier_tab.bind("<Configure>", lambda event: self.judgement_label.configure(
                wraplength=max(400, event.width - 20)))
            ttk.Label(
                classifier_tab,
                text=("正确率按每次分类计数，发生波形与验证样本分开统计；原模型概率不要求合计为100%。"),
                foreground="#6B7280",
            ).grid(row=3, column=0, columnspan=6, sticky="w", pady=(3, 0))
            classifier_tab.columnconfigure(1, weight=1)

        def build_plot(self, parent) -> None:
            self.figure = Figure(figsize=(11.2, 6.1), dpi=100)
            self.axes = self.figure.subplots(6, 2, sharex=True)
            self.canvas = FigureCanvasTkAgg(self.figure, master=parent)
            self.canvas.get_tk_widget().pack(fill="both", expand=True, pady=(8, 0))

        def build_optimization_panel(self, parent) -> None:
            frame = ttk.LabelFrame(parent, text="自动优化", padding=7)
            frame.pack(fill="x", pady=(6, 0))
            self.optimize_backend_box = ttk.Combobox(frame, values=("电脑模型 FP32", "STM32模型 INT8"),
                                                      textvariable=self.optimization_backend, state="readonly", width=18)
            self.optimize_backend_box.grid(row=0, column=0, padx=(0, 8))
            ttk.Label(frame, text="轮数").grid(row=0, column=1)
            self.optimize_rounds_box = ttk.Spinbox(frame, from_=1, to=50, width=5, textvariable=self.optimization_rounds)
            self.optimize_rounds_box.grid(row=0, column=2, padx=5)
            self.optimize_button = ttk.Button(frame, text="开始优化", command=self.start_optimization)
            self.optimize_button.grid(row=0, column=3, padx=4)
            self.stop_optimize_button = ttk.Button(frame, text="停止", command=self.stop_optimization, state="disabled")
            self.stop_optimize_button.grid(row=0, column=4, padx=4)
            self.apply_optimize_button = ttk.Button(frame, text="应用参数", command=self.apply_optimization, state="disabled")
            self.apply_optimize_button.grid(row=0, column=5, padx=4)
            self.restore_profile_button = ttk.Button(frame, text="恢复默认", command=self.restore_profile)
            self.restore_profile_button.grid(row=0, column=6, padx=4)
            self.optimization_label = ttk.Label(frame, textvariable=self.optimization_status, wraplength=900, justify="left")
            self.optimization_label.grid(row=1, column=0, columnspan=7, sticky="w", pady=(5, 0))
            frame.bind("<Configure>", lambda event: self.optimization_label.configure(wraplength=max(400, event.width-15)))

        def build_parameter_panel(self, parent) -> None:
            frame = ttk.LabelFrame(parent, text="波形参数（Itô SDE）", padding=7)
            frame.pack(fill="both", expand=True)
            ttk.Label(frame, textvariable=self.parameter_status, wraplength=440).pack(fill="x")
            style = ttk.Style()
            style.configure("Parameter.Treeview", rowheight=18, font=("Microsoft YaHei", 9))
            self.basic_parameter_table = ttk.Treeview(frame, columns=("value",), show="tree headings",
                                                       height=12, style="Parameter.Treeview")
            self.basic_parameter_table.heading("#0", text="参数")
            self.basic_parameter_table.heading("value", text="取值")
            self.basic_parameter_table.column("#0", width=225, minwidth=150)
            self.basic_parameter_table.column("value", width=180, minwidth=130, anchor="e")
            self.basic_parameter_table.pack(fill="x", pady=(4, 4))
            def matrix_table(title, columns, rows):
                box = ttk.LabelFrame(frame, text=title, padding=3)
                box.pack(fill="x", pady=2)
                table = ttk.Treeview(box, columns=columns, show="tree headings", height=rows,
                                    style="Parameter.Treeview")
                table.column("#0", width=65, minwidth=55)
                table.heading("#0", text="参数")
                for column in columns:
                    table.heading(column, text=column)
                    table.column(column, width=54, minwidth=42, anchor="center")
                table.pack(fill="x")
                return table
            self.morphology_table = matrix_table("各波参数", ("P", "Q", "R", "S", "T", "ST"), 3)
            self.chest_table = matrix_table("胸导联系数", ("V1", "V2", "V3", "V4", "V5", "V6"), 1)
            equation_bar = ttk.Frame(frame)
            equation_bar.pack(fill="x", pady=(4, 0))
            ttk.Label(equation_bar, text="数学方程与优化目标").pack(side="left")
            ttk.Button(equation_bar, text="展开公式", command=self.open_full_equations).pack(side="right")
            viewport = ttk.Frame(frame)
            viewport.pack(fill="both", expand=True)
            viewport.rowconfigure(0, weight=1)
            viewport.columnconfigure(0, weight=1)
            self.parameter_scroll = tk.Canvas(viewport, width=450, height=135,
                                               background="white", highlightthickness=0)
            vertical = ttk.Scrollbar(viewport, orient="vertical", command=self.parameter_scroll.yview)
            horizontal = ttk.Scrollbar(viewport, orient="horizontal", command=self.parameter_scroll.xview)
            self.parameter_scroll.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
            self.parameter_scroll.grid(row=0, column=0, sticky="nsew")
            vertical.grid(row=0, column=1, sticky="ns")
            horizontal.grid(row=1, column=0, sticky="ew")
            self.parameter_figure = Figure(dpi=100)
            self.parameter_canvas = FigureCanvasTkAgg(self.parameter_figure, master=self.parameter_scroll)
            self.parameter_window = self.parameter_scroll.create_window(
                (0, 0), window=self.parameter_canvas.get_tk_widget(), anchor="nw")
            def scroll(event):
                if event.delta:
                    self.parameter_scroll.yview_scroll(-1 if event.delta > 0 else 1, "units")
                return "break"
            self.parameter_canvas.get_tk_widget().bind("<MouseWheel>", scroll)

        def schedule_parameter_update(self, *_args) -> None:
            if self.parameter_update_id is not None:
                self.root.after_cancel(self.parameter_update_id)
            self.parameter_status.set("参数正在编辑；下方公式待刷新……")
            self.parameter_update_id = self.root.after(250, lambda: self.update_ito_parameters(silent=True))

        def build_serial_panel(self, parent, scrolledtext) -> None:
            frame = ttk.LabelFrame(parent, text="串口调试", padding=7)
            frame.pack(fill="both", expand=True, pady=(8, 0))
            self.serial_log = scrolledtext.ScrolledText(
                frame, height=6, width=55, font=("Consolas", 9), wrap="word"
            )
            self.serial_log.pack(fill="both", expand=True)
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=(6, 0))
            self.command_entry = ttk.Entry(row, textvariable=self.manual_command)
            self.command_entry.pack(side="left", fill="x", expand=True)
            self.command_entry.bind("<Return>", lambda _: self.send_manual_command())
            self.command_button = ttk.Button(row, text="发送", command=self.send_manual_command)
            self.command_button.pack(side="left", padx=(6, 0))
            ttk.Button(row, text="清空", command=lambda: self.serial_log.delete("1.0", "end")).pack(side="left", padx=(6, 0))

        def emit_serial(self, message: str) -> None:
            self.messages.put(("serial", message))

        def append_serial(self, message: str) -> None:
            stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            self.serial_log.insert("end", f"[{stamp}] {message}\n")
            self.serial_log.see("end")

        def refresh_ports(self) -> None:
            ports = [item.device for item in serial.tools.list_ports.comports()]
            self.port_box["values"] = ports
            if not self.port.get() and ports:
                self.port.set(ports[0])
            if not ports:
                self.status.set("未检测到COM口，请检查USB转串口。")

        def toggle_connection(self) -> None:
            if self.raw_serial is not None:
                self.disconnect()
                return
            port = self.port.get().strip()
            if not port:
                messagebox.showerror("未选择串口", "请选择开发板对应的COM口。")
                return
            self.set_busy(True)
            self.status.set(f"正在连接 {port} 并核对固件……")

            def work() -> None:
                raw = None
                try:
                    raw = serial.Serial(port, 115200, timeout=0.2, write_timeout=3,
                                        bytesize=8, parity="N", stopbits=1)
                    time.sleep(0.25)
                    raw.reset_input_buffer()
                    transport = LoggingTransport(raw, self.emit_serial)
                    classifier = STM32Link(transport, manifest, classification=True)
                    hello = classifier.handshake()
                    if "ito_generate" not in hello.get("capabilities", []):
                        raise RuntimeError("固件缺少ito_generate能力。")
                    generator = STM32GeneratorLink(transport, profile_version=hello.get("generator", {}).get("profile_version", 0))
                    self.messages.put(("connected", (raw, transport, generator, classifier, hello)))
                except Exception as error:
                    if raw is not None:
                        raw.close()
                    self.messages.put(("error", f"连接失败：{error}"))

            threading.Thread(target=work, daemon=True).start()

        def disconnect(self) -> None:
            if self.raw_serial is not None:
                try:
                    self.raw_serial.close()
                except Exception:
                    pass
            self.raw_serial = None
            self.transport = None
            self.generator_link = None
            self.classifier_link = None
            self.connection.set("未连接")
            self.connect_button["text"] = "连接"
            self.append_serial("串口已断开")
            self.status.set("串口已断开。")
            self.set_busy(False)

        def generator_parameters(self) -> dict[str, object]:
            mask, label_text = parse_label_mask(self.label.get())
            try:
                bpm = int(self.heart_rate.get())
                duration = int(self.duration.get())
                seed = int(self.seed.get())
                noise = float(self.noise.get())
            except ValueError as error:
                raise ValueError("心率、时长、种子或扩散强度格式不正确。") from error
            if not 30 <= bpm <= 220:
                raise ValueError("心率必须在30～220 bpm。")
            if not 1 <= duration <= 60:
                raise ValueError("时长必须在1～60秒。")
            if not 0 <= seed <= 0xFFFFFFFF:
                raise ValueError("随机种子必须在0～4294967295。")
            if not 0 <= noise <= 1:
                raise ValueError("扩散强度必须在0～1。")
            # The board protocol transmits an integer number of permille.
            # Use that same value for local generation and the displayed model.
            noise = round(noise * 1000) / 1000.0
            return {"mask": mask, "label": label_text, "bpm": bpm,
                    "duration": duration, "seed": seed, "noise": noise,
                    "profile": self.active_profiles.get(label_text, GeneratorProfile())}

        def update_ito_parameters(self, silent: bool = False) -> None:
            if self.parameter_update_id is not None:
                self.root.after_cancel(self.parameter_update_id)
                self.parameter_update_id = None
            try:
                config = self.generator_parameters()
                model_config = GeneratorConfig(
                    heart_rate_bpm=float(config["bpm"]), label_mask=int(config["mask"]),
                    noise=float(config["noise"]), seed=int(config["seed"]),
                    profile=config["profile"],
                )
            except Exception as error:
                self.parameter_status.set(f"参数无效，下面保留上次公式：{error}")
                if not silent:
                    messagebox.showerror("参数错误", str(error))
                return
            model = ECGGenerator(model_config)
            rows = (("采样率  fₛ", "100 Hz"), ("积分步长  Δt", f"{model.dt:.4f} s"),
                    ("√Δt", f"{model.sqrt_dt:.4f} √s"), ("角速度  ω", f"{model.omega:.6f} rad/s"),
                    ("扩散控制量  q", f"{config['noise']:.4f}"),
                    ("σθ = 0.018q", f"{.018*config['noise']:.6f}"),
                    ("σB = 0.006q", f"{.006*config['noise']:.6f}"),
                    ("σG = σZ = 0.012q", f"{.012*config['noise']:.6f}"),
                    ("基线回归率  κB", "0.35 s⁻¹"), ("增益回归率  κG", "0.50 s⁻¹"),
                    ("呼吸项  R(t)", "0.025 sin(2π·0.25t)"), ("参数来源", "默认" if config['profile'].is_default else "已应用优化参数"))
            self.basic_parameter_table.delete(*self.basic_parameter_table.get_children())
            for name, value in rows:
                self.basic_parameter_table.insert("", "end", text=name, values=(value,))
            self.morphology_table.delete(*self.morphology_table.get_children())
            for name, values in (("系数 aᵢ", model.amplitude), ("宽度 bᵢ", model.width), ("相位 θᵢ", model.phase)):
                self.morphology_table.insert("", "end", text=name, values=tuple(f"{v:.3f}" for v in values))
            self.chest_table.delete(*self.chest_table.get_children())
            self.chest_table.insert("", "end", text="系数 cₖ", values=tuple(f"{v:.3f}" for v in model.chest))
            render_compact_equations(model_config, self.parameter_figure)
            width, height = (int(value) for value in self.parameter_figure.bbox.size)
            self.parameter_canvas.get_tk_widget().configure(width=width, height=height)
            self.parameter_scroll.itemconfigure(self.parameter_window, width=width, height=height)
            self.parameter_canvas.draw()
            self.parameter_scroll.configure(scrollregion=(0, 0, width, height))
            self.parameter_status.set(f"当前分类  {config['label']}　·　参数为当前生成配置，非芯片实时回读")

        def generate_waveform(self) -> None:
            if self.busy:
                return
            try:
                config = self.generator_parameters()
            except ValueError as error:
                messagebox.showerror("参数错误", str(error))
                return
            use_board = self.generator_source.get() == "STM32串口"
            if use_board and self.generator_link is None:
                messagebox.showerror("尚未连接", "请先连接STM32，或选择电脑本地模拟。")
                return
            self.update_ito_parameters()
            self.progress["value"] = 0
            self.status.set("正在从STM32接收二进制波形……" if use_board else "正在生成本地参考波形……")
            self.set_busy(True)

            def work() -> None:
                try:
                    if use_board:
                        with self.serial_lock:
                            assert self.generator_link is not None and self.transport is not None
                            self.transport.take_binary_count()
                            signal = self.generator_link.generate(
                                int(config["mask"]), heart_rate_bpm=int(config["bpm"]),
                                duration_s=int(config["duration"]), seed=int(config["seed"]),
                                noise=float(config["noise"]),
                                profile=config["profile"],
                                progress=lambda value: self.messages.put(("progress", value)),
                            )
                            binary_count = self.transport.take_binary_count()
                        self.emit_serial(f"RX  <waveform binary {binary_count} bytes, {signal.shape[1]} samples>")
                        source = "STM32"
                    else:
                        signal = generate_ecg(
                            duration_s=int(config["duration"]), label_mask=int(config["mask"]),
                            heart_rate_bpm=int(config["bpm"]), seed=int(config["seed"]),
                            noise=float(config["noise"]),
                            profile=config["profile"],
                        )
                        self.messages.put(("progress", 1.0))
                        source = "电脑本地"
                    self.messages.put(("generated", (signal, config, source)))
                except Exception as error:
                    self.messages.put(("error", f"波形发生失败：{error}"))

            threading.Thread(target=work, daemon=True).start()

        def open_full_equations(self) -> None:
            try:
                c = self.generator_parameters()
            except ValueError as error:
                messagebox.showerror("参数错误", str(error))
                return
            window = tk.Toplevel(self.root)
            window.title("数学方程与参数说明")
            window.geometry("700x760")
            viewport = tk.Canvas(window, background="white")
            bar = ttk.Scrollbar(window, orient="vertical", command=viewport.yview)
            bar.pack(side="right", fill="y")
            viewport.pack(fill="both", expand=True)
            viewport.configure(yscrollcommand=bar.set)
            figure = render_parameter_figure(GeneratorConfig(label_mask=c["mask"], heart_rate_bpm=c["bpm"],
                noise=c["noise"], seed=c["seed"], profile=c["profile"]))
            canvas = FigureCanvasTkAgg(figure, master=viewport)
            width, height = map(int, figure.bbox.size)
            viewport.create_window(0, 0, window=canvas.get_tk_widget(), anchor="nw", width=width, height=height)
            viewport.configure(scrollregion=(0, 0, width, height))
            canvas.draw()
            canvas.get_tk_widget().bind("<MouseWheel>", lambda e: viewport.yview_scroll(-1 if e.delta > 0 else 1, "units"))
            window.math_canvas = canvas

        def start_optimization(self) -> None:
            if self.busy:
                return
            try:
                config = self.generator_parameters()
                rounds = int(self.optimization_rounds.get())
                if not 1 <= rounds <= 50:
                    raise ValueError("优化轮数必须在1～50。")
                if config["duration"] != 10:
                    raise ValueError("优化使用10秒波形，请将时长设为10秒。")
            except ValueError as error:
                messagebox.showerror("优化参数错误", str(error))
                return
            backend = self.optimization_backend.get()
            if backend == "STM32模型 INT8" and self.classifier_link is None:
                messagebox.showerror("未连接", "请连接STM32，或选择电脑模型 FP32。")
                return
            self.optimization_result = None
            self.optimization_cancel.clear()
            self.optimizing = True
            self.set_busy(True)
            self.progress["value"] = 0
            self.optimization_status.set(f"{config['label']} · {backend}：正在初始化；芯片模式每轮需多次串口推理，可能耗时数分钟。")

            def work():
                try:
                    if backend == "电脑模型 FP32":
                        if self.local_classifier is None:
                            self.local_classifier = FrozenLocalClassifier(ROOT)
                        infer = self.local_classifier
                        model_hash = infer.model_sha256
                    else:
                        model_hash = manifest["model_sha256"]
                        def infer(signal):
                            check_cancel(self.optimization_cancel)
                            prepared = preprocess_ecg(signal.T, 100, config=filter_config).T
                            with self.serial_lock:
                                return self.classifier_link.predict(prepared,
                                    progress=lambda _: check_cancel(self.optimization_cancel))["probabilities"]
                    result = optimize(GeneratorConfig(label_mask=config["mask"], heart_rate_bpm=config["bpm"],
                        seed=config["seed"], noise=config["noise"], profile=config["profile"]), infer,
                        rounds=rounds, cancel=self.optimization_cancel,
                        progress=lambda item: self.messages.put(("optimization_progress", item)),
                        backend=backend, model_sha256=model_hash)
                    check_cancel(self.optimization_cancel)
                    directory = ROOT / "outputs/generator/optimization"
                    directory.mkdir(parents=True, exist_ok=True)
                    path = directory / f"{datetime.now():%Y%m%d_%H%M%S_%f}_{config['label']}.json"
                    path.write_text(json.dumps(result.report, ensure_ascii=False, indent=2), encoding="utf-8")
                    self.messages.put(("optimization_done", (result, path)))
                except OptimizationCancelled as error:
                    self.messages.put(("optimization_stopped", str(error)))
                except Exception as error:
                    self.messages.put(("optimization_error", str(error)))
            threading.Thread(target=work, daemon=True).start()

        def stop_optimization(self) -> None:
            self.optimization_cancel.set()
            self.stop_optimize_button["state"] = "disabled"
            self.optimization_status.set("正在安全停止；当前串口请求结束后退出，不应用候选参数。")

        def save_profile_state(self) -> None:
            self.profile_path.parent.mkdir(parents=True, exist_ok=True)
            if self.profile_path.exists():
                import shutil
                shutil.copy2(self.profile_path, self.profile_path.with_name(f"profiles_backup_{datetime.now():%Y%m%d_%H%M%S_%f}.json"))
            state = {"version": 1, "model_sha256": manifest["model_sha256"],
                     "profiles": {key: profile.to_dict() for key, profile in self.active_profiles.items()},
                     "last_optimization_report": str(self.optimization_report_path or "")}
            temporary = self.profile_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.profile_path)

        def apply_optimization(self) -> None:
            if self.busy or self.optimization_result is None:
                return
            result = self.optimization_result
            if not result.report["accepted"]:
                messagebox.showinfo("保持原参数", "候选参数未通过复核，不能应用。")
                return
            mask, label = parse_label_mask(self.label.get())
            if mask != result.report["label_mask"]:
                messagebox.showinfo("分类不同", "请切换回本次优化对应的分类再应用。")
                return
            previous = self.active_profiles.copy()
            self.active_profiles[label] = result.profile
            try:
                self.save_profile_state()
            except OSError as error:
                self.active_profiles = previous
                messagebox.showerror("保存失败", str(error))
                return
            if result.report["backend"] == "电脑模型 FP32":
                self.generator_source.set("电脑本地模拟")
            self.update_ito_parameters()
            self.optimization_status.set(f"{label} 参数已应用并保存；对{result.report['backend']}通过小规模复核。电脑模型结果不等于芯片结果，未烧录固件。")
            self.status.set("新参数将在下次生成时使用，当前图中的既有波形未被改写。")

        def restore_profile(self) -> None:
            if self.busy:
                return
            _, label = parse_label_mask(self.label.get())
            previous = self.active_profiles.copy()
            self.active_profiles.pop(label, None)
            try:
                self.save_profile_state()
            except OSError as error:
                self.active_profiles = previous
                messagebox.showerror("保存失败", str(error))
                return
            self.optimization_result = None
            self.set_busy(False)
            self.update_ito_parameters()
            self.optimization_status.set(f"{label} 已恢复默认参数；旧优化报告和参数备份仍保留。")

        def save_generated(self, signal: np.ndarray, config: dict, source: str) -> tuple[Path, Path]:
            directory = ROOT / "outputs/generator/integrated_gui"
            directory.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            base = directory / f"{stamp}_{safe_name(str(config['label']))}"
            npz_path, png_path = base.with_suffix(".npz"), base.with_suffix(".png")
            np.savez_compressed(
                npz_path, ecg_mv=signal, sampling_rate_hz=100,
                lead_names=np.asarray(LEAD_NAMES), label_mask=int(config["mask"]),
                label_text=str(config["label"]), heart_rate_bpm=int(config["bpm"]),
                seed=int(config["seed"]), noise=float(config["noise"]), source=source,
                profile_values=np.asarray(config["profile"].values),
            )
            return npz_path, png_path

        def draw_signal(self, signal: np.ndarray, title: str) -> None:
            time_s = np.arange(signal.shape[1], dtype=np.float32) / 100.0
            for name, axis, values in zip(LEAD_NAMES, self.axes.flat, signal):
                axis.clear()
                axis.plot(time_s, values, color="#176B87", linewidth=0.8)
                axis.set_title(name, loc="left", fontsize=9)
                axis.set_ylabel("mV", fontsize=8)
                axis.grid(alpha=0.25)
            self.axes[-1, 0].set_xlabel("时间 / 秒")
            self.axes[-1, 1].set_xlabel("时间 / 秒")
            self.figure.suptitle(title, fontsize=12)
            self.figure.tight_layout(rect=(0, 0, 1, 0.97))
            self.canvas.draw()

        def preview_class_source(self) -> None:
            if self.class_source.get() == "当前发生波形":
                if self.current_signal is None:
                    messagebox.showinfo("没有波形", "请先在“波形发生”页生成一条波形。")
                    return
                self.draw_signal(self.current_signal, self.current_signal_title)
                if self.current_target_mask is not None:
                    self.show_target(self.current_target_mask)
                return
            try:
                self.show_validation_sample(int(self.sample_index.get()))
            except ValueError as error:
                messagebox.showerror("样本序号错误", str(error))

        def show_validation_sample(self, index: int) -> None:
            if not 0 <= index < len(samples["ecg_id"]):
                raise ValueError(f"样本序号必须为0～{len(samples['ecg_id']) - 1}。")
            labels = [name for name, hit in zip(manifest["labels"], samples["targets"][index]) if hit]
            truth = "+".join(labels) if labels else "五类标签均未标注"
            title = f"PTB-XL ecg_id={int(samples['ecg_id'][index])} · truth={truth}"
            self.draw_signal(samples["raw_mv"][index], title)
            target_mask = sum((1 << label_index) for label_index, hit in enumerate(samples["targets"][index]) if hit)
            self.show_target(target_mask)
            self.status.set(f"已预览验证样本 {index}，真实标签：{truth}。")

        def show_target(self, target_mask: int) -> None:
            target_class(target_mask)
            for index, name in enumerate(manifest["labels"]):
                self.result_table.item(name, values=("目标" if target_mask & (1 << index) else "—",
                                                    "—", "—", "—", "—", "—"), tags=())
            target_labels = [name for index, name in enumerate(manifest["labels"])
                             if target_mask & (1 << index)]
            self.judgement.set("分类判断：目标=" + ("+".join(target_labels) if target_labels else "无阳性标签"))

        def classification_input(self) -> tuple[np.ndarray, str, int]:
            if self.class_source.get() == "PTB-XL验证样本":
                try:
                    index = int(self.sample_index.get())
                except ValueError as error:
                    raise ValueError("样本序号必须是整数。") from error
                if not 0 <= index < len(samples["ecg_id"]):
                    raise ValueError(f"样本序号必须为0～{len(samples['ecg_id']) - 1}。")
                target_mask = sum((1 << label_index) for label_index, hit
                                  in enumerate(samples["targets"][index]) if hit)
                return samples["ecg"][index], f"PTB-XL样本 {index}", target_mask
            if self.current_signal is None:
                raise ValueError("尚未生成波形。")
            if self.current_target_mask is None:
                raise ValueError("当前发生波形缺少目标类别。")
            if self.current_signal.shape != (12, 1000):
                raise ValueError("分类要求10秒、100 Hz，即12×1000点；请重新生成10秒波形。")
            prepared = preprocess_ecg(self.current_signal.T, 100, config=filter_config).T
            return (prepared.astype(np.float32, copy=False),
                    "当前生成波形（完整主机预处理）", self.current_target_mask)

        def classify(self) -> None:
            if self.busy:
                return
            if self.classifier_link is None:
                messagebox.showerror("尚未连接", "请先连接STM32。")
                return
            try:
                prepared, description, target_mask = self.classification_input()
                target_class(target_mask)
            except ValueError as error:
                messagebox.showerror("分类输入错误", str(error))
                return
            self.progress["value"] = 0
            source = "validation" if self.class_source.get() == "PTB-XL验证样本" else "generated"
            self.status.set(f"正在发送{description}并执行分类……")
            self.set_busy(True)

            def work() -> None:
                try:
                    with self.serial_lock:
                        assert self.classifier_link is not None
                        result = self.classifier_link.predict(
                            prepared, progress=lambda value: self.messages.put(("progress", value))
                        )
                    self.messages.put(("classified", (result, description, target_mask, source)))
                except Exception as error:
                    self.messages.put(("error", f"分类失败：{error}"))

            threading.Thread(target=work, daemon=True).start()

        def send_manual_command(self) -> None:
            command = self.manual_command.get().strip()
            if not command:
                return
            if self.busy or self.transport is None:
                messagebox.showerror("串口不可用", "请先连接串口，并等待当前任务结束。")
                return
            if command.startswith(("$G", "$B", "$D", "$R")):
                messagebox.showinfo("请使用功能页", "$G请使用波形发生页；$B/$D/$R由分类页自动发送。")
                return
            if command.startswith("$V"):
                try:
                    target = command.split(",")[2]
                    if target.isdecimal():
                        validate_single_label_mask(int(target))
                    else:
                        parse_label_mask(target)
                except (IndexError, ValueError) as error:
                    messagebox.showerror("自检分类参数错误", str(error))
                    return
            self.set_busy(True)
            self.status.set(f"正在发送调试命令：{command}")

            def work() -> None:
                try:
                    with self.serial_lock:
                        assert self.transport is not None
                        self.transport.reset_input_buffer()
                        self.transport.write((command + "\r\n").encode("ascii"))
                        self.transport.flush()
                        deadline = time.monotonic() + (20.0 if command.startswith("$V") else 4.0)
                        expected = "selftest_result" if command.startswith("$V") else None
                        while time.monotonic() < deadline:
                            raw = self.transport.readline()
                            if not raw:
                                continue
                            try:
                                reply = json.loads(raw.decode("ascii"))
                            except (ValueError, UnicodeDecodeError):
                                continue
                            if reply.get("type") == "error" or (expected and reply.get("type") == expected):
                                break
                            if command == "$P" and reply.get("type") == "hello":
                                break
                            if command.startswith("$S") and reply.get("type") == "stopped":
                                break
                    self.messages.put(("manual_done", command))
                except Exception as error:
                    self.messages.put(("error", f"调试命令失败：{error}"))

            threading.Thread(target=work, daemon=True).start()

        def save_image(self) -> None:
            if self.current_signal is None:
                return
            initial = self.last_image.name if self.last_image else "ecg.png"
            selected = filedialog.asksaveasfilename(
                title="保存十二导联心电图", defaultextension=".png",
                filetypes=(("PNG图像", "*.png"), ("所有文件", "*.*")), initialfile=initial,
            )
            if selected:
                self.figure.savefig(selected, dpi=160)
                self.status.set(f"图像已另存为：{selected}")

        def set_busy(self, busy: bool) -> None:
            self.busy = busy
            state = "disabled" if busy else "normal"
            for widget in (self.generate_button, self.classify_button, self.preview_button,
                           self.command_button, self.refresh_button, self.connect_button):
                widget["state"] = state
            for widget in (self.label_box, self.generator_source_box, self.class_source_box):
                widget["state"] = "disabled" if busy else "readonly"
            for widget in (self.bpm_box, self.duration_box, self.seed_box, self.noise_box, self.sample_box):
                widget["state"] = state
            self.save_button["state"] = "normal" if self.current_signal is not None and not busy else "disabled"
            self.optimize_button["state"] = state
            self.restore_profile_button["state"] = state
            self.optimize_rounds_box["state"] = state
            self.optimize_backend_box["state"] = "disabled" if busy else "readonly"
            self.stop_optimize_button["state"] = "normal" if self.optimizing and not self.optimization_cancel.is_set() else "disabled"
            self.apply_optimize_button["state"] = "normal" if not busy and self.optimization_result and self.optimization_result.report["accepted"] else "disabled"

        def show_classification(self, result: dict, description: str, target_mask: int,
                                source: str, *, save: bool = True) -> None:
            # Deliberately no target argument to the decision function.
            decision = select_class(result["probabilities"])
            stats = self.classification_stats.record(source, target_mask, decision["mask"])
            truth = stats["target_index"]
            for index, name in enumerate(manifest["labels"]):
                selected = index == decision["class_index"]
                total = stats["class_total"][index]
                count = stats["class_correct"][index]
                rate = f"{count / total:.1%} ({count}/{total})" if total else "—"
                judgement = ("正确" if stats["correct"] else "错误") if index == truth else "—"
                tag = "correct" if index == truth and stats["correct"] else "wrong"
                self.result_table.item(name, values=(
                    "目标" if index == truth else "—", f"{result['probabilities'][index]:.2%}",
                    decision["ranks"][index], "预测" if selected else "—", judgement, rate),
                    tags=(tag,) if selected or index == truth else ())
            source_text = "验证样本" if source == "validation" else "发生波形"
            hint = "；模型概率低或相近，建议复核" if decision["review_recommended"] else ""
            self.judgement.set(
                f"本次：{'正确' if stats['correct'] else '错误'}　目标={manifest['labels'][truth]}　"
                f"预测={decision['class_label']}　{source_text}累计正确率={stats['accuracy']:.1%} "
                f"({stats['total_correct']}/{stats['total']}){hint}")
            self.status.set(f"{description}分类完成：{decision['class_label']}；"
                            f"芯片推理 {result.get('inference_ms', '—')} ms。{hint}")
            if save:
                directory = ROOT / "outputs/generator/classification"
                try:
                    directory.mkdir(parents=True, exist_ok=True)
                    record = {"timestamp": datetime.now().isoformat(), "source": source,
                              "description": description, "model_sha256": manifest["model_sha256"],
                              "target_mask": target_mask, "probabilities": result["probabilities"],
                              "decision": decision, "statistics": stats,
                              "decision_location": result.get("decision_location", "host"),
                              "raw_threshold_mask": result.get("raw_threshold_mask"),
                              "note": "Repeated sends count as separate trials, not independent clinical accuracy."}
                    destination = directory / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json")
                    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
                except OSError as error:
                    self.append_serial(f"分类已完成，但记录保存失败：{error}")
            self.progress["value"] = 100
            self.set_busy(False)

        def poll(self) -> None:
            if self.closing:
                return
            while not self.messages.empty():
                kind, value = self.messages.get_nowait()
                if kind == "serial":
                    self.append_serial(str(value))
                elif kind == "progress":
                    self.progress["value"] = float(value) * 100
                elif kind == "connected":
                    self.raw_serial, self.transport, self.generator_link, self.classifier_link, hello = value
                    self.connection.set(f"已连接 {self.port.get()} · AI ready")
                    self.connect_button["text"] = "断开"
                    self.status.set(f"连接成功，模型哈希：{hello['model'][:12]}…")
                    self.set_busy(False)
                elif kind == "generated":
                    signal, config, source = value
                    self.current_signal = signal
                    self.current_target_mask = int(config["mask"])
                    self.current_signal_title = (
                        f"{config['label']} · {config['bpm']} bpm · {config['duration']} s · "
                        f"seed {config['seed']} · {source}"
                    )
                    self.draw_signal(signal, self.current_signal_title)
                    npz_path, png_path = self.save_generated(signal, config, source)
                    self.figure.savefig(png_path, dpi=160)
                    self.last_image = png_path
                    self.progress["value"] = 100
                    self.show_target(self.current_target_mask)
                    self.status.set(f"发生完成。数据：{npz_path}　图像：{png_path}")
                    self.set_busy(False)
                elif kind == "classified":
                    self.show_classification(*value)
                elif kind == "optimization_progress":
                    if value["event"] == "case":
                        self.progress["value"] = 100*value["completed"]/value["total"]
                        self.optimization_status.set(f"{value['stage']} · {value['completed']}/{value['total']} 条评估完成；参数尚未应用。")
                    else:
                        self.append_serial(f"优化轮次 {value['iteration']}：目标分数={value['measurement']['score']:.4f}，采用候选={value['selected']}")
                elif kind == "optimization_done":
                    self.optimization_result, self.optimization_report_path = value
                    self.optimizing = False
                    report = self.optimization_result.report
                    before, after = report["verification_before"], report["verification_after"]
                    verdict = "通过复核，可以点击应用参数" if report["accepted"] else "未达到应用条件，保留原参数"
                    self.optimization_status.set(f"{verdict}。{report['backend']}复核匹配率 {before['accuracy']:.0%} → {after['accuracy']:.0%}；分数 {before['score']:.4f} → {after['score']:.4f}（仅3条合成条件，不是总体准确率）。")
                    self.status.set(f"优化报告：{self.optimization_report_path}")
                    self.set_busy(False)
                elif kind in ("optimization_stopped", "optimization_error"):
                    self.optimizing = False
                    self.optimization_status.set(str(value))
                    self.set_busy(False)
                    if kind == "optimization_error":
                        messagebox.showerror("优化失败，原参数未改变", str(value))
                elif kind == "manual_done":
                    self.status.set(f"调试命令完成：{value}")
                    self.set_busy(False)
                elif kind == "error":
                    self.status.set(str(value))
                    self.set_busy(False)
                    messagebox.showerror("操作失败", str(value))
            self.root.after(50, self.poll)

        def close(self) -> None:
            self.closing = True
            self.optimization_cancel.set()
            if self.parameter_update_id is not None:
                self.root.after_cancel(self.parameter_update_id)
            if self.raw_serial is not None:
                try:
                    self.raw_serial.close()
                except Exception:
                    pass
            self.root.destroy()

    app = App()
    if args.smoke_test:
        app.set_busy(True)
        app.set_busy(False)
        assert str(app.label_box["state"]) == "readonly"
        for label in LABEL_CHOICES:
            app.label.set(label)
            signal = generate_ecg(duration_s=2, label_mask=LABEL_BITS[label],
                                  heart_rate_bpm=75, seed=1234, noise=0.12)
            app.current_signal = signal
            app.draw_signal(signal, f"Classification GUI check · {label}")
            app.update_ito_parameters()
            app.root.update()
        app.label.set(args.labels)
        app.update_ito_parameters()
        for index in range(5):
            probabilities = [.8] * 5
            probabilities[index] = .9
            app.show_classification({"probabilities": probabilities}, "窗口检查", 1 << index,
                                    "generated", save=False)
            decisions = [app.result_table.item(label, "values")[3] for label in LABEL_CHOICES]
            assert decisions.count("预测") == 1
        app.show_classification({"probabilities": [.1, .9, .8, .1, .2]}, "窗口检查", 4,
                                "generated", save=False)
        assert "预测=MI" in app.judgement.get() and "错误" in app.judgement.get()
        def check_wording(widget):
            if "text" in widget.keys():
                assert not any(word in str(widget.cget("text")) for word in ("单项", "单类", "单一", "五分类"))
            for child in widget.winfo_children():
                check_wording(child)
        check_wording(app.root)
        assert [app.notebook.tab(tab, "text") for tab in app.notebook.tabs()] == ["波形发生", "分类"]
        output = ROOT / "outputs/generator/integrated_gui_smoke_test.png"
        output.parent.mkdir(parents=True, exist_ok=True)
        app.figure.savefig(output, dpi=120)
        app.parameter_figure.savefig(output.with_name("single_class_math_parameters.png"), dpi=100)
        app.root.update()
        app.close()
        print(f"Integrated GUI initialization passed: {output}")
    else:
        app.root.mainloop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="默认COM口，例如COM5")
    parser.add_argument("--labels", default="NORM", choices=LABEL_CHOICES, type=str.upper,
                        help="单一发生类别，不支持组合")
    parser.add_argument("--heart-rate", type=int, default=75)
    parser.add_argument("--duration", type=int, default=10)
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--noise", type=float, default=0.12)
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    run_gui(parser.parse_args())


if __name__ == "__main__":
    main()
