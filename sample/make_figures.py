"""Draw the three sample figures from synthetic numbers.

Every number here is invented (fixed random seed); none describes a real
structure, site or test. The script also prints the values used in the
tables of manuscript.qmd and in the sample supplementary material.

Requires numpy and matplotlib (not needed by the engine itself):
    python sample/make_figures.py
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

SEED = 7
OUT = Path(__file__).parent / "figures"
STAMP = "SYNTHETIC DATA - for demonstration only"
SERIES = {"S1": (0.15, 1.5), "S2": (0.22, 1.4), "S3": (0.10, 1.6), "S4": (0.18, 1.5)}


def _stamp(ax, y: float) -> None:
    """Label inside the plot area, right-aligned at height y (axes fraction)."""
    ax.text(0.98, y, STAMP, transform=ax.transAxes, ha="right", va="center",
            fontsize=10, color="#C62828", weight="bold",
            bbox={"facecolor": "white", "edgecolor": "#C62828", "boxstyle": "round"})


def feature_ranking(rng: np.random.Generator) -> list[tuple[str, float]]:
    names = [f"feature_{c}" for c in "ABCDEFGHIJ"]
    scores = np.sort(rng.uniform(0.2, 3.0, size=10))[::-1].round(2)
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ax.barh(names[::-1], scores[::-1], color="#1F3864")
    ax.set_xlabel("Separation score (synthetic, arbitrary units)")
    ax.set_title("Ten synthetic features ranked by separation score")
    _stamp(ax, 0.1)
    fig.tight_layout()
    fig.savefig(OUT / "fig1_feature_ranking.png", dpi=200)
    plt.close(fig)
    return list(zip(names, scores.tolist()))


def frequency_curves(rng: np.random.Generator) -> dict[str, tuple[float, float]]:
    sd = np.linspace(0, 0.6, 7)
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    drops: dict[str, tuple[float, float]] = {}
    for name, (a, b) in SERIES.items():
        ratio = 1 - a * sd**b + rng.normal(0, 0.004, sd.size)
        ax.plot(sd, ratio, marker="o", label=f"{name} (a = {a}, b = {b})")
        samples = 100 * a * 0.5**b + rng.normal(0, 0.4, 200)
        drops[name] = (round(float(samples.mean()), 1), round(float(samples.std()), 1))
    ax.set_xlabel("Scour depth ratio S/D (synthetic)")
    ax.set_ylabel("Normalised frequency f1/f0")
    ax.set_title("Synthetic frequency curves from Eq. (1)")
    ax.legend(fontsize=8, loc="lower left")
    _stamp(ax, 0.9)
    fig.tight_layout()
    fig.savefig(OUT / "fig2_pi6_sign_reversal.png", dpi=200)
    plt.close(fig)
    return drops


def monitoring_series(rng: np.random.Generator) -> float:
    days = np.arange(24 * 30)
    signal = 1.0 + 0.02 * np.sin(2 * np.pi * days / 365) + rng.normal(0, 0.01, days.size)
    signal[days >= 15 * 30] *= 0.95  # 5 % step change inserted at month 15
    mean30 = np.convolve(signal, np.ones(30) / 30, mode="same")
    fig, ax = plt.subplots(figsize=(6.5, 3.2))
    ax.plot(days / 30, signal, color="0.7", lw=0.6, label="daily value")
    ax.plot(days[15:-15] / 30, mean30[15:-15], color="black", lw=1.4, label="30-day mean")
    ax.axvline(15, color="#C62828", ls="--", lw=1, label="inserted step change")
    ax.set_xlabel("Month (synthetic)")
    ax.set_ylabel("Normalised feature")
    ax.set_title("Synthetic 24-month monitoring series")
    ax.legend(fontsize=8, loc="lower left")
    _stamp(ax, 0.9)
    fig.tight_layout()
    fig.savefig(OUT / "fig6_field_coherence_timeseries.png", dpi=200)
    plt.close(fig)
    before = signal[(days >= 12 * 30) & (days < 15 * 30)].mean()
    after = signal[(days >= 15 * 30) & (days < 18 * 30)].mean()
    return round(float(100 * (after - before) / before), 1)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(SEED)
    ranking = feature_ranking(rng)
    drops = frequency_curves(rng)
    step = monitoring_series(rng)
    print("Feature ranking:", ranking)
    print("Frequency drop at S/D = 0.5 (mean %, sd %):", drops)
    print("Step change, 3-month means around month 15 (%):", step)


if __name__ == "__main__":
    main()
