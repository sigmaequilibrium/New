#!/usr/bin/env python3
"""Machine-learning assisted AP Shaco clear optimizer with SVG visualizations.

This script:
1. Builds synthetic clear-time samples for AP Shaco jungle routes.
2. Trains a regularized linear model (implemented from scratch).
3. Searches for the best opening clear setup.
4. Writes visual artifacts (SVG) and a markdown report.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

OUTPUT_DIR = Path("artifacts")
SEED = 42


@dataclass(frozen=True)
class ClearConfig:
    route: str
    leash_seconds: float
    prep_boxes: int
    ability_haste: int
    smite_camp_index: int
    start_side: str


ROUTES = {
    "RedKrugsRaptorsWolvesBlueGromp": ["Red", "Krugs", "Raptors", "Wolves", "Blue", "Gromp"],
    "BlueGrompWolvesRaptorsRedKrugs": ["Blue", "Gromp", "Wolves", "Raptors", "Red", "Krugs"],
    "RedRaptorsWolvesBlueGrompKrugs": ["Red", "Raptors", "Wolves", "Blue", "Gromp", "Krugs"],
    "BlueWolvesRaptorsRedKrugsGromp": ["Blue", "Wolves", "Raptors", "Red", "Krugs", "Gromp"],
}

CAMP_BASE = {
    "Red": 24.0,
    "Blue": 24.0,
    "Krugs": 30.0,
    "Raptors": 20.0,
    "Wolves": 18.0,
    "Gromp": 23.0,
}

TRAVEL = {
    ("Red", "Krugs"): 4.0,
    ("Krugs", "Raptors"): 5.5,
    ("Raptors", "Wolves"): 6.0,
    ("Wolves", "Blue"): 4.0,
    ("Blue", "Gromp"): 3.0,
    ("Blue", "Wolves"): 4.0,
    ("Wolves", "Raptors"): 6.0,
    ("Raptors", "Red"): 4.5,
    ("Red", "Krugs"): 4.0,
    ("Krugs", "Gromp"): 9.0,
    ("Red", "Raptors"): 4.5,
    ("Gromp", "Krugs"): 9.0,
    ("Gromp", "Blue"): 3.0,
    ("Krugs", "Red"): 4.0,
}


def camp_time(camp: str, config: ClearConfig, idx: int) -> float:
    haste_factor = 1.0 - (config.ability_haste / 220.0)
    haste_factor = max(0.75, haste_factor)

    box_bonus = min(config.prep_boxes, 3) * (2.4 if camp in {"Red", "Blue", "Krugs"} else 1.5)
    leash_bonus = min(config.leash_seconds, 7.0) * (0.7 if idx == 0 else 0.0)
    smite_bonus = 5.5 if idx == config.smite_camp_index else 0.0

    base = CAMP_BASE[camp]
    shiv_spike = 1.5 if idx >= 2 else 0.0
    time_taken = (base - box_bonus - leash_bonus - smite_bonus - shiv_spike) * haste_factor

    if camp == "Krugs":
        time_taken += 2.0
    if camp == "Raptors":
        time_taken -= 1.4

    return max(time_taken, 7.5)


def true_clear_time(config: ClearConfig) -> float:
    camps = ROUTES[config.route]
    total = 0.0
    for i, camp in enumerate(camps):
        total += camp_time(camp, config, i)
        if i < len(camps) - 1:
            total += TRAVEL.get((camps[i], camps[i + 1]), 6.0)

    # Side pressure and small variance in in-game interaction.
    if config.start_side == "Blue":
        total -= 1.1
    else:
        total -= 0.5
    return total


def with_noise(value: float, rng: random.Random) -> float:
    return value + rng.uniform(-2.0, 2.0)


def feature_names() -> list[str]:
    names = [
        "bias",
        "leash_seconds",
        "prep_boxes",
        "ability_haste",
        "smite_camp_index",
        "start_side_blue",
        "leash_x_boxes",
        "haste_x_boxes",
    ]
    names.extend([f"route_{r}" for r in ROUTES])
    return names


def featurize(config: ClearConfig) -> list[float]:
    route_one_hot = [1.0 if config.route == route else 0.0 for route in ROUTES]
    start_blue = 1.0 if config.start_side == "Blue" else 0.0
    return [
        1.0,
        config.leash_seconds,
        float(config.prep_boxes),
        float(config.ability_haste),
        float(config.smite_camp_index),
        start_blue,
        config.leash_seconds * config.prep_boxes,
        config.ability_haste * config.prep_boxes,
        *route_one_hot,
    ]


def transpose(m: list[list[float]]) -> list[list[float]]:
    return [list(col) for col in zip(*m)]


def matmul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    out = [[0.0 for _ in range(len(b[0]))] for _ in range(len(a))]
    for i in range(len(a)):
        for k in range(len(b)):
            aik = a[i][k]
            for j in range(len(b[0])):
                out[i][j] += aik * b[k][j]
    return out


def invert(matrix: list[list[float]]) -> list[list[float]]:
    n = len(matrix)
    aug = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(matrix)]

    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-10:
            raise ValueError("Matrix is singular")
        aug[col], aug[pivot] = aug[pivot], aug[col]

        factor = aug[col][col]
        for j in range(2 * n):
            aug[col][j] /= factor

        for r in range(n):
            if r == col:
                continue
            f = aug[r][col]
            for j in range(2 * n):
                aug[r][j] -= f * aug[col][j]

    return [row[n:] for row in aug]


def fit_ridge_regression(x: list[list[float]], y: list[float], l2: float = 1.0) -> list[float]:
    xt = transpose(x)
    xtx = matmul(xt, x)
    for i in range(len(xtx)):
        xtx[i][i] += l2
    xtx_inv = invert(xtx)
    y_col = [[v] for v in y]
    xty = matmul(xt, y_col)
    weights_col = matmul(xtx_inv, xty)
    return [row[0] for row in weights_col]


def predict(weights: list[float], x: Iterable[float]) -> float:
    return sum(w * xi for w, xi in zip(weights, x))


def mae(y_true: list[float], y_pred: list[float]) -> float:
    return sum(abs(a - b) for a, b in zip(y_true, y_pred)) / len(y_true)


def train_model(rng: random.Random) -> tuple[list[float], list[tuple[ClearConfig, float, float]]]:
    samples: list[tuple[ClearConfig, float]] = []
    for _ in range(650):
        cfg = ClearConfig(
            route=rng.choice(list(ROUTES.keys())),
            leash_seconds=rng.uniform(0.0, 8.0),
            prep_boxes=rng.randint(1, 4),
            ability_haste=rng.randint(0, 40),
            smite_camp_index=rng.randint(0, 5),
            start_side=rng.choice(["Blue", "Red"]),
        )
        samples.append((cfg, with_noise(true_clear_time(cfg), rng)))

    rng.shuffle(samples)
    split = int(len(samples) * 0.8)
    train, test = samples[:split], samples[split:]

    x_train = [featurize(cfg) for cfg, _ in train]
    y_train = [y for _, y in train]
    weights = fit_ridge_regression(x_train, y_train, l2=2.5)

    test_preds = [predict(weights, featurize(cfg)) for cfg, _ in test]
    test_actuals = [y for _, y in test]
    evaluation = list(zip((cfg for cfg, _ in test), test_actuals, test_preds))

    print(f"Test MAE: {mae(test_actuals, test_preds):.2f} seconds")
    return weights, evaluation


def optimize(weights: list[float]) -> tuple[ClearConfig, float, float, list[tuple[ClearConfig, float]]]:
    best_cfg: ClearConfig | None = None
    best_pred = float("inf")
    ranking: list[tuple[ClearConfig, float]] = []

    for route in ROUTES:
        for leash in [0.0, 2.0, 4.0, 6.0, 8.0]:
            for boxes in [1, 2, 3, 4]:
                for haste in [0, 10, 20, 30, 40]:
                    for smite_idx in range(6):
                        for side in ["Blue", "Red"]:
                            cfg = ClearConfig(route, leash, boxes, haste, smite_idx, side)
                            pred = predict(weights, featurize(cfg))
                            ranking.append((cfg, pred))
                            if pred < best_pred:
                                best_pred = pred
                                best_cfg = cfg

    assert best_cfg is not None
    ranking.sort(key=lambda t: t[1])
    true_best = true_clear_time(best_cfg)
    return best_cfg, best_pred, true_best, ranking[:8]


def save_svg_scatter(path: Path, evaluation: list[tuple[ClearConfig, float, float]]) -> None:
    width, height, pad = 720, 480, 60
    actual = [a for _, a, _ in evaluation]
    pred = [p for _, _, p in evaluation]
    min_v = min(actual + pred) - 2
    max_v = max(actual + pred) + 2

    def scale(v: float) -> float:
        return pad + (v - min_v) / (max_v - min_v) * (width - 2 * pad)

    points = []
    for _, a, p in evaluation:
        x = scale(a)
        y = height - scale(p) + pad
        points.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="#7c3aed" opacity="0.7"/>')

    diag_start = scale(min_v)
    diag_end = scale(max_v)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#0b1020"/>
<text x="{width/2}" y="30" fill="#e2e8f0" font-size="20" text-anchor="middle">AP Shaco Clear Model: Predicted vs Actual</text>
<line x1="{pad}" y1="{height-pad}" x2="{width-pad}" y2="{height-pad}" stroke="#94a3b8"/>
<line x1="{pad}" y1="{height-pad}" x2="{pad}" y2="{pad}" stroke="#94a3b8"/>
<line x1="{diag_start}" y1="{height-diag_start+pad}" x2="{diag_end}" y2="{height-diag_end+pad}" stroke="#22d3ee" stroke-dasharray="6 4"/>
{''.join(points)}
<text x="{width/2}" y="{height-12}" fill="#cbd5e1" text-anchor="middle">Actual clear time (s)</text>
<text x="20" y="{height/2}" fill="#cbd5e1" transform="rotate(-90,20,{height/2})" text-anchor="middle">Predicted clear time (s)</text>
</svg>'''
    path.write_text(svg)


def save_svg_ranking(path: Path, top_ranked: list[tuple[ClearConfig, float]]) -> None:
    width, height = 880, 480
    bar_h = 40
    start_y = 70
    min_pred = min(v for _, v in top_ranked)
    max_pred = max(v for _, v in top_ranked)

    def bar_width(v: float) -> float:
        if math.isclose(max_pred, min_pred):
            return 600.0
        return 300 + (max_pred - v) / (max_pred - min_pred) * 320

    rows = []
    for idx, (cfg, v) in enumerate(top_ranked):
        y = start_y + idx * (bar_h + 8)
        w = bar_width(v)
        label = f"{idx+1}. {cfg.route} | boxes={cfg.prep_boxes} | leash={cfg.leash_seconds:.0f}s | haste={cfg.ability_haste}"
        rows.append(
            f'<rect x="260" y="{y}" width="{w:.1f}" height="{bar_h}" rx="6" fill="#334155"/>'
            f'<text x="20" y="{y+26}" fill="#e2e8f0" font-size="14">{label}</text>'
            f'<text x="{260+w-8:.1f}" y="{y+26}" fill="#67e8f9" font-size="13" text-anchor="end">{v:.2f}s</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#020617"/>
<text x="{width/2}" y="34" fill="#f8fafc" font-size="21" text-anchor="middle">Top 8 Predicted AP Shaco Clear Setups</text>
{''.join(rows)}
</svg>'''
    path.write_text(svg)


def write_report(path: Path, best_cfg: ClearConfig, pred: float, true_time: float, weights: list[float]) -> None:
    names = feature_names()
    feature_pairs = sorted(zip(names, weights), key=lambda t: abs(t[1]), reverse=True)
    lines = [
        "# AP Shaco Clear Optimisation Report",
        "",
        "## Best configuration found",
        f"- **Route**: `{best_cfg.route}`",
        f"- **Start side**: `{best_cfg.start_side}`",
        f"- **Leash seconds**: `{best_cfg.leash_seconds}`",
        f"- **Prep boxes**: `{best_cfg.prep_boxes}`",
        f"- **Ability haste**: `{best_cfg.ability_haste}`",
        f"- **Smite camp index**: `{best_cfg.smite_camp_index}`",
        f"- **Predicted clear time**: `{pred:.2f}s`",
        f"- **Physics-simulated clear time**: `{true_time:.2f}s`",
        "",
        "## Strongest learned feature weights (absolute value)",
    ]
    for name, w in feature_pairs[:8]:
        lines.append(f"- `{name}`: {w:.4f}")

    lines.extend(
        [
            "",
            "## Visuals",
            "- `artifacts/predicted_vs_actual.svg`",
            "- `artifacts/top_setups.svg`",
        ]
    )
    path.write_text("\n".join(lines))


def main() -> None:
    rng = random.Random(SEED)
    OUTPUT_DIR.mkdir(exist_ok=True)

    weights, evaluation = train_model(rng)
    best_cfg, pred, true_time, top_ranked = optimize(weights)

    save_svg_scatter(OUTPUT_DIR / "predicted_vs_actual.svg", evaluation)
    save_svg_ranking(OUTPUT_DIR / "top_setups.svg", top_ranked)
    write_report(OUTPUT_DIR / "report.md", best_cfg, pred, true_time, weights)

    print("Best configuration:")
    print(best_cfg)
    print(f"Predicted time: {pred:.2f}s | Simulated time: {true_time:.2f}s")
    print(f"Artifacts written to: {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
