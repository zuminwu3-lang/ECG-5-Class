"""Bounded, versioned generator modifiers shared by search, display and UART."""
from dataclasses import dataclass
import math

NAMES = ("p_scale", "qrs_scale", "t_scale", "st_shift", "qrs_width", "t_width", "t_phase", "chest_scale")
DEFAULT = (1., 1., 1., 0., 1., 1., 0., 1.)
LOWER = (.85, .70, .50, -.40, .80, .85, -.10, .80)
UPPER = (1.15, 1.30, 1.50, .40, 1.20, 1.15, .10, 1.20)


@dataclass(frozen=True)
class GeneratorProfile:
    values: tuple[float, ...] = DEFAULT

    def __post_init__(self):
        if len(self.values) != 8:
            raise ValueError("参数配置必须含8个调整量。")
        values = tuple(float(x) for x in self.values)
        if any(not math.isfinite(v) or not lo <= v <= hi for v, lo, hi in zip(values, LOWER, UPPER)):
            raise ValueError("参数配置超出允许范围或包含非有限数值。")
        object.__setattr__(self, "values", values)

    def to_dict(self):
        return dict(zip(NAMES, self.values))

    @classmethod
    def from_dict(cls, values):
        if set(values) != set(NAMES):
            raise ValueError("参数配置字段不完整。")
        return cls(tuple(values[key] for key in NAMES))

    @property
    def is_default(self):
        return self.values == DEFAULT

    def apply(self, amplitude, width, phase, chest):
        p, qrs, t, st, bqrs, bt, theta, c = self.values
        amplitude[0] *= p
        amplitude[1:4] *= qrs
        amplitude[4] *= t
        amplitude[5] += st
        width[1:4] *= bqrs
        width[4] *= bt
        phase[4] += theta
        chest *= c
