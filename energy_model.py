import argparse
import csv
from collections import defaultdict
from math import isfinite
from statistics import median


def estimate(calibration, calls, grid_factor):
    if not isfinite(grid_factor) or grid_factor < 0:
        raise ValueError("Grid factor must be finite and nonnegative.")
    samples = defaultdict(list)
    for row in calibration:
        cost = float(row["energy_kwh"]) / int(row["calls"])
        if not isfinite(cost) or cost <= 0:
            raise ValueError("Invalid energy calibration")
        samples[row["scenario"], row["mode"]].append(cost)
    costs = {key: median(values) for key, values in samples.items()}
    totals = defaultdict(float)
    for row in calls:
        group = (row["scenario"], row["seed"], row["twin"])
        totals[group] += costs[row["scenario"], row["mode"]]
    for (scenario, seed, twin), kwh in sorted(totals.items()):
        baseline = totals.get((scenario, seed, "baseline"))
        yield [scenario, seed, twin, kwh, kwh * grid_factor,
               100 * (1 - kwh / baseline) if baseline else ""]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("calibration", "calls", "output"):
        p.add_argument(name)
    p.add_argument("--kg-per-kwh", type=float, default=0.709)
    args = p.parse_args()
    with open(args.calibration) as cal, open(args.calls) as logs:
        rows = list(estimate(csv.DictReader(cal), csv.DictReader(logs), args.kg_per_kwh))
    with open(args.output, "x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["scenario", "seed", "twin", "estimated_kwh", "estimated_kg_co2",
                         "percent_saved_vs_baseline"])
        writer.writerows(rows)
