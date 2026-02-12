# AP Shaco Clear Optimizer (Machine Learning + Visuals)

This project builds a lightweight machine learning pipeline to optimize **AP Shaco jungle clear setups** in League of Legends.

## What it does

- Generates synthetic clear-time data from a gameplay-inspired simulator.
- Trains a regularized linear regression model (implemented from scratch in pure Python).
- Searches across route and setup combinations to find the fastest predicted clear.
- Produces visual outputs as SVG files.

## Run

```bash
python shaco_clear_optimizer.py
```

## Outputs

After running, check the `artifacts/` directory:

- `report.md` – summary of best setup and learned features.
- `predicted_vs_actual.svg` – model quality scatter plot.
- `top_setups.svg` – ranked top predicted setups.
