"""Python reference of the final STM32N647 Ito ECG generator.

The preset table is read from the original C header so the reference does not
silently introduce a second set of morphology parameters.  Outputs are in mV.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
C_PRESETS = ROOT / (
    "NPU_AI/SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/"
    "Appli/Core/Inc/ecg_generator_presets.h"
)
FIGURES = Path(__file__).resolve().parents[1] / "figures"
LABELS = ("NORM", "MI", "STTC", "CD", "HYP")
LEADS = ("I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6")
FS = 500
DT = 1.0 / FS
SQRT_DT = math.sqrt(DT)


def load_presets() -> np.ndarray:
    text = C_PRESETS.read_text(encoding="utf-8")
    body = text.split("ecg_preset_parameters[5][24]", 1)[1]
    body = body.split("};", 1)[0]
    values = [float(value) for value in re.findall(r"([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)f", body)]
    if len(values) != 5 * 24:
        raise RuntimeError(f"expected 120 preset values, found {len(values)}")
    return np.asarray(values, dtype=np.float64).reshape(5, 24)


class XorShift32:
    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF if seed else 0x6D2B79F5

    def _u32(self) -> int:
        x = self.state
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.state = x & 0xFFFFFFFF
        return self.state

    def uniform(self) -> float:
        return ((self._u32() >> 8) & 0xFFFFFF) / 16777216.0

    def normal(self) -> float:
        return sum(self.uniform() for _ in range(12)) - 6.0


def wrap_angle(value: float) -> float:
    while value > math.pi:
        value -= 2.0 * math.pi
    while value < -math.pi:
        value += 2.0 * math.pi
    return value


def generate(category: int, bpm: int, noise_permille: int, seed: int,
             seconds: float = 10.0, warmup: int = 1000) -> tuple[np.ndarray, np.ndarray]:
    if not 0 <= category < 5:
        raise ValueError("category must be 0..4")
    if not 30 <= bpm <= 220:
        raise ValueError("bpm must be 30..220")
    if not 0 <= noise_permille <= 1000:
        raise ValueError("noise_permille must be 0..1000")
    p = load_presets()[category]
    amplitude, width, phase, chest = np.split(p, 4)
    rng = XorShift32(seed)
    x, y, z, gain, previous = -1.0, 0.0, 0.0, 1.0, 0.0
    omega = 2.0 * math.pi * bpm / 60.0
    noise = noise_permille * 0.001
    samples = int(round(seconds * FS))
    output = np.empty((12, samples), dtype=np.float64)
    trajectory = np.empty((samples, 2), dtype=np.float64)

    for index in range(warmup + samples):
        n_phase, n_z, _n_base, n_gain = (rng.normal() for _ in range(4))
        old_x, old_y = x, y
        radius = math.hypot(old_x, old_y)
        alpha = 1.0 - max(radius, 1.0e-6)
        phase_sigma = 0.018 * noise
        x += (alpha * old_x - omega * old_y) * DT - old_y * phase_sigma * SQRT_DT * n_phase
        y += (alpha * old_y + omega * old_x) * DT + old_x * phase_sigma * SQRT_DT * n_phase
        theta = math.atan2(y, x)
        dz = -z
        for a_i, b_i, theta_i in zip(amplitude, width, phase):
            delta = wrap_angle(theta - theta_i)
            ratio = delta / b_i
            dz -= a_i * delta * math.exp(-0.5 * ratio * ratio)
        gain += 0.5 * (1.0 - gain) * DT + 0.012 * noise * SQRT_DT * n_gain
        z += dz * DT + 0.012 * noise * SQRT_DT * n_z
        base = z * gain * 20.0
        slope = (z - previous) * FS
        previous = z
        if category == 2:
            lead_i = 0.951896 * base + 0.083468 * slope
            lead_ii = 1.145388 * base - 0.045460 * slope
            slope_v = np.asarray((0.020000, 0.001866, 0.028150, 0.007564, 0.009364, 0.064827))
        else:
            lead_i = 0.78 * base + 0.06 * slope
            lead_ii = base - 0.04 * slope
            slope_v = (np.arange(6, dtype=np.float64) - 2.5) * 0.025
        if index >= warmup:
            j = index - warmup
            output[0, j] = lead_i
            output[1, j] = lead_ii
            output[2, j] = lead_ii - lead_i
            output[3, j] = -0.5 * (lead_i + lead_ii)
            output[4, j] = lead_i - 0.5 * lead_ii
            output[5, j] = lead_ii - 0.5 * lead_i
            output[6:, j] = chest * base + slope_v * slope
            trajectory[j] = (x, y)
    return np.clip(output, -5.0, 5.0), trajectory


def save_figures() -> dict[str, object]:
    FIGURES.mkdir(parents=True, exist_ok=True)
    t = np.arange(5000) / FS
    summary: dict[str, object] = {"sampling_rate_hz": FS, "duration_s": 10, "runs": []}

    fig, axes = plt.subplots(5, 1, figsize=(12, 10), sharex=True)
    for category, axis in enumerate(axes):
        signal, _ = generate(category, 75, 120, 1234)
        axis.plot(t, signal[1], lw=0.8)
        axis.set_ylabel(f"{LABELS[category]}\nmV")
        axis.grid(alpha=0.25)
        summary["runs"].append({
            "category": LABELS[category], "bpm": 75, "noise_permille": 120,
            "lead_ii_min_mv": float(signal[1].min()),
            "lead_ii_max_mv": float(signal[1].max()),
        })
    axes[-1].set_xlabel("Time / s")
    fig.suptitle("Five preset ECG classes generated by the Ito model")
    fig.tight_layout()
    fig.savefig(FIGURES / "02_five_classes.png", dpi=180)
    plt.close(fig)

    signal, trajectory = generate(0, 75, 120, 1234)
    fig, axes = plt.subplots(6, 2, figsize=(14, 12), sharex=True)
    for index, axis in enumerate(axes.flat):
        axis.plot(t, signal[index], lw=0.7)
        axis.set_title(LEADS[index], loc="left")
        axis.set_ylabel("mV")
        axis.grid(alpha=0.25)
    axes[-1, 0].set_xlabel("Time / s")
    axes[-1, 1].set_xlabel("Time / s")
    fig.suptitle("Twelve-lead NORM waveform, 75 bpm")
    fig.tight_layout()
    fig.savefig(FIGURES / "03_twelve_leads.png", dpi=180)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(6, 6))
    axis.plot(trajectory[:, 0], trajectory[:, 1], lw=0.6)
    axis.set_aspect("equal", adjustable="box")
    axis.set_xlabel("x")
    axis.set_ylabel("y")
    axis.set_title("Stochastic phase trajectory")
    axis.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(FIGURES / "04_phase_trajectory.png", dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(3, 1, figsize=(12, 7), sharex=True)
    for axis, bpm in zip(axes, (50, 75, 120)):
        data, _ = generate(0, bpm, 120, 1234)
        axis.plot(t, data[1], lw=0.75)
        axis.set_ylabel(f"{bpm} bpm\nmV")
        axis.grid(alpha=0.25)
    axes[-1].set_xlabel("Time / s")
    fig.suptitle("Heart-rate control")
    fig.tight_layout()
    fig.savefig(FIGURES / "05_heart_rate_comparison.png", dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(3, 1, figsize=(12, 7), sharex=True)
    for axis, noise in zip(axes, (0, 120, 300)):
        data, _ = generate(0, 75, noise, 1234)
        axis.plot(t, data[1], lw=0.75)
        axis.set_ylabel(f"{noise} permille\nmV")
        axis.grid(alpha=0.25)
    axes[-1].set_xlabel("Time / s")
    fig.suptitle("Diffusion-noise control")
    fig.tight_layout()
    fig.savefig(FIGURES / "06_noise_comparison.png", dpi=180)
    plt.close(fig)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--figures", action="store_true", help="generate the stage-2 report figures")
    parser.add_argument("--category", choices=LABELS, default="NORM")
    parser.add_argument("--bpm", type=int, default=75)
    parser.add_argument("--noise", type=int, default=120)
    parser.add_argument("--seed", type=int, default=1234)
    args = parser.parse_args()
    if args.figures:
        summary = save_figures()
        output = Path(__file__).with_name("reference_summary.json")
        output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps({"figures": 5, "summary": str(output)}, ensure_ascii=False))
    else:
        signal, _ = generate(LABELS.index(args.category), args.bpm, args.noise, args.seed)
        print(json.dumps({
            "shape": list(signal.shape), "category": args.category, "bpm": args.bpm,
            "noise_permille": args.noise, "min_mv": float(signal.min()),
            "max_mv": float(signal.max()),
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
