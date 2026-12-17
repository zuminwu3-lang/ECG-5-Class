"""Optional robust retuning of NORM with the baseline locked inside the SDE.

The search settings are disjoint from validate_presets.py.  The generated JSON
is an engineering agreement study with the frozen classifier, not a clinical
accuracy claim and not an automatic firmware edit.
"""
from pathlib import Path
import json
import numpy as np

from tune_presets import Evaluator, P, bounds, decode, parameters

TRAIN = [
    dict(bpm=60, noise=40, seed=101),
    dict(bpm=72, noise=160, seed=202),
    dict(bpm=90, noise=260, seed=303),
]


def main(generations=8, trials_per_generation=20):
    category = 0
    evaluator = Evaluator()
    old = json.loads((P / "Evidence/preset_optimization.json").read_text())
    installed = np.asarray(old["classes"][category]["parameters"], np.float64)
    limits = bounds(category)
    lo, hi = limits.T
    x0 = np.r_[installed[:6], installed[7] / parameters(category)[7],
               installed[10], installed[16], installed[18:24]]
    rng = np.random.default_rng(20261209)
    mu = (np.clip(x0, lo, hi) - lo) / (hi - lo)
    sigma = np.full(mu.shape, 0.18)
    best_score = -np.inf
    best_x = x0.copy()
    best_rows = None

    for generation in range(generations):
        trials = np.clip(rng.normal(mu, sigma, (trials_per_generation, len(mu))), 0, 1)
        trials[0] = mu
        trials[1] = (np.clip(best_x, lo, hi) - lo) / (hi - lo)
        ranked = []
        for trial in trials:
            x = lo + (hi - lo) * trial
            candidate = decode(category, x)
            rows = []
            for setting in TRAIN:
                probabilities, raw = evaluator.evaluate(category, candidate, **setting)
                margin = float(probabilities[category] - np.max(probabilities[1:]))
                rows.append(dict(**setting, probabilities=probabilities.tolist(), margin=margin,
                                 max_abs_mv=float(np.max(np.abs(raw)))))
            margins = np.asarray([row["margin"] for row in rows])
            target = np.asarray([row["probabilities"][category] for row in rows])
            score = float(margins.min() + 0.45 * margins.mean() + 0.10 * target.mean())
            ranked.append((score, trial, rows, x.copy()))
            if score > best_score:
                best_score, best_rows, best_x = score, rows, x.copy()
        ranked.sort(key=lambda item: item[0], reverse=True)
        elite = np.asarray([item[1] for item in ranked[:5]])
        mu = 0.72 * elite.mean(0) + 0.28 * mu
        sigma = np.maximum(0.72 * elite.std(0) + 0.28 * sigma, 0.025)
        print(generation + 1, "score", round(best_score, 5),
              "margins", [round(row["margin"], 4) for row in best_rows], flush=True)

    report = dict(
        method="bounded robust cross-entropy search with B(t)=0 inside the Ito SDE and no output filter",
        metric="synthetic NORM top-1 margin against frozen converted ensemble; not clinical accuracy",
        search_settings=TRAIN,
        held_out_settings="Tools/validate_presets.py SETTINGS",
        old_parameters=installed.tolist(),
        parameters=decode(category, best_x).tolist(),
        score=best_score,
        rows=best_rows,
        generations=generations,
        trials_per_generation=trials_per_generation,
    )
    path = P / "Evidence/standard_norm_optimization.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
