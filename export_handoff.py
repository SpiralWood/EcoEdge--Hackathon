import csv
import zipfile
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from replay_csv import load_records
from processing_modes import ProcessingModes
from team_controller import AdaptiveTrafficController

OUT = Path("results")
FACTOR = 0.709


def write(name, rows):
    with (OUT / name).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def energy_row(scenario, seed, baseline, adaptive):
    baseline_kg = baseline * FACTOR
    adaptive_kg = adaptive * FACTOR
    return dict(scenario=scenario, seed=seed, baseline_kWh=baseline, adaptive_kWh=adaptive,
                baseline_kg_CO2=baseline_kg, adaptive_kg_CO2=adaptive_kg,
                saved_kWh=baseline-adaptive, saved_kg_CO2=baseline_kg-adaptive_kg,
                energy_saved_pct=100*(1-adaptive/baseline),
                CO2_saved_pct=100*(1-adaptive_kg/baseline_kg))


def main():
    logs = {"baseline": [], "adaptive": []}
    energies = []
    with (OUT / "per_seed.csv").open() as stream:
        seeds = list(csv.DictReader(stream))
    with zipfile.ZipFile("outputs.zip") as archive, TemporaryDirectory() as tmp:
        for row in seeds:
            scenario, seed = row["scenario"], row["seed"]
            path = Path(tmp) / "trace.csv"
            path.write_bytes(archive.read(f"outputs/{scenario}_seed_{seed}.csv"))
            baseline = ProcessingModes()
            controller = AdaptiveTrafficController()
            counts = Counter()
            for data in load_records(path):
                common = dict(scenario=scenario, seed=seed, time_s=data["time"],
                              queue_length=data["queue_length"], ground_truth_state=data["ground_truth_state"])
                logs["baseline"].append(dict(**common, mode="full", processing_result=baseline.process_full(data)))
                outcome = controller.process_data(data)
                if outcome["processed"]:
                    mode = outcome["selected_mode"].lower()
                    counts[mode] += 1
                    logs["adaptive"].append(dict(**common, mode=mode, processing_result=outcome["processing_result"]))
            for mode in ("light","standard","full"):
                assert counts[mode] == int(row[mode+"_calls"])
            energies.append(energy_row(scenario, seed, float(row["baseline_J"])/3.6e6,
                                       float(row["adaptive_J"])/3.6e6))
    assert len(energies)==15 and len(logs["baseline"])==4500 and len(logs["adaptive"])==1423
    for twin, rows in logs.items():
        write(twin+"_call_log.csv", rows)
    write("energy_CO2_per_seed.csv", energies)
    totals = []
    for name in ("light","rush","emergency","overall"):
        group = [r for r in energies if r["scenario"]==name or name=="overall"]
        totals.append(energy_row(name,"all",sum(r["baseline_kWh"] for r in group),
                                 sum(r["adaptive_kWh"] for r in group)))
    write("energy_CO2_totals.csv",totals)
    print(totals[-1])


if __name__ == "__main__":
    main()
