"""Train a compact conditional VAE beat generator for the Ito ECG engine.

The decoder is the deployable model.  It maps five class conditions plus an
eight-dimensional latent vector to a 12-lead, 32-phase-bin beat template.
Baseline correction is used only to prepare real training targets; deployed
outputs are emitted directly by the decoder and are not post-filtered.
"""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import random

import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import butter, find_peaks, sosfiltfilt
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset, WeightedRandomSampler


ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "retrained"
LABELS = ["NORM", "MI", "STTC", "CD", "HYP"]
LEADS = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]
PHASE_BINS = 32
LATENT = 8
SCALE_MV = 3.0


def set_seed(seed=20261210):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def baseline_locked_targets(records):
    sos = butter(4, 0.5, btype="highpass", fs=500, output="sos")
    return sosfiltfilt(sos, records.astype(np.float64), axis=-1).astype(np.float32)


def extract_beats(records, targets, record_indices):
    filtered = baseline_locked_targets(records[record_indices])
    beats, labels, owners = [], [], []
    for local, record_index in enumerate(record_indices):
        category = int(np.argmax(targets[record_index]))
        signal = filtered[local, 1]
        score = np.abs(signal - np.median(signal))
        prominence = max(0.06, float(np.percentile(score, 90)) * 0.28)
        peaks, _ = find_peaks(score, distance=175, prominence=prominence)
        peaks = peaks[(peaks > 300) & (peaks < 4700)]
        for i in range(1, len(peaks) - 1):
            previous, peak, following = peaks[i - 1:i + 2]
            left = 0.5 * (peak - previous)
            right = 0.5 * (following - peak)
            positions = peak + np.linspace(-left, right, PHASE_BINS, endpoint=False)
            base = np.arange(5000)
            beat = np.vstack([np.interp(positions, base, filtered[local, lead]) for lead in range(12)])
            # Training targets use an isoelectric endpoint line.  The deployed
            # decoder learns this convention; no equivalent runtime filter exists.
            endpoint = np.linspace(0.0, 1.0, PHASE_BINS, endpoint=False)
            trend = beat[:, :1] + (beat[:, -1:] - beat[:, :1]) * endpoint
            beat = np.clip(beat - trend, -SCALE_MV, SCALE_MV) / SCALE_MV
            if np.isfinite(beat).all() and float(np.max(np.abs(beat))) > 0.03:
                beats.append(beat.astype(np.float32))
                labels.append(category)
                owners.append(int(record_index))
    return np.stack(beats), np.asarray(labels, np.int64), np.asarray(owners, np.int64)


def record_split(targets):
    eligible = np.flatnonzero(targets.sum(axis=1) == 1)
    train, validation = [], []
    rng = np.random.default_rng(20261210)
    for category in range(5):
        group = eligible[np.argmax(targets[eligible], axis=1) == category].copy()
        rng.shuffle(group)
        count = max(1, int(round(0.2 * len(group))))
        validation.extend(group[:count].tolist())
        train.extend(group[count:].tolist())
    return np.asarray(train), np.asarray(validation)


class Encoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.body = nn.Sequential(nn.Linear(12 * PHASE_BINS + 5, 128), nn.ReLU(),
                                  nn.Linear(128, 64), nn.ReLU())
        self.mu = nn.Linear(64, LATENT)
        self.logvar = nn.Linear(64, LATENT)

    def forward(self, beat, condition):
        hidden = self.body(torch.cat((beat.flatten(1), condition), dim=1))
        return self.mu(hidden), self.logvar(hidden)


class Decoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.network = nn.Sequential(nn.Linear(LATENT + 5, 32), nn.ReLU(),
                                     nn.Linear(32, 64), nn.ReLU(),
                                     nn.Linear(64, 12 * PHASE_BINS))

    def forward(self, decoder_input):
        return self.network(decoder_input).reshape(-1, 12, PHASE_BINS)


class CVAE(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder, self.decoder = Encoder(), Decoder()

    def forward(self, beat, condition):
        mu, logvar = self.encoder(beat, condition)
        latent = mu + torch.exp(0.5 * logvar) * torch.randn_like(mu)
        return self.decoder(torch.cat((condition, latent), dim=1)), mu, logvar


def one_hot(labels):
    return torch.nn.functional.one_hot(labels, 5).float()


def losses(prediction, target, mu, logvar, beta):
    waveform = torch.mean((prediction - target) ** 2)
    derivative = torch.mean(((prediction[:, :, 1:] - prediction[:, :, :-1])
                             - (target[:, :, 1:] - target[:, :, :-1])) ** 2)
    endpoint = torch.mean(prediction[:, :, (0, -1)] ** 2)
    kl = -0.5 * torch.mean(1 + logvar - mu.square() - logvar.exp())
    total = waveform + 0.30 * derivative + 0.08 * endpoint + beta * kl
    return total, waveform, derivative, kl


def evaluate(model, beats, labels):
    model.eval()
    with torch.no_grad():
        x = torch.from_numpy(beats)
        c = one_hot(torch.from_numpy(labels))
        mu, _ = model.encoder(x, c)
        reconstructed = model.decoder(torch.cat((c, mu), 1))
        mse = torch.mean((reconstructed - x) ** 2).item()
        derivative = torch.mean(((reconstructed[:, :, 1:] - reconstructed[:, :, :-1])
                                 - (x[:, :, 1:] - x[:, :, :-1])) ** 2).item()
    return mse, derivative


def export_and_check(decoder):
    decoder.eval()
    model_path = OUT / "ai_ito_beat_decoder.onnx"
    example = torch.zeros(1, LATENT + 5)
    torch.onnx.export(decoder, example, model_path, input_names=["condition_latent"],
                      output_names=["beat_template"], opset_version=17,
                      dynamic_axes=None, do_constant_folding=True, dynamo=False)
    import onnxruntime as ort
    session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(91)
    test = rng.normal(size=(1, LATENT + 5)).astype(np.float32)
    with torch.no_grad():
        expected = decoder(torch.from_numpy(test)).numpy()
    actual = session.run(None, {"condition_latent": test})[0]
    maximum = float(np.max(np.abs(expected - actual)))
    if maximum > 2e-6:
        raise RuntimeError(f"ONNX parity failed: {maximum}")
    return model_path, maximum


def plot_samples(model, validation_beats, validation_labels):
    model.eval()
    rng = np.random.default_rng(2026)
    figure, axes = plt.subplots(5, 2, figsize=(12, 12), sharex=True)
    with torch.no_grad():
        for category in range(5):
            real = validation_beats[validation_labels == category]
            axes[category, 0].plot(real[:, 1].mean(axis=0) * SCALE_MV, color="#333333")
            condition = np.zeros((8, 5), np.float32); condition[:, category] = 1
            latent = rng.normal(size=(8, LATENT)).astype(np.float32)
            inp = torch.from_numpy(np.concatenate((condition, latent), axis=1))
            generated = model.decoder(inp).numpy() * SCALE_MV
            for item in generated:
                axes[category, 1].plot(item[1], alpha=0.45)
            axes[category, 0].set_ylabel(LABELS[category] + " / mV")
    axes[0, 0].set_title("validation real mean, lead II")
    axes[0, 1].set_title("AI-generated templates, lead II")
    figure.tight_layout()
    figure.savefig(OUT / "ai_generator_validation.png", dpi=160)
    plt.close(figure)


def plot_history(history):
    epochs = [item["epoch"] for item in history]
    figure, axes = plt.subplots(2, 1, figsize=(9, 7), sharex=True)
    axes[0].plot(epochs, [item["loss"] for item in history], label="training total loss")
    axes[0].plot(epochs, [item["validation_mse"] for item in history], label="validation MSE")
    axes[0].set_ylabel("Loss")
    axes[0].legend()
    axes[0].grid(alpha=0.25)
    axes[1].plot(epochs, [item["derivative"] for item in history], label="training derivative loss")
    axes[1].plot(epochs, [item["validation_derivative"] for item in history],
                 label="validation derivative MSE")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Derivative loss")
    axes[1].legend()
    axes[1].grid(alpha=0.25)
    figure.tight_layout()
    figure.savefig(OUT / "training_curve.png", dpi=180)
    plt.close(figure)


def main():
    set_seed(); OUT.mkdir(parents=True, exist_ok=True)
    package = np.load(ROOT / "Samples" / "fold9_raw_128.npz")
    records, targets = package["raw_mv"], package["targets"]
    train_records, validation_records = record_split(targets)
    train_beats, train_labels, train_owners = extract_beats(records, targets, train_records)
    val_beats, val_labels, val_owners = extract_beats(records, targets, validation_records)
    counts = np.bincount(train_labels, minlength=5)
    sample_weights = 1.0 / counts[train_labels]
    sampler = WeightedRandomSampler(sample_weights, len(sample_weights), replacement=True,
                                    generator=torch.Generator().manual_seed(20261210))
    dataset = TensorDataset(torch.from_numpy(train_beats), torch.from_numpy(train_labels))
    loader = DataLoader(dataset, batch_size=64, sampler=sampler)
    model = CVAE()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1.5e-3, weight_decay=1e-4)
    best, best_state, history = float("inf"), None, []
    for epoch in range(240):
        model.train(); totals = []
        beta = min(2.0e-3, 2.0e-3 * (epoch + 1) / 60)
        for beat, label in loader:
            condition = one_hot(label)
            prediction, mu, logvar = model(beat, condition)
            loss, waveform, derivative, kl = losses(prediction, beat, mu, logvar, beta)
            optimizer.zero_grad(); loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            optimizer.step(); totals.append((loss.item(), waveform.item(), derivative.item(), kl.item()))
        validation_mse, validation_derivative = evaluate(model, val_beats, val_labels)
        mean = np.mean(totals, axis=0)
        history.append(dict(epoch=epoch + 1, loss=float(mean[0]), waveform=float(mean[1]),
                            derivative=float(mean[2]), kl=float(mean[3]),
                            validation_mse=validation_mse,
                            validation_derivative=validation_derivative))
        if validation_mse < best:
            best = validation_mse
            best_state = {key: value.detach().clone() for key, value in model.state_dict().items()}
        if (epoch + 1) % 40 == 0:
            print(epoch + 1, "validation_mse", round(validation_mse, 6), flush=True)
    model.load_state_dict(best_state)
    plot_history(history)
    torch.save(dict(model=model.state_dict(), labels=LABELS, latent=LATENT,
                    phase_bins=PHASE_BINS, scale_mv=SCALE_MV), OUT / "ai_ito_cvae.pt")
    model_path, parity = export_and_check(model.decoder)
    plot_samples(model, val_beats, val_labels)
    np.savez_compressed(OUT / "beat_dataset_split.npz", train_beats=train_beats,
                        train_labels=train_labels, train_owners=train_owners,
                        validation_beats=val_beats, validation_labels=val_labels,
                        validation_owners=val_owners)
    validation_mse, validation_derivative = evaluate(model, val_beats, val_labels)
    report = dict(
        model="conditional variational beat decoder combined with Ito phase dynamics",
        training_source="Samples/fold9_raw_128.npz development subset",
        clinical_claim=False,
        labels=LABELS,
        train_records=len(train_records), validation_records=len(validation_records),
        train_beats=len(train_beats), validation_beats=len(val_beats),
        train_record_class_counts=np.bincount(np.argmax(targets[train_records], 1), minlength=5).tolist(),
        validation_record_class_counts=np.bincount(np.argmax(targets[validation_records], 1), minlength=5).tolist(),
        validation_beat_class_counts=np.bincount(val_labels, minlength=5).tolist(),
        validation_mse_normalized=validation_mse,
        validation_derivative_mse=validation_derivative,
        output_scale_mv=SCALE_MV,
        latent_dimensions=LATENT, phase_bins=PHASE_BINS,
        parameters=sum(parameter.numel() for parameter in model.decoder.parameters()),
        onnx_parity_max_abs=parity,
        onnx_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
        baseline_contract="training targets baseline-corrected; deployed decoder has no output filter",
        split_contract="record-level stratified split; no record shared between train and validation",
        limitations="128-record development subset, not a clinical generative validation",
        history=history,
    )
    (OUT / "training_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("train_beats", "validation_beats",
          "validation_mse_normalized", "parameters", "onnx_parity_max_abs")}, indent=2))


if __name__ == "__main__":
    main()
