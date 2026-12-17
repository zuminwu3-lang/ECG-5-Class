"""ECGSYN-inspired Itô model shared conceptually with the STM32 firmware.

The state follows a noisy attracting limit cycle.  P, Q, R, S, T and an ST
component act on the vertical state.  Disease labels alter morphology
parameters; they are not claimed to be a clinical electrophysiology model.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from numbers import Integral

import numpy as np
from .profile import GeneratorProfile

LEAD_NAMES = ("I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6")
LABEL_BITS = {"NORM": 1, "MI": 2, "STTC": 4, "CD": 8, "HYP": 16}
SINGLE_LABELS = tuple(LABEL_BITS)


def validate_single_label_mask(mask: int) -> int:
    """Generation has one target; classifier outputs remain independent labels."""
    if isinstance(mask, bool) or not isinstance(mask, Integral) or mask not in LABEL_BITS.values():
        raise ValueError("分类请选择NORM、MI、STTC、CD、HYP之一（1、2、4、8、16），不支持组合。")
    return int(mask)


def parse_single_label(text: str) -> tuple[int, str]:
    name = text.strip().upper()
    if name not in LABEL_BITS:
        raise ValueError("请选择一个类别：NORM、MI、STTC、CD、HYP；不支持 + 组合。")
    return LABEL_BITS[name], name


@dataclass(frozen=True)
class GeneratorConfig:
    sampling_rate_hz: int = 100
    heart_rate_bpm: float = 72.0
    label_mask: int = 1
    noise: float = 0.12
    seed: int = 1
    profile: GeneratorProfile = GeneratorProfile()

    def validate(self) -> None:
        if self.sampling_rate_hz != 100:
            raise ValueError("The firmware parity contract currently requires 100 Hz.")
        if not 30.0 <= self.heart_rate_bpm <= 220.0:
            raise ValueError("heart_rate_bpm must be in [30, 220].")
        validate_single_label_mask(self.label_mask)
        if not 0.0 <= self.noise <= 1.0:
            raise ValueError("noise must be in [0, 1].")
        if not isinstance(self.profile, GeneratorProfile):
            raise ValueError("profile must be a validated GeneratorProfile.")


class _XorShift32:
    def __init__(self, seed: int):
        self.state = int(seed) & 0xFFFFFFFF or 0x6D2B79F5

    def uniform(self) -> float:
        x = self.state
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.state = x & 0xFFFFFFFF
        return ((self.state >> 8) & 0xFFFFFF) / 16777216.0

    def normal(self) -> float:
        return sum(self.uniform() for _ in range(12)) - 6.0


def _wrap(angle: float) -> float:
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle < -math.pi:
        angle += 2.0 * math.pi
    return angle


def _parameters(mask: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    # P, Q, R, S, T, ST shoulder. Values are tuned for the 100 Hz Euler solver.
    amplitude = np.array([1.2, -5.0, 30.0, -7.5, 0.75, 0.0], dtype=np.float32)
    width = np.array([0.25, 0.10, 0.10, 0.10, 0.40, 0.35], dtype=np.float32)
    phase = np.array([-1.20, -0.25, 0.0, 0.25, 1.55, 0.82], dtype=np.float32)
    chest = np.array([-0.65, -0.30, 0.25, 0.75, 1.00, 0.82], dtype=np.float32)
    if mask == LABEL_BITS["MI"]:
        amplitude[4] *= -0.75
        amplitude[5] += 2.2
        chest[:3] *= 1.25
    if mask == LABEL_BITS["STTC"]:
        # Classifier-assisted calibration; not a guarantee of clinical fidelity.
        amplitude[1:4] *= 0.90
        amplitude[4] = -0.35
        amplitude[5] = -0.70
        chest[:] = (-0.20, 0.10, 0.561138, 0.715793, 0.60, 0.40)
    if mask == LABEL_BITS["CD"]:
        width[1:4] *= 1.75
        phase[1] -= 0.08
        phase[3] += 0.12
    if mask == LABEL_BITS["HYP"]:
        amplitude[2:4] *= 1.45
        chest *= 1.35
    return amplitude, width, phase, chest


class ECGGenerator:
    """Stateful Euler–Maruyama ECG generator yielding one 12-lead sample."""

    def __init__(self, config: GeneratorConfig = GeneratorConfig()):
        config.validate()
        self.config = config
        self.dt = 1.0 / config.sampling_rate_hz
        self.sqrt_dt = math.sqrt(self.dt)
        self.omega = 2.0 * math.pi * config.heart_rate_bpm / 60.0
        self.amplitude, self.width, self.phase, self.chest = _parameters(config.label_mask)
        if config.label_mask == LABEL_BITS["STTC"]:
            # Phase width is proportional to rate so QRS duration in seconds
            # stays approximately constant instead of looking broad at 60 bpm.
            self.width[1:4] *= config.heart_rate_bpm / 75.0
        if not config.profile.is_default:
            config.profile.apply(self.amplitude, self.width, self.phase, self.chest)
        self.rng = _XorShift32(config.seed)
        # Start opposite the R-wave attractor to avoid a startup QRS transient.
        self.x, self.y, self.z = -1.0, 0.0, 0.0
        self.baseline, self.gain, self.previous = 0.0, 1.0, 0.0
        self.sample_index = 0

    def step(self) -> np.ndarray:
        n_phase, n_z, n_base, n_gain = (self.rng.normal() for _ in range(4))
        radius = max(math.hypot(self.x, self.y), 1e-6)
        alpha = 1.0 - radius
        old_x, old_y = self.x, self.y
        phase_sigma = 0.018 * self.config.noise
        self.x += (alpha * old_x - self.omega * old_y) * self.dt - old_y * phase_sigma * self.sqrt_dt * n_phase
        self.y += (alpha * old_y + self.omega * old_x) * self.dt + old_x * phase_sigma * self.sqrt_dt * n_phase
        theta = math.atan2(self.y, self.x)
        dz = -self.z
        for a, b, center in zip(self.amplitude, self.width, self.phase):
            delta = _wrap(theta - float(center))
            dz -= float(a) * delta * math.exp(-0.5 * (delta / float(b)) ** 2)
        respiration = 0.025 * math.sin(2.0 * math.pi * 0.25 * self.sample_index * self.dt)
        self.baseline += (-0.35 * self.baseline) * self.dt + 0.006 * self.config.noise * self.sqrt_dt * n_base
        self.gain += 0.5 * (1.0 - self.gain) * self.dt + 0.012 * self.config.noise * self.sqrt_dt * n_gain
        self.z += (dz + respiration - self.baseline) * self.dt + 0.012 * self.config.noise * self.sqrt_dt * n_z
        # The canonical equations yield a small dimensionless z excursion;
        # scale it to a realistic millivolt range before lead projection.
        base = (self.z * self.gain + self.baseline) * 20.0
        slope = (self.z - self.previous) * 100.0
        self.previous = self.z
        if self.config.label_mask == LABEL_BITS["STTC"]:
            lead_i = 0.951896 * base + 0.083468 * slope
            lead_ii = 1.145388 * base - 0.045460 * slope
            chest_slope = (0.020000, 0.001866, 0.028150, 0.007564, 0.009364, 0.064827)
        else:
            lead_i = 0.78 * base + 0.06 * slope
            lead_ii = 1.00 * base - 0.04 * slope
            chest_slope = tuple((i - 2.5) * 0.025 for i in range(6))
        leads = np.empty(12, dtype=np.float32)
        leads[0], leads[1] = lead_i, lead_ii
        leads[2] = lead_ii - lead_i
        leads[3] = -0.5 * (lead_i + lead_ii)
        leads[4] = lead_i - 0.5 * lead_ii
        leads[5] = lead_ii - 0.5 * lead_i
        for i in range(6):
            leads[6 + i] = float(self.chest[i]) * base + chest_slope[i] * slope
        self.sample_index += 1
        return leads

    def generate(self, samples: int) -> np.ndarray:
        if samples <= 0:
            raise ValueError("samples must be positive.")
        return np.stack([self.step() for _ in range(samples)], axis=1)


def generate_ecg(duration_s: float = 10.0, **kwargs) -> np.ndarray:
    config = GeneratorConfig(**kwargs)
    samples = int(round(duration_s * config.sampling_rate_hz))
    if not 1 <= samples <= 6000:
        raise ValueError("duration must produce between 1 and 6000 samples.")
    return ECGGenerator(config).generate(samples)
