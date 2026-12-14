"""Simulate and analyze a Reliability Demonstration Test (RDT)"""
from __future__ import annotations

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from numpy.typing import NDArray
from scipy import stats

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

HOURS_PER_YEAR = 8760

def simulate_rdt(n_drives: int = 1000, test_hours: float = 2000, beta: float = 1.0,
                 eta: float = 2.5e6, seed: int = 42) -> tuple[FloatArray, BoolArray]:
    rng = np.random.default_rng(seed)
    life = eta * rng.weibull(beta, size=n_drives)
    failed = life <= test_hours
    hours = np.where(failed, life, test_hours)
    return hours, failed

def mtbf_lower_bound(hours: FloatArray, failed: BoolArray, confidence: float = 0.6) -> float:
    total_hours = hours.sum()
    r = int(failed.sum())
    return float(2 * total_hours / stats.chi2.ppf(confidence, 2 * r + 2))

def afr(mtbf_hours: float) -> float:
    return float(1 - np.exp(-HOURS_PER_YEAR / mtbf_hours))

def fit_weibull(hours: FloatArray, failed: BoolArray) -> tuple[float, float]:
    data = stats.CensoredData(uncensored=hours[failed], right=hours[~failed])
    beta, _loc, eta = stats.weibull_min.fit(data, floc=0)
    return float(beta), float(eta)

def fit_weibull_wrong(hours: FloatArray, failed: BoolArray) -> tuple[float, float]:
    beta, _loc, eta = stats.weibull_min.fit(hours[failed], floc=0)
    return float(beta), float(eta)

def plot_weibull(hours: FloatArray, failed: BoolArray, beta: float, eta: float,
                 path: str = "data/weibull_plot.png") -> None:
    n = len(hours)
    fail_times = np.sort(hours[failed])
    if len(fail_times) == 0:
        raise ValueError("no failures to plot")
    i = np.arange(1, len(fail_times) + 1)
    median_rank = (i - 0.3) / (n + 0.4)

    t = np.logspace(np.log10(fail_times.min()), np.log10(hours.max()), 200)
    cdf = 1 - np.exp(-(t / eta) ** beta)

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.scatter(fail_times, median_rank, label="failures (median rank)")
    ax.plot(t, cdf, label="fitted Weibull")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("hours")
    ax.set_ylabel("fraction failed")
    ax.set_title(f"beta={beta:.2f}, eta={eta:,.0f} h, {len(fail_times)} failures of {n}")
    ax.legend()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)

if __name__ == "__main__":
    print("Scenario A: healthy product")
    hours, failed = simulate_rdt()
    bound = mtbf_lower_bound(hours, failed, 0.6)
    print(f"    failures={failed.sum()} device-hours={hours.sum():,.0f}")
    print(f"    MTBF lower bound (60%) = {bound:,.0f} h AFR = {afr(bound):.2%}")

    print("Scenario B: bad NAND lot")
    hours, failed = simulate_rdt(beta=0.7, eta=2e5)
    beta, eta = fit_weibull(hours, failed)
    wrong_beta, wrong_eta = fit_weibull_wrong(hours, failed)
    print(f"    failures={failed.sum()}")
    print(f"    censored fit:   beta={beta:.2f} eta={eta:,.0f} h")
    print(f"    failures-only fit: beta={wrong_beta:.2f} eta={wrong_eta:,.0f} h (wrong)")
    plot_weibull(hours, failed, beta, eta)
    print("    saved data/weibull_plot.png")