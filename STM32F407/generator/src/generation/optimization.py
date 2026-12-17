"""Bounded derivative-free search with paired, search-disjoint verification.

The neural network remains frozen. Engineering waveform limits are not a
clinical realism test. No objective receives ground truth through inference.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
import hashlib
import json
from pathlib import Path
import threading

import numpy as np

from .ito_ecgsyn import GeneratorConfig, ECGGenerator
from .profile import GeneratorProfile, DEFAULT, LOWER, UPPER
from src.inference.classification import select_class, target_class


class OptimizationCancelled(RuntimeError):
    pass


def check_cancel(event):
    if event.is_set():
        raise OptimizationCancelled("优化已停止，原参数未改变。")


def board_quantized(signal):
    """Same 1-uV rounding and +/-5 mV limit as firmware output (not float parity)."""
    scaled = np.clip(signal, -5, 5) * 1000
    return (np.sign(scaled) * np.floor(np.abs(scaled) + .5) / 1000).astype(np.float32)


def quality(signal, reference):
    if signal.shape != (12, 1000) or not np.isfinite(signal).all():
        return {"valid": False, "distance": 1e6, "reason": "nonfinite_or_shape"}
    rms = float(np.sqrt(np.mean(signal.astype(float)**2)))
    ref_rms = max(float(np.sqrt(np.mean(reference.astype(float)**2))), 1e-6)
    distance = float(np.sqrt(np.mean((signal-reference).astype(float)**2)) / ref_rms)
    peak = float(np.max(np.abs(signal)))
    valid = peak < 4.8 and .03 < rms and .65 <= rms/ref_rms <= 1.5 and distance <= .45
    return {"valid": bool(valid), "distance": distance, "peak_mv": peak,
            "rms_mv": rms, "rms_ratio": rms/ref_rms,
            "reason": "ok" if valid else "engineering_waveform_limit"}


def conditions(config: GeneratorConfig):
    # Disjoint PRNG seeds even when rate clipping yields repeated bpm values.
    def case(offset, bpm_delta, noise_scale):
        return replace(config, seed=(config.seed + offset) & 0xffffffff,
                       heart_rate_bpm=min(220, max(30, config.heart_rate_bpm + bpm_delta)),
                       noise=round(min(1, config.noise*noise_scale)*1000)/1000)
    return ([case(0, 0, 1), case(7919, 5, 1)],
            [case(104729, -10, .8), case(130363, 10, 1.2), case(155921, 0, 1)])


@dataclass(frozen=True)
class OptimizationResult:
    report: dict
    profile: GeneratorProfile


def optimize(config: GeneratorConfig, infer, *, rounds=8, cancel=None, progress=None,
             backend="unspecified", model_sha256="") -> OptimizationResult:
    config.validate()
    if not isinstance(rounds, int) or not 1 <= rounds <= 50:
        raise ValueError("优化轮数必须在1～50。")
    cancel = cancel or threading.Event()
    emit = progress or (lambda _: None)
    train, holdout = conditions(config)
    target = target_class(config.label_mask)
    references = {}
    history = []
    total_calls = (rounds+1)*len(train) + 2*len(holdout)
    calls = 0
    ranges = np.asarray(UPPER) - LOWER

    def evaluate(profile, cases, stage):
        nonlocal calls
        records = []
        for case in cases:
            check_cancel(cancel)
            key = (case.seed, case.heart_rate_bpm, case.noise)
            if key not in references:
                references[key] = ECGGenerator(replace(case, profile=config.profile)).generate(1000)
            raw = ECGGenerator(replace(case, profile=profile)).generate(1000)
            checks = quality(raw, references[key])
            if checks["valid"]:
                # infer only gets the waveform, never the target or profile.
                probabilities = np.asarray(infer(board_quantized(raw)), dtype=float)
                decision = select_class(probabilities)
                competitor = float(np.max(np.delete(probabilities, target)))
                margin = float(probabilities[target]) - competitor
                correct = decision["class_index"] == target
            else:
                probabilities, margin, correct = np.zeros(5), -2., False
            calls += 1
            record = {"seed": case.seed, "bpm": case.heart_rate_bpm, "noise": case.noise,
                      "probabilities": probabilities.tolist(), "correct": bool(correct),
                      "margin": margin, "quality": checks}
            records.append(record)
            emit({"event": "case", "stage": stage, "completed": calls, "total": total_calls,
                  "record": record})
        regularization = float(np.mean(((np.asarray(profile.values) - config.profile.values) / ranges)**2))
        score = float(np.mean([r["margin"] - .1*r["quality"]["distance"] for r in records]) - .05*regularization)
        return {"score": score, "accuracy": float(np.mean([r["correct"] for r in records])),
                "valid": all(r["quality"]["valid"] for r in records), "cases": records}

    baseline = evaluate(config.profile, train, "搜索基线")
    if not baseline["valid"]:
        raise ValueError("原始波形未通过工程幅值检查；停止搜索，未修改参数。")
    best_profile, best = config.profile, baseline
    rng = np.random.default_rng(config.seed ^ 0x51A8)
    for iteration in range(1, rounds+1):
        check_cancel(cancel)
        proposal = np.asarray(best_profile.values).copy()
        # Small coordinate/block search; preserve all bounds and base morphology.
        indices = rng.choice(8, size=2 if iteration % 3 else 4, replace=False)
        proposal[indices] += rng.normal(0, .12, size=len(indices))*ranges[indices]
        proposal = np.round(np.clip(proposal, LOWER, UPPER), 6)
        profile = GeneratorProfile(tuple(proposal))
        measured = evaluate(profile, train, f"搜索 {iteration}/{rounds}")
        improved = measured["valid"] and measured["score"] > best["score"] + 1e-6 and measured["accuracy"] >= best["accuracy"]
        if improved:
            best_profile, best = profile, measured
        entry = {"iteration": iteration, "profile": profile.to_dict(), "measurement": measured,
                 "selected": bool(improved), "best_score": best["score"]}
        history.append(entry)
        emit({"event": "iteration", **entry})
    check_cancel(cancel)
    verification_before = evaluate(config.profile, holdout, "复核原参数")
    verification_after = evaluate(best_profile, holdout, "复核候选参数")
    # Holdout is not queried until search is complete; it cannot pick a runner-up.
    accepted = (best_profile != config.profile and verification_after["valid"]
                and verification_after["accuracy"] >= verification_before["accuracy"]
                and verification_after["score"] > verification_before["score"] + .005)
    report = {"version": 1, "timestamp": datetime.now().isoformat(), "label_mask": config.label_mask,
              "backend": backend, "model_sha256": model_sha256, "rounds": rounds,
              "accepted": bool(accepted), "baseline_profile": config.profile.to_dict(),
              "candidate_profile": best_profile.to_dict(), "search_before": baseline, "search_after": best,
              "verification_before": verification_before, "verification_after": verification_after,
              "history": history, "condition_seed_disjoint": not ({c.seed for c in train} & {c.seed for c in holdout}),
              "parameters_applied": False, "firmware_flashed": False,
              "limitation": "Small synthetic engineering check, not clinical validation. Repeated runs reuse verification conditions; do not treat repeated tuning as independent testing."}
    return OptimizationResult(report, best_profile)


class FrozenLocalClassifier:
    """Existing FP32 checkpoint; explicitly not the deployed INT8 implementation."""
    def __init__(self, root: Path):
        import torch
        from src.inference.predict import load_predictor
        export = root / "outputs/distillation/distilled_export"
        deployment = json.loads((export / "deployment_manifest.json").read_text(encoding="utf-8"))
        checkpoint = root / deployment["source_checkpoint"]
        with checkpoint.open("rb") as stream:
            self.model_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        if self.model_sha256 != deployment["source_checkpoint_sha256"]:
            raise ValueError("电脑模型校验失败，不能开始优化。")
        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.predictor = load_predictor(checkpoint, device="cpu")

    def __call__(self, signal):
        from .ito_ecgsyn import LEAD_NAMES
        output = self.predictor.predict(signal.T, sampling_rate_hz=100,
                                        lead_names=LEAD_NAMES, units=["mV"]*12)
        return [output.probabilities[name] for name in ("NORM", "MI", "STTC", "CD", "HYP")]
