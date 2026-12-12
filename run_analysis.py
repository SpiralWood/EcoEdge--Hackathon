import csv
import ctypes
import platform
import random
import re
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from processing_modes import ProcessingModes
from team_controller import AdaptiveTrafficController
from replay_csv import load_records

OUT = Path("results")
OUT.mkdir(exist_ok=True)
lib = ctypes.CDLL(str(Path("process_energy.dylib").resolve()))
lib.read_process_energy.argtypes = [ctypes.POINTER(ctypes.c_uint64)]


def counter():
    value = ctypes.c_uint64()
    if lib.read_process_energy(ctypes.byref(value)):
        raise RuntimeError("macOS process energy unavailable")
    return value.value


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def run(rows, mode):
    if mode == "adaptive":
        fn = AdaptiveTrafficController().process_data
    else:
        fn = getattr(ProcessingModes(), "process_" + mode)
    for row in rows:
        fn(row)


def measure(rows, mode):
    run(rows, mode)
    batches = 0
    start = time.perf_counter()
    cpu = time.process_time()
    energy = counter()
    while time.perf_counter() - start < 0.25:
        run(rows, mode)
        batches += 1
    joules = (counter() - energy) / 1e9
    cpu = time.process_time() - cpu
    assert joules > 0 and batches > 0
    return dict(replays=batches, wall_s=time.perf_counter()-start,
                cpu_s=cpu, joules=joules, joules_per_trace=joules/batches,
                cpu_us_per_record=cpu*1e6/(batches*len(rows)))


def main():
    traces = {}
    with zipfile.ZipFile("outputs.zip") as z, TemporaryDirectory() as tmp:
        for member in z.namelist():
            match = re.fullmatch(r"outputs/(light|rush|emergency)_seed_([1-5])\.csv", member)
            if match:
                key = match[1], int(match[2])
                assert key not in traces
                path = Path(tmp)/"trace.csv"
                path.write_bytes(z.read(member))
                traces[key] = list(load_records(path))
    assert len(traces) == 15
    performance = {}
    for key, rows in traces.items():
        assert len(rows) == 300 and all(b["time"]==a["time"]+1 for a,b in zip(rows,rows[1:]))
        calls = Counter()
        controller = AdaptiveTrafficController()
        correct = emergencies = emergency_correct = 0
        for row in rows:
            res = controller.process_data(row)
            assert res["estimated_state"] == res["processing_result"]
            correct += res["processing_result"] == row["ground_truth_state"]
            emergencies += row["ground_truth_state"] == "Emergency"
            emergency_correct += res["processing_result"] == row["ground_truth_state"] == "Emergency"
            if res["processed"]:
                calls[res["selected_mode"].lower()] += 1
        performance[key] = dict(records=len(rows),correct=correct,emergencies=emergencies,
                                emergency_correct=emergency_correct,adaptive_calls=calls.total(),
                                light_calls=calls["light"],standard_calls=calls["standard"],full_calls=calls["full"])
    jobs = [(k,m,r) for k in traces for m in ("light","standard","full","adaptive") for r in range(1,6)]
    random.Random(19).shuffle(jobs)
    raw = []; costs = defaultdict(list)
    for (scenario,seed),mode,repeat in jobs:
        result = measure(traces[scenario,seed],mode)
        raw.append(dict(scenario=scenario,seed=seed,mode=mode,repeat=repeat,**result))
        costs[scenario,seed,mode].append(result["joules_per_trace"])
    save("raw_benchmarks.csv",raw)
    calibration = []
    for (scenario, seed, mode), energies in sorted(costs.items()):
        if mode == "adaptive":
            continue
        n = len(traces[scenario,seed])
        cpu = [r["cpu_us_per_record"] for r in raw
               if (r["scenario"], r["seed"], r["mode"]) == (scenario, seed, mode)]
        calibration.append(dict(scenario=scenario,seed=seed,mode=mode,
                                median_energy_uJ_per_call=median(energies)*1e6/n,
                                median_cpu_us_per_call=median(cpu)))
    save("mode_calibration.csv", calibration)
    per_run = []
    for (scenario,seed), perf in sorted(performance.items()):
        base = median(costs[scenario,seed,"full"])
        adaptive = median(costs[scenario,seed,"adaptive"])
        modeled = sum(perf[m+"_calls"]*median(costs[scenario,seed,m])/perf["records"]
                      for m in ("light","standard","full"))
        per_run.append(dict(scenario=scenario,seed=seed,**perf,baseline_J=base,adaptive_J=adaptive,
                            modeled_processing_J=modeled))
    save("per_seed.csv",per_run)
    summary=[]
    for scenario in ["light","rush","emergency","overall"]:
        rows=[r for r in per_run if scenario=="overall" or r["scenario"]==scenario]
        base=sum(r["baseline_J"] for r in rows)
        adaptive=sum(r["adaptive_J"] for r in rows)
        summary.append(dict(scenario=scenario,baseline_mJ=base*1e3,adaptive_mJ=adaptive*1e3,
                            energy_saved_pct=100*(1-adaptive/base),baseline_ug_CO2=base*0.709e9/3.6e6,
                            adaptive_ug_CO2=adaptive*0.709e9/3.6e6,saved_ug_CO2=(base-adaptive)*0.709e9/3.6e6,
                            adaptive_calls=sum(r["adaptive_calls"] for r in rows)))
    save("summary.csv",summary)
    print(platform.platform(),platform.python_version())
    print((OUT/"summary.csv").read_text())


if __name__=="__main__":
    main()
