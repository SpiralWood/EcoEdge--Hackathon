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
        self.metrics = {"lane_counts": lanes, "total_cars": sum(lanes.values()),
                        "busiest_lane_count": max(lanes.values(), default=0)}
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
        self.metrics = {"waiting_by_lane": dict(queues), "tracked_waiting": len(waiting),
                        "longest_observed_wait_s": now - min(waiting.values(), default=now)}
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
