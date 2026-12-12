
#This file runs in google colab
# Part 1: Processing Modes

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Thresholds:
    upper: int = 8
    lower: int = 6


class ProcessingModes:
    def __init__(self, thresholds=Thresholds()):
        self.thresholds = thresholds
        self.state = "Low"
        self.metrics = {}
        self.waiting_since = {}
        self.last_full_time = None

    def _classify(self, data, previous_state):
        previous = self.state if previous_state is None else previous_state
        if previous not in ("Low", "Congested", "Emergency"):
            raise ValueError("Unknown previous state")
        if data["emergency_flag"]:
            self.state = "Emergency"
        elif data["queue_length"] > self.thresholds.upper:
            self.state = "Congested"
        elif previous == "Congested" and data["queue_length"] >= self.thresholds.lower:
            self.state = "Congested"
        else:
            self.state = "Low"
        return self.state

    def process_light(self, data, previous_state=None):
        counts = data["lane_counts"]
        if isinstance(counts, Mapping):
            counts = counts.values()
        total = counts if isinstance(counts, int) else sum(counts)
        self.metrics = {"total_cars": total}
        return self._classify(data, previous_state)

    def process_standard(self, data, previous_state=None):
        counts = data["lane_counts"]
        if isinstance(counts, int):
            raise ValueError("Standard mode needs counts by lane, as a list or dictionary.")
        lanes = dict(counts) if isinstance(counts, Mapping) else dict(enumerate(counts))
        self.metrics = {
            "lane_counts": lanes,
            "total_cars": sum(lanes.values()),
            "busiest_lane_count": max(lanes.values(), default=0)
        }
        return self._classify(data, previous_state)

    def process_full(self, data, previous_state=None):
        now = data["time"]
        if self.last_full_time is not None and now <= self.last_full_time:
            raise ValueError("Start a fresh tracker per run and use increasing full-mode timestamps.")
        continuous = self.last_full_time == now - 1
        waiting = {}
        queues = Counter()
        for vehicle in data["vehicles"]:
            if vehicle["waiting"]:
                key = (vehicle["id"], vehicle["lane"])
                waiting[key] = self.waiting_since.get(key, now) if continuous else now
                queues[vehicle["lane"]] += 1
        self.last_full_time = now
        self.waiting_since = waiting
        self.metrics = {
            "waiting_by_lane": dict(queues),
            "tracked_waiting": len(waiting),
            "longest_observed_wait_s": now - min(waiting.values(), default=now)
        }
        return self._classify(data, previous_state)


_default = ProcessingModes()


def reset():
    global _default
    _default = ProcessingModes()


def process_light(data, previous_state=None):
    return _default.process_light(data, previous_state)


def process_standard(data, previous_state=None):
    return _default.process_standard(data, previous_state)


def process_full(data, previous_state=None):
    return _default.process_full(data, previous_state)

# Part 2: Adaptive Traffic Controller

class AdaptiveTrafficController:
    def __init__(self, congestion_threshold=8, hysteresis=2):
        self.high_threshold = congestion_threshold
        self.low_threshold = congestion_threshold - hysteresis

        self.current_state = "Low"

        self.processing = ProcessingModes(
            Thresholds(
                upper=self.high_threshold,
                lower=self.low_threshold
            )
        )

        self.last_processed_time = None
        self.last_processed_state = None
        self.last_processing_result = None


    def classify_state(self, queue_length, emergency_flag):
        if emergency_flag:
            self.current_state = "Emergency"
            return self.current_state

        if self.current_state == "Emergency":
            if queue_length > self.high_threshold:
                self.current_state = "Congested"
            else:
                self.current_state = "Low"

        if self.current_state == "Low":
            if queue_length > self.high_threshold:
                self.current_state = "Congested"
        elif self.current_state == "Congested":
            if queue_length < self.low_threshold:
                self.current_state = "Low"

        return self.current_state

    def process_data(self, data):
        sim_time = data.get("time", 0)
        lane_counts = data.get("lane_counts", 0)
        queue_length = data.get("queue_length", 0)
        emergency_flag = data.get("emergency_flag", False)

        if not isinstance(queue_length, (int, float)) or queue_length < 0:
            raise ValueError("Queue length must be a non-negative number")

        previous_state = self.current_state
        estimated_state = self.classify_state(queue_length, emergency_flag)


        if estimated_state == "Emergency":
            processing_mode = "Full"
            update_interval = 1.0

        elif estimated_state == "Congested":
            processing_mode = "Standard"
            update_interval = 2.0

        else:
            processing_mode = "Light"
            update_interval = 5.0

        should_process = (
            self.last_processed_time is None
            or estimated_state != self.last_processed_state
            or sim_time - self.last_processed_time >= update_interval
        )

        if should_process:
            if processing_mode == "Full":
                processing_result = self.processing.process_full(data, previous_state)

            elif processing_mode == "Standard":
                processing_result = self.processing.process_standard(data, previous_state)

            else:
                processing_result = self.processing.process_light(data, previous_state)

            self.last_processed_time = sim_time
            self.last_processed_state = estimated_state
            self.last_processing_result = processing_result

        else:
            processing_result = self.last_processing_result


        return {
            "time": sim_time,
            "estimated_state": estimated_state,
            "selected_mode": processing_mode,
            "update_interval_sec": update_interval,
            "processed": should_process,
            "last_processed_time": self.last_processed_time,
            "processing_result": processing_result,
            "metrics": self.processing.metrics.copy()
        }


# Part 3: Verification and Test Cases

if __name__ == "__main__":

    controller = AdaptiveTrafficController(
        congestion_threshold=8,
        hysteresis=2
    )

    scenarios = [
        (0, 4, False, "Low"),
        (1, 4, False, "Low"),
        (2, 5, False, "Low"),
        (3, 7, False, "Low"),
        (4, 7, False, "Low"),
        (5, 7, False, "Low"),
        (6, 10, False, "Congested"),
        (7, 9, False, "Congested"),
        (8, 7, False, "Congested"),
        (9, 7, True, "Emergency"),
        (10, 7, True, "Emergency"),
        (11, 5, False, "Low"),
        (12, 5, False, "Low")
    ]

    simulation_test_runs = []

    for t, queue, emergency, truth in scenarios:

        data = {
            "time": t,
            "lane_counts": [queue - queue // 2, queue // 2],
            "queue_length": queue,
            "emergency_flag": emergency,
            "ground_truth_state": truth,
            "vehicles": [
                {
                    "id": i,
                    "lane": i % 2,
                    "waiting": True
                }
                for i in range(queue)
            ]
        }

        simulation_test_runs.append(data)

    print("--- INTEGRATED ADAPTIVE CONTROLLER TEST ---")
    print()

    print(
        f"{'Time':<6} | "
        f"{'Queue':<6} | "
        f"{'Truth':<12} | "
        f"{'Prediction':<12} | "
        f"{'Mode':<10} | "
        f"{'Interval':<8} | "
        f"{'Processed':<10}"
    )

    print("-" * 90)

    correct_predictions = 0
    total_processing_calls = 0

    for run in simulation_test_runs:

        result = controller.process_data(run)

        if result["estimated_state"] == run["ground_truth_state"]:
            correct_predictions += 1

        if result["processed"]:
            total_processing_calls += 1

        print(
            f"{result['time']:<6} | "
            f"{run['queue_length']:<6} | "
            f"{run['ground_truth_state']:<12} | "
            f"{result['estimated_state']:<12} | "
            f"{result['selected_mode']:<10} | "
            f"{result['update_interval_sec']:<8} | "
            f"{str(result['processed']):<10}"
        )

    accuracy = correct_predictions / len(simulation_test_runs) * 100

    print()
    print("Classification accuracy:", accuracy, "%")
    print("Total simulation records:", len(simulation_test_runs))
    print("Total processing calls:", total_processing_calls)

# Part 4: Simulation Data Loader

import pandas as pd
import json
from google.colab import files

uploaded = files.upload()
filename = next(iter(uploaded))

def load_simulation_data(filename):
    df = pd.read_csv(filename, sep=None, engine="python")
    records = []

    for _, row in df.iterrows():

        vehicles = json.loads(row["vehicles"])

        for vehicle in vehicles:
            vehicle["waiting"] = True

        record = {
            "time": int(row["time"]),
            "lane_counts": json.loads(row["lane_counts"]),
            "queue_length": int(row["queue_length"]),
            "emergency_flag": str(row["emergency_flag"]).strip().lower() == "true",
            "ground_truth_state": row["ground_truth_state"],
            "vehicles": vehicles
        }

        records.append(record)

    return records

simulation_records = load_simulation_data(filename)

print("\nSimulation data loaded successfully!")
print("File:", filename)
print("Total records:", len(simulation_records))
print("First timestamp:", simulation_records[0]["time"])
print("Last timestamp:", simulation_records[-1]["time"])

print("\nExample record:")
print(simulation_records[0])

# Part 5: Integration Testing

controller = AdaptiveTrafficController(
    congestion_threshold=8,
    hysteresis=2
)

integration_results = []
correct_predictions = 0
processing_calls = 0
emergency_records = 0
correct_emergencies = 0

for record in simulation_records:

    result = controller.process_data(record)

    actual = record["ground_truth_state"]
    predicted = result["estimated_state"]

    if actual == predicted:
        correct_predictions += 1

    if result["processed"]:
        processing_calls += 1

    if actual == "Emergency":
        emergency_records += 1

        if predicted == "Emergency":
            correct_emergencies += 1

    integration_results.append({
        **result,
        "ground_truth_state": actual,
        "queue_length": record["queue_length"]
    })

total_records = len(simulation_records)
accuracy = correct_predictions / total_records * 100

baseline_calls = total_records
avoided_calls = baseline_calls - processing_calls
reduction = avoided_calls / baseline_calls * 100

print("INTEGRATION TEST RESULTS")
print("=" * 45)
print("Dataset:", filename)
print("Total records:", total_records)
print("Correct classifications:", correct_predictions)
print(f"Classification accuracy: {accuracy:.2f}%")
print("Baseline processing calls:", baseline_calls)
print("Adaptive processing calls:", processing_calls)
print("Avoided processing calls:", avoided_calls)
print(f"Processing call reduction: {reduction:.2f}%")
print("Correct emergency classifications:",
      correct_emergencies, "/", emergency_records)

results_df = pd.DataFrame(integration_results)

mismatches = results_df[
    results_df["estimated_state"] !=
    results_df["ground_truth_state"]
]

print("\nClassification differences:")
print(mismatches[[
    "time",
    "queue_length",
    "ground_truth_state",
    "estimated_state"
]].to_string(index=False))

# Part 6: Batch Testing

print("Upload all 15 simulation CSV files:")
batch_uploaded = files.upload()

batch_results = []

for csv_file in sorted(batch_uploaded.keys()):

    records = load_simulation_data(csv_file)

    controller = AdaptiveTrafficController(
        congestion_threshold=8,
        hysteresis=2
    )

    correct = 0
    calls = 0
    emergencies = 0
    correct_emergencies = 0

    for record in records:

        result = controller.process_data(record)

        if result["estimated_state"] == record["ground_truth_state"]:
            correct += 1

        if result["processed"]:
            calls += 1

        if record["ground_truth_state"] == "Emergency":
            emergencies += 1

            if result["estimated_state"] == "Emergency":
                correct_emergencies += 1

    total = len(records)

    batch_results.append({
        "Dataset": csv_file,
        "Records": total,
        "Correct": correct,
        "Accuracy (%)": round(correct / total * 100, 2),
        "Baseline Calls": total,
        "Adaptive Calls": calls,
        "Reduction (%)": round((total - calls) / total * 100, 2),
        "Emergency Records": emergencies,
        "Correct Emergencies": correct_emergencies
    })

batch_df = pd.DataFrame(batch_results)

print("\nBATCH TEST RESULTS")
print("=" * 60)
print(batch_df.to_string(index=False))

total_records = batch_df["Records"].sum()
total_correct = batch_df["Correct"].sum()
total_baseline = batch_df["Baseline Calls"].sum()
total_adaptive = batch_df["Adaptive Calls"].sum()
total_emergencies = batch_df["Emergency Records"].sum()
total_correct_emergencies = batch_df["Correct Emergencies"].sum()

print("\nOVERALL PERFORMANCE")
print("=" * 60)
print("Datasets tested:", len(batch_df))
print("Total records:", total_records)
print("Correct classifications:", total_correct)
print(f"Overall accuracy: {total_correct / total_records * 100:.2f}%")
print("Total baseline calls:", total_baseline)
print("Total adaptive calls:", total_adaptive)
print("Total avoided calls:", total_baseline - total_adaptive)
print(f"Overall processing call reduction: {(total_baseline - total_adaptive) / total_baseline * 100:.2f}%")
print("Correct emergency classifications:",
      total_correct_emergencies, "/", total_emergencies)

batch_df.to_csv("batch_testing_results.csv", index=False)
print("\nResults saved to batch_testing_results.csv")

# Part 7: Sensitivity Analysis

sensitivity_results = []

for threshold in [6, 8, 10]:

    total = 0
    correct = 0
    calls = 0
    emergencies = 0
    correct_emergencies = 0

    for csv_file in sorted(batch_uploaded.keys()):

        records = load_simulation_data(csv_file)

        controller = AdaptiveTrafficController(
            congestion_threshold=threshold,
            hysteresis=2
        )

        for record in records:

            result = controller.process_data(record)

            total += 1

            if result["estimated_state"] == record["ground_truth_state"]:
                correct += 1

            if result["processed"]:
                calls += 1

            if record["ground_truth_state"] == "Emergency":
                emergencies += 1

                if result["estimated_state"] == "Emergency":
                    correct_emergencies += 1

    sensitivity_results.append({
        "Upper Threshold": threshold,
        "Lower Threshold": threshold - 2,
        "Hysteresis": 2,
        "Total Records": total,
        "Correct Classifications": correct,
        "Accuracy (%)": round(correct / total * 100, 2),
        "Adaptive Calls": calls,
        "Reduction (%)": round((total - calls) / total * 100, 2),
        "Emergency Accuracy (%)": round(
            correct_emergencies / emergencies * 100, 2
        )
    })

sensitivity_df = pd.DataFrame(sensitivity_results)

print("SENSITIVITY ANALYSIS RESULTS")
print("=" * 60)
print(sensitivity_df.to_string(index=False))

sensitivity_df.to_csv(
    "sensitivity_analysis_results.csv",
    index=False
)

print("\nResults saved to sensitivity_analysis_results.csv")

# Part 8: Held Processing Result Evaluation

held_results = []

for threshold in [6, 8, 10]:

    total = 0
    estimated_correct = 0
    processing_correct = 0
    field_differences = 0
    processing_calls = 0
    emergencies = 0
    correct_emergencies = 0

    for csv_file in sorted(batch_uploaded.keys()):

        records = load_simulation_data(csv_file)

        controller = AdaptiveTrafficController(
            congestion_threshold=threshold,
            hysteresis=2
        )

        for record in records:

            result = controller.process_data(record)

            actual = record["ground_truth_state"]
            estimated = result["estimated_state"]
            held = result["processing_result"]

            total += 1

            if estimated == actual:
                estimated_correct += 1

            if held == actual:
                processing_correct += 1

            if estimated != held:
                field_differences += 1

            if result["processed"]:
                processing_calls += 1

            if actual == "Emergency":
                emergencies += 1

                if held == "Emergency":
                    correct_emergencies += 1

    held_results.append({
        "Upper Threshold": threshold,
        "Lower Threshold": threshold - 2,
        "Total Records": total,
        "Estimated Correct": estimated_correct,
        "Held Correct": processing_correct,
        "Estimated Accuracy (%)": round(
            estimated_correct / total * 100, 2
        ),
        "Held Accuracy (%)": round(
            processing_correct / total * 100, 2
        ),
        "Field Differences": field_differences,
        "Adaptive Calls": processing_calls,
        "Reduction (%)": round(
            (total - processing_calls) / total * 100, 2
        ),
        "Emergency Accuracy (%)": round(
            correct_emergencies / emergencies * 100, 2
        )
    })

held_df = pd.DataFrame(held_results)

print("HELD PROCESSING RESULT EVALUATION")
print("=" * 70)
print(held_df.to_string(index=False))

held_df.to_csv(
    "held_processing_evaluation.csv",
    index=False
)

print("\nResults saved to held_processing_evaluation.csv")
