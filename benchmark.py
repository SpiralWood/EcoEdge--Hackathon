import argparse
import csv
import json
import platform
import random
import time
from pathlib import Path
import ctypes

from processing_modes import ProcessingModes


def mock_trace(scenario):
    count = {"light": 4, "rush": 40, "emergency": 12}[scenario]
    records = []
    for second in range(60):
        vehicles = [{"id": i + second // 8, "lane": (i + second // 8) % 4,
                     "waiting": (i + second // 8) % 3 != 0} for i in range(count)]
        records.append(dict(time=second, lane_counts=[count // 4] * 4,
                            queue_length=sum(v["waiting"] for v in vehicles),
                            emergency_flag=scenario == "emergency" and 20 <= second < 30,
                            vehicles=vehicles))
    return records


def benchmark(records, mode, duration, energy):
    def energy_nj():
        value = ctypes.c_uint64()
        if lib.read_process_energy(ctypes.byref(value)) != 0:
            raise RuntimeError("macOS process energy counter unavailable")
        return value.value

    if energy:
        lib = ctypes.CDLL(str(Path(__file__).with_name("process_energy.dylib").resolve()))
        lib.read_process_energy.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
        start_nj = energy_nj()
    started = time.perf_counter()
    cpu_start = time.process_time()
    calls = 0
    while time.perf_counter() - started < duration:
        # Fresh history on every replay of the intersection.
        process = getattr(ProcessingModes(), "process_" + mode)
        for row in records:
            process(row)
        calls += len(records)
    elapsed = time.perf_counter() - started
    cpu = time.process_time() - cpu_start
    kwh = ""
    if energy:
        delta_nj = energy_nj() - start_nj
        if delta_nj <= 0:
            raise RuntimeError("No positive energy reading")
        kwh = delta_nj / 3.6e15
    return calls, elapsed, cpu, kwh


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trace", type=Path, help="JSONL, one simulation per trace, increasing seconds")
    p.add_argument("--scenario", help="Name used in experiment logs")
    p.add_argument("--energy", action="store_true")
    p.add_argument("--seconds", type=float)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    duration = args.seconds if args.seconds is not None else (1.0 if args.energy else 0.25)
    if duration <= 0:
        p.error("Use a positive duration.")
    if args.trace:
        if not args.scenario:
            p.error("--trace requires --scenario")
        traces = {args.scenario: [json.loads(line) for line in args.trace.read_text().splitlines() if line.strip()]}
    else:
        traces = {s: mock_trace(s) for s in ("light", "rush", "emergency")}
    if any(not rows for rows in traces.values()):
        p.error("Empty trace")
    jobs = [(s, m, r) for s in traces for m in ("light", "standard", "full") for r in range(1, 6)]
    random.Random(19).shuffle(jobs)
    with args.out.open("x", newline="") as f:
        out = csv.writer(f)
        out.writerow(["source", "scenario", "mode", "repeat", "calls", "wall_s", "cpu_s",
                      "energy_kwh", "cpu_us_per_call", "platform", "python"])
        for scenario, mode, repeat in jobs:
            calls, wall, cpu, kwh = benchmark(traces[scenario], mode, duration, args.energy)
            out.writerow([str(args.trace or "mock"), scenario, mode, repeat, calls, wall, cpu,
                          kwh, cpu * 1e6 / calls, platform.machine(), platform.python_version()])
