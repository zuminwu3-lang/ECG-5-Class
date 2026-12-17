"""Target-independent five-way decision and source-separated accuracy counts."""
from __future__ import annotations

import numpy as np

LABELS = ("NORM", "MI", "STTC", "CD", "HYP")


def select_class(probabilities) -> dict:
    """Argmax of model outputs; never consult target, generator settings or truth.

    Keep float32 and first-index tie-breaking in agreement with STM32. Scores
    are the original sigmoid outputs, not a calibrated categorical posterior.
    """
    values = np.asarray(probabilities, dtype=np.float64)
    if values.shape != (5,) or not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
        raise ValueError("分类需要五个有限且位于0～1的概率。")
    values = values.astype(np.float32)
    order = np.argsort(-values, kind="stable")
    index = int(order[0])
    margin = float(values[index] - values[order[1]])
    ranks = np.empty(5, dtype=int)
    ranks[order] = np.arange(1, 6)
    return {"decision": "argmax", "class_index": index, "class_label": LABELS[index],
            "mask": 1 << index, "positive_labels": [LABELS[index]],
            "probability": float(values[index]), "margin": margin, "ranks": ranks.tolist(),
            # A transparent caution only; it neither changes the class nor
            # removes difficult records from the accuracy denominator.
            "review_recommended": bool(values[index] < .5 or margin < .1)}


def target_class(mask: int) -> int:
    if isinstance(mask, bool) or not isinstance(mask, (int, np.integer)) or mask not in (1, 2, 4, 8, 16):
        raise ValueError("这条记录的目标不明确，不能计入分类正确率。")
    return int(mask).bit_length() - 1


def classification_samples(samples: dict) -> dict:
    """Select existing unambiguous targets; never invent labels for co-morbidity."""
    targets = np.asarray(samples["targets"])
    if targets.ndim != 2 or targets.shape[1] != 5 or not np.isin(targets, [0, 1]).all():
        raise ValueError("验证样本的分类标注无效。")
    indices = np.flatnonzero(targets.sum(axis=1) == 1)
    if not len(indices):
        raise ValueError("没有目标明确的分类验证样本。")
    result = {key: value[indices].copy() for key, value in samples.items()}
    result["source_index"] = indices
    return result


class ClassificationStats:
    """One waveform is one trial, counted only against its true class."""
    def __init__(self):
        self.matrices: dict[str, np.ndarray] = {}

    def record(self, source: str, target_mask: int, predicted_mask: int) -> dict:
        truth, prediction = target_class(target_mask), target_class(predicted_mask)
        if source not in ("generated", "validation"):
            raise ValueError("未知分类来源。")
        matrix = self.matrices.setdefault(source, np.zeros((5, 5), dtype=np.int64))
        matrix[truth, prediction] += 1
        totals = matrix.sum(axis=1)
        correct = matrix.diagonal()
        return {"source": source, "correct": truth == prediction, "target_index": truth,
                "class_total": totals.tolist(), "class_correct": correct.tolist(),
                "total": int(matrix.sum()), "total_correct": int(np.trace(matrix)),
                "accuracy": float(np.trace(matrix) / matrix.sum()),
                "confusion_matrix": matrix.tolist()}
