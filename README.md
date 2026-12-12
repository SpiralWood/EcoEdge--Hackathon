# EcoEdge Twin | Shreeya’s handoff

## Yara — call the processing functions

| Controller state | Function | Scheduled interval |
| --- | --- | --- |
| Low | process_light(data) | 5 seconds |
| Congested | process_standard(data) | 2 seconds |
| Emergency | process_full(data) | 1 second |

Each function accepts one dictionary and returns the string Low, Congested, or Emergency. All three classify using queue_length and emergency_flag. Above 8 is Congested. Below 6 is Low. From 6 through 8 the previous normal state persists. Emergency overrides the queue. Immediately after Emergency clears, a queue of 8 or less returns Low. A fresh run starts Low.

Use a separate instance per twin and seed. If the controller checks every incoming record between scheduled processing calls, pass its previous state explicitly to preserve those decisions. The scheduler checks the emergency flag every simulated second so an emergency can trigger full processing immediately. Between normal updates the dashboard can hold the last published estimate.

    from processing_modes import ProcessingModes
    twin = ProcessingModes()
    data = {"time": 0, "lane_counts": [4, 5], "queue_length": 9,
            "emergency_flag": False, "ground_truth_state": "Congested", "vehicles": [{"id": i, "lane": int(i >= 4), "waiting": True}
                                                for i in range(9)]}
    state = twin.process_light(data, previous_state="Low")  # "Congested"

Direct imports of process_light, process_standard and process_full also work for one sequential run. Call reset() before the next independent run. Scheduling and simulation remain in the controller and simulator.

## Jana — one record per second

    {"time": 0, "lane_counts": {"north": 1, "south": 0}, "queue_length": 1, "emergency_flag": false, "ground_truth_state": "Low", "vehicles": [{"id": 17, "lane": "north", "waiting": true}]}

Use an integer time in seconds, nonnegative integer counts, and boolean flags. An ordered list or a dictionary of per-lane counts works in both light and standard modes. A single total can only support light mode. The proposed keys within vehicles are id (stable), lane, and waiting (boolean). Confirm these against the simulator’s first exported row. Ground truth is reserved for evaluation.

After a call, twin.metrics contains the latest mode’s observations: total vehicles in light mode, per-lane totals and busiest-lane count in standard, or waiting vehicles by lane and longest continuously observed wait in full. A gap in full observations resets the observed wait. The shared queue signal determines the published state in all modes, so accuracy differences on consistent data come from update timing.

## Reproduce the benchmark on a compatible Mac

From the unzipped folder, run:

    cc -dynamiclib process_energy.c -o process_energy.dylib
    python3 benchmark.py --energy --out new_mock_results.csv

To benchmark Jana’s trace, add --trace jana_rush.jsonl --scenario rush. Each line is one JSON record. Repeat for each scenario and combine the rows under one header. Without --energy, the benchmark records only timing and leaves energy blank. Choose a fresh output name for each run.

## Dalia — estimate processing energy from the logs

Use one CSV row per actual processing call with scenario,seed,twin,mode. Use baseline or adaptive for twin and light, standard or full for mode. Keep skipped updates out. If a controller invokes two modes at one timestamp, include both calls. Ensure both twins have complete logs for each scenario and seed. A missing baseline leaves the percentage blank.

    python3 energy_model.py calibration.csv calls.csv estimates.csv

mock_energy.csv is a development calibration. Replace it with measurements on Jana’s scenarios before reporting team results. The default carbon factor is 0.709 kg CO₂/kWh from the University of Sharjah’s SEWA electricity inventory for 2023. Override with --kg-per-kwh if the team selects another factor.

## Replay Jana’s CSV with Yara’s integrated controller

The CSV adapter fills a missing waiting flag with true for Jana’s queued-only vehicle list and preserves explicit booleans. Keep the simulator’s original ground_truth_state as the primary evaluation label across all threshold settings. With an independent label, disagreement in the 6–8 band can measure the effect of hysteresis. Record policy agreement separately if desired.

For each file, supply the scenario and seed from the actual filename or manifest. Example commands for Emergency Seed 1:

    python3 replay_csv.py emergency_seed_1.csv emergency 1 run_e1
    python3 benchmark.py --energy --trace run_e1/trace.jsonl --scenario emergency --out run_e1/calibration.csv
    python3 energy_model.py run_e1/calibration.csv run_e1/calls.csv run_e1/energy.csv

Compile the native energy helper first as described above. The replay uses Yara’s supplied 8/6 controller class, logs full baseline processing every second, and logs adaptive calls only when processed is true. selected_mode is converted to lowercase for the energy model. The 15-file study design comprises light, rush and emergency with five distinct seeds each. Verify the actual scenario/seed pairs against the exports. Across runs, compute overall savings from summed baseline and adaptive kWh.
