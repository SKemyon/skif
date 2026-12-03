import locale
import time
locale.setlocale(locale.LC_ALL, 'C')
import numpy as np
import subprocess
import os
from epics import caget, caput, caget_many
import json
import matplotlib.pyplot as plt


def avg_proces(nearest1, nearest2, nearest3, dx0, dx1, dx2):

    xs = np.asarray(
        [nearest1, nearest2, nearest3],
        dtype=float
    )

    ys = np.vstack([
        np.asarray(dx0, dtype=float),
        np.asarray(dx1, dtype=float),
        np.asarray(dx2, dtype=float),
    ])
    if not np.all(np.isfinite(xs)):
        raise ValueError("Опорный BPM содержит NaN или inf")
    x_mean = xs.mean()
    dx = xs - x_mean
    denom = np.sum(dx**2)

    if denom < 1e-12:
        raise ValueError(
            "Недостаточный разброс координат опорного BPM"
        )
    valid = np.all(np.isfinite(ys), axis=0)
    ys = ys[:, valid]
    print(
        f"Исправных BPM: {np.count_nonzero(valid)} "
        f"из {len(valid)}"
    )
    if ys.shape[1] < 2:
        raise RuntimeError(
            "Недостаточно исправных BPM для расчёта"
        )
    y_mean = ys.mean(axis=0)
    k = np.sum(
        dx[:, None] * (ys - y_mean),
        axis=0
    ) / denom
    b = y_mean - k * x_mean
    finite = np.isfinite(k) & np.isfinite(b)
    k = k[finite]
    b = b[finite]
    if k.size < 2:
        raise RuntimeError("Недостаточно корректных прямых")
    s = np.sqrt(1.0 + k**2)
    A = np.column_stack((
        k / s,
        -1.0 / s
    ))
    rhs = -b / s
    result, residuals, rank, singular_values = np.linalg.lstsq(
        A, rhs, rcond=None
    )
    if rank < 2:
        raise RuntimeError(
            "Прямые не позволяют однозначно определить "
            "обе координаты"
        )
    x0, y0 = result
    return x0, y0


def load_orbit_pvs(config_path):
    """Извлекает из JSON имена BPM и соответствующие PV для орбиты."""
    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    bpm_dict = cfg["bpm"]
    bpm_names = list(bpm_dict.keys())
    pv_x = [bpm_dict[b]["orbit_h"] for b in bpm_names]
    pv_y = [bpm_dict[b]["orbit_v"] for b in bpm_names]
    pv_i = [bpm_dict[b]["orbit_curr"] for b in bpm_names]
    units = cfg.get("constants", {}).get("orbit_units", "")
    return bpm_names, pv_x, pv_y, pv_i, units


def plot_orbit(bpm_names, x, y, i, units=""):
    """Строит графики X, Y и тока по всем BPM."""
    idx = np.arange(len(bpm_names))
    labels = [b.replace(".", "_") for b in bpm_names]
    fig, axes = plt.subplots(3, 1, figsize=(14, 9), sharex=True)
    ax = axes[0]
    ax.plot(idx, x, "o-", color="tab:blue", label="X")
    ax.set_ylabel(f"X, {units}" if units else "X")
    ax.grid(True, alpha=0.3)
    ax.set_title("Орбита пучка по BPM")
    ax.legend()
    ax = axes[1]
    ax.plot(idx, y, "s-", color="tab:red", label="Y")
    ax.set_ylabel(f"Y, {units}" if units else "Y")
    ax.grid(True, alpha=0.3)
    ax.legend()
    ax = axes[2]
    ax.plot(idx, i, "^-", color="tab:green", label="Intensity")
    ax.set_ylabel("I, у.е.")
    ax.set_xlabel("Номер BPM")
    ax.grid(True, alpha=0.3)
    ax.legend()
    axes[-1].set_xticks(idx)
    axes[-1].set_xticklabels(labels, rotation=60, ha="right", fontsize=8)
    fig.tight_layout()
    plt.show()







