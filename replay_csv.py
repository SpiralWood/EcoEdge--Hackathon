import argparse
import csv
import json
from pathlib import Path
from team_controller import AdaptiveTrafficController


def load_records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        header = f.readline()
        f.seek(0)
        sep = csv.Sniffer().sniff(header, delimiters=",;\t").delimiter
        for row in csv.DictReader(f, delimiter=sep):
            vehicles = json.loads(row["vehicles"])
            for vehicle in vehicles:
                # Jana's list contains queued vehicles only. Preserve explicit observations.
                vehicle.setdefault("waiting", True)
                if not isinstance(vehicle["waiting"], bool):
                    raise ValueError("Vehicle waiting must be a JSON boolean")
            flag = row["emergency_flag"].strip().lower()
            if flag not in ("true", "false", "1", "0"):
                raise ValueError("Unexpected emergency_flag")
            yield dict(time=int(row["time"]), lane_counts=json.loads(row["lane_counts"]),
                       queue_length=int(row["queue_length"]), emergency_flag=flag in ("true", "1"),
                       ground_truth_state=row["ground_truth_state"], vehicles=vehicles)


def replay(path, scenario, seed, output):
    records = list(load_records(path))
    if not records or any(b["time"] != a["time"] + 1 for a, b in zip(records, records[1:])):
        raise ValueError("Expected a nonempty trace with consecutive one-second records")
    controller = AdaptiveTrafficController()
    calls = []
    for row in records:
        result = controller.process_data(row)
        calls.append([scenario, seed, "baseline", "full", row["time"]])
        if result["processed"]:
            calls.append([scenario, seed, "adaptive", result["selected_mode"].lower(), row["time"]])
    output.mkdir(parents=True, exist_ok=False)
    with (output / "calls.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["scenario", "seed", "twin", "mode", "time"])
        writer.writerows(calls)
    with (output / "trace.jsonl").open("w") as f:
        for row in records:
            print(json.dumps(row), file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv_path", type=Path)
    p.add_argument("scenario", choices=["light", "rush", "emergency"])
    p.add_argument("seed", type=int)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    replay(args.csv_path, args.scenario, args.seed, args.output)
