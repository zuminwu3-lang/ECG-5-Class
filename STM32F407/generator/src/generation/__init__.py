"""Lightweight, condition-controlled synthetic ECG generation."""

from .ito_ecgsyn import ECGGenerator, GeneratorConfig, LABEL_BITS, LEAD_NAMES, generate_ecg
from .ito_ecgsyn import SINGLE_LABELS, parse_single_label, validate_single_label_mask

__all__ = ["ECGGenerator", "GeneratorConfig", "LABEL_BITS", "LEAD_NAMES", "generate_ecg",
           "SINGLE_LABELS", "parse_single_label", "validate_single_label_mask"]
