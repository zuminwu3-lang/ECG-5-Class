"""Interactive Itô ECG waveform demonstration.

Run this file directly, or double-click ``ito_waveform_demo.cmd`` in the
parent directory.  Drag a knob vertically (or use the mouse wheel) and the
waveform is regenerated immediately with the existing project generator.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.generation import LABEL_BITS, LEAD_NAMES, generate_ecg
from src.generation.profile import GeneratorProfile


class RotaryKnob(ttk.Frame):
    """A small mouse-draggable rotary control backed by a Canvas."""

    def __init__(
        self,
        parent,
        *,
        label: str,
        minimum: float,
        maximum: float,
        value: float,
        step: float,
        unit: str = "",
        command=None,
    ) -> None:
        super().__init__(parent, padding=2)
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.step = float(step)
        self.unit = unit
        self.command = command
        self._value = float(value)
        self._drag_y: int | None = None
        self._drag_value = self._value

        ttk.Label(self, text=label, anchor="center").pack(fill="x")
        self.canvas = tk.Canvas(self, width=82, height=72, highlightthickness=0, cursor="sb_v_double_arrow")
        self.canvas.pack()
        self.value_label = ttk.Label(self, anchor="center", width=12)
        self.value_label.pack(fill="x")

        self.canvas.bind("<Button-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._stop_drag)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-4>", lambda event: self._nudge(+1))
        self.canvas.bind("<Button-5>", lambda event: self._nudge(-1))
        self._draw()

    @property
    def value(self) -> float:
        return self._value

    def set(self, value: float, *, notify: bool = True) -> None:
        value = min(self.maximum, max(self.minimum, float(value)))
        if self.step > 0:
            value = round((value - self.minimum) / self.step) * self.step + self.minimum
        value = min(self.maximum, max(self.minimum, value))
        changed = not math.isclose(value, self._value, rel_tol=0.0, abs_tol=self.step * 0.25)
        self._value = value
        self._draw()
        if changed and notify and self.command:
            self.command()

    def _start_drag(self, event) -> None:
        self._drag_y = event.y_root
        self._drag_value = self._value

    def _drag(self, event) -> None:
        if self._drag_y is None:
            return
        # About 150 vertical pixels sweep the complete parameter range.
        fraction = (self._drag_y - event.y_root) / 150.0
        self.set(self._drag_value + fraction * (self.maximum - self.minimum))

    def _stop_drag(self, _event) -> None:
        self._drag_y = None

    def _wheel(self, event) -> None:
        self._nudge(+1 if event.delta > 0 else -1)

    def _nudge(self, direction: int) -> None:
        self.set(self._value + direction * self.step)

    def _format_value(self) -> str:
        if self.step >= 1:
            text = f"{self._value:.0f}"
        elif self.step >= 0.1:
            text = f"{self._value:.1f}"
        else:
            text = f"{self._value:.2f}"
        return f"{text} {self.unit}".strip()

    def _draw(self) -> None:
        self.canvas.delete("all")
        background = self.canvas.winfo_toplevel().cget("background")
        self.canvas.configure(background=background)
        cx, cy, radius = 41, 37, 27
        self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                                fill="#e9edf2", outline="#657383", width=2)
        # The useful knob arc runs from 225 degrees to -45 degrees.
        ratio = (self._value - self.minimum) / (self.maximum - self.minimum)
        angle = math.radians(225.0 - 270.0 * ratio)
        px = cx + math.cos(angle) * (radius - 7)
        py = cy - math.sin(angle) * (radius - 7)
        self.canvas.create_line(cx, cy, px, py, fill="#0078d4", width=4, capstyle="round")
        self.canvas.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill="#0078d4", outline="")
        self.value_label.configure(text=self._format_value())


class ItoWaveformDemo:
    def __init__(self) -> None:
        import matplotlib
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure

        matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False

        self.root = tk.Tk()
        self.root.title("伊藤随机心电模型——参数实时演示")
        self.root.geometry("1360x820")
        self.root.minsize(1120, 700)
        self.pending_update: str | None = None

        self.label = tk.StringVar(value="NORM")
        self.lead = tk.StringVar(value="II")
        self.seed = tk.IntVar(value=1234)
        self.status = tk.StringVar(value="拖动旋钮或滚动鼠标滚轮，波形会自动更新。")

        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text="类别").pack(side="left")
        label_box = ttk.Combobox(header, textvariable=self.label, values=tuple(LABEL_BITS),
                                 state="readonly", width=8)
        label_box.pack(side="left", padx=(5, 16))
        ttk.Label(header, text="显示导联").pack(side="left")
        lead_box = ttk.Combobox(header, textvariable=self.lead, values=LEAD_NAMES,
                                state="readonly", width=7)
        lead_box.pack(side="left", padx=(5, 16))
        ttk.Label(header, text="随机种子").pack(side="left")
        ttk.Spinbox(header, textvariable=self.seed, from_=1, to=2_147_483_647,
                    width=10, command=self.schedule_update).pack(side="left", padx=(5, 8))
        ttk.Button(header, text="更换随机种子", command=self.new_seed).pack(side="left")
        ttk.Button(header, text="恢复默认参数", command=self.reset).pack(side="right")

        body = ttk.Panedwindow(outer, orient="horizontal")
        body.pack(fill="both", expand=True)
        plot_area = ttk.Frame(body, padding=(0, 0, 10, 0))
        control_area = ttk.Frame(body, width=410)
        body.add(plot_area, weight=5)
        body.add(control_area, weight=2)

        self.figure = Figure(figsize=(9, 6.6), dpi=100)
        self.axis = self.figure.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.figure, master=plot_area)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        equation = (
            "dX = (αX − ωY)dt − σφY dWφ\n"
            "dY = (αY + ωX)dt + σφX dWφ\n"
            "dZ = [−Σ aᵢΔθᵢ exp(−Δθᵢ²/2bᵢ²) − Z + R(t) − B]dt + σz dWz"
        )
        ttk.Label(control_area, text="Euler–Maruyama离散的伊藤模型", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w")
        ttk.Label(control_area, text=equation, justify="left", wraplength=400).pack(fill="x", pady=(4, 8))

        knobs = ttk.LabelFrame(control_area, text="实时参数旋钮", padding=6)
        knobs.pack(fill="both", expand=True)
        for column in range(3):
            knobs.columnconfigure(column, weight=1)

        specs = (
            ("bpm", "心率", 30, 180, 75, 1, "bpm"),
            ("noise", "扩散强度 q", 0, 1, 0.12, 0.01, ""),
            ("p_scale", "P波幅值", 0.85, 1.15, 1, 0.01, "×"),
            ("qrs_scale", "QRS幅值", 0.70, 1.30, 1, 0.01, "×"),
            ("t_scale", "T波幅值", 0.50, 1.50, 1, 0.01, "×"),
            ("st_shift", "ST偏移", -0.40, 0.40, 0, 0.01, ""),
            ("qrs_width", "QRS宽度", 0.80, 1.20, 1, 0.01, "×"),
            ("t_width", "T波宽度", 0.85, 1.15, 1, 0.01, "×"),
            ("t_phase", "T波相位", -0.10, 0.10, 0, 0.01, "rad"),
        )
        self.knobs: dict[str, RotaryKnob] = {}
        for index, (name, label, lo, hi, value, step, unit) in enumerate(specs):
            knob = RotaryKnob(knobs, label=label, minimum=lo, maximum=hi, value=value,
                              step=step, unit=unit, command=self.schedule_update)
            knob.grid(row=index // 3, column=index % 3, padx=3, pady=4, sticky="nsew")
            self.knobs[name] = knob

        ttk.Label(control_area, textvariable=self.status, wraplength=400).pack(fill="x", pady=(8, 0))
        self.label.trace_add("write", lambda *_: self.schedule_update())
        self.lead.trace_add("write", lambda *_: self.schedule_update())
        self.seed.trace_add("write", lambda *_: self.schedule_update())
        self.update_waveform()

    def profile(self) -> GeneratorProfile:
        return GeneratorProfile((
            self.knobs["p_scale"].value,
            self.knobs["qrs_scale"].value,
            self.knobs["t_scale"].value,
            self.knobs["st_shift"].value,
            self.knobs["qrs_width"].value,
            self.knobs["t_width"].value,
            self.knobs["t_phase"].value,
            1.0,
        ))

    def schedule_update(self) -> None:
        if self.pending_update is not None:
            self.root.after_cancel(self.pending_update)
        self.pending_update = self.root.after(35, self.update_waveform)

    def update_waveform(self) -> None:
        self.pending_update = None
        try:
            label = self.label.get()
            lead = self.lead.get()
            seed = max(1, int(self.seed.get()))
            bpm = self.knobs["bpm"].value
            noise = self.knobs["noise"].value
            signal = generate_ecg(
                duration_s=10.0,
                sampling_rate_hz=100,
                heart_rate_bpm=bpm,
                label_mask=LABEL_BITS[label],
                noise=noise,
                seed=seed,
                profile=self.profile(),
            )
            lead_index = LEAD_NAMES.index(lead)
            values = signal[lead_index]
            time_axis = np.arange(values.size) / 100.0

            self.axis.clear()
            self.axis.plot(time_axis, values, color="#1677a3", linewidth=1.25)
            self.axis.axhline(0.0, color="#73808c", linewidth=0.7, alpha=0.7)
            self.axis.set_xlim(0.0, 10.0)
            low, high = np.percentile(values, [0.5, 99.5])
            margin = max(0.08, (high - low) * 0.16)
            self.axis.set_ylim(low - margin, high + margin)
            self.axis.set_xlabel("时间 / s")
            self.axis.set_ylabel("幅值 / mV")
            self.axis.set_title(f"{label} · {lead}导联 · {bpm:.0f} bpm · q={noise:.2f} · seed={seed}")
            self.axis.grid(True, alpha=0.25)
            self.figure.tight_layout()
            self.canvas.draw_idle()
            rr = 60.0 / bpm
            self.status.set(
                f"当前理论RR间期 {rr:.3f} s；固定种子可使参数调整前后的差异具有可比性。"
            )
        except (ValueError, tk.TclError) as error:
            self.status.set(f"参数错误：{error}")

    def new_seed(self) -> None:
        current = max(1, int(self.seed.get() or 1))
        self.seed.set((current * 1664525 + 1013904223) & 0x7FFFFFFF or 1)

    def reset(self) -> None:
        defaults = {
            "bpm": 75, "noise": 0.12, "p_scale": 1, "qrs_scale": 1,
            "t_scale": 1, "st_shift": 0, "qrs_width": 1,
            "t_width": 1, "t_phase": 0,
        }
        for name, value in defaults.items():
            self.knobs[name].set(value, notify=False)
        self.label.set("NORM")
        self.lead.set("II")
        self.seed.set(1234)
        self.schedule_update()

    def run(self) -> None:
        self.root.mainloop()


def self_test() -> None:
    signal = generate_ecg(
        duration_s=10.0,
        sampling_rate_hz=100,
        heart_rate_bpm=75,
        label_mask=LABEL_BITS["NORM"],
        noise=0.12,
        seed=1234,
        profile=GeneratorProfile(),
    )
    if signal.shape != (12, 1000) or not np.isfinite(signal).all():
        raise RuntimeError("waveform self-test failed")
    print(f"SELF_TEST_OK shape={signal.shape} min={signal.min():.4f} max={signal.max():.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive Itô ECG parameter demonstration")
    parser.add_argument("--self-test", action="store_true", help="generate one waveform without opening the GUI")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    else:
        ItoWaveformDemo().run()


if __name__ == "__main__":
    main()
