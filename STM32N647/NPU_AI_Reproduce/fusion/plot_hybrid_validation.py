import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


HERE = Path(__file__).resolve().parent
REPORT = json.loads((HERE / "hybrid_validation_corrected.json").read_text(encoding="utf-8"))
rows = REPORT["held_out"]["rows"]
labels = ["NORM", "MI", "STTC", "CD", "HYP"]
means = []
minimums = []
for label in labels:
    margins = [row["target_margin"] for row in rows if row["category"] == label]
    means.append(float(np.mean(margins)))
    minimums.append(float(np.min(margins)))

figure, axis = plt.subplots(figsize=(8, 4.8))
x = np.arange(len(labels))
axis.bar(x - 0.18, means, width=0.36, label="mean target margin")
axis.bar(x + 0.18, minimums, width=0.36, label="minimum target margin")
axis.axhline(0.0, color="black", lw=0.8)
axis.set_xticks(x, labels)
axis.set_ylabel("Target probability minus largest non-target probability")
axis.set_title("Held-out AI + Ito closed-loop result: 45/45 agreements")
axis.grid(axis="y", alpha=0.25)
axis.legend()
figure.tight_layout()
figure.savefig(HERE.parent / "figures" / "09_hybrid_closed_loop.png", dpi=180)
