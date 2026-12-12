"""
Controls:
    1 = Light traffic
    2 = Rush hour
    3 = Emergency scenario
    SPACE = Pause / resume
    UP / DOWN = Change simulation speed
    S = Save the current run to CSV
    R = Restart current scenario
    ESC = Quit

This is a simplified four-approach intersection model:
- Lane 1: North approach
- Lane 2: South approach
- Lane 3: East approach
- Lane 4: West approach
- North/South green for the first 30 seconds of each 60-second cycle
- East/West green for the next 30 seconds
- One vehicle per green approach can pass each simulated second
- Emergency scenario: an emergency vehicle appears in Lane 1 at t=60 s
  and receives priority service while the emergency is active.

The simulation produces one data record per simulated second.
"""

import csv
import json
import random
from collections import deque
from pathlib import Path

import pygame


# ----------------------------- CONFIGURATION -----------------------------

WIDTH, HEIGHT = 1200, 760
FPS = 60

SIMULATION_DURATION = 300
CYCLE_SECONDS = 60
GREEN_SECONDS = 30

UPPER_THRESHOLD = 8
LOWER_THRESHOLD = 6

LANES = {
    "Lane_1": "North",
    "Lane_2": "South",
    "Lane_3": "East",
    "Lane_4": "West",
}

SCENARIOS = {
    "light": {
        "name": "Light traffic",
        "arrival_probability": 0.05,
        "emergency": False,
    },
    "rush": {
        "name": "Rush hour",
        "arrival_probability": 0.30,
        "emergency": False,
    },
    "emergency": {
        "name": "Emergency response",
        "arrival_probability": 0.12,
        "emergency": True,
    },
}

OUTPUT_DIR = Path("outputs")
OUTPUT_DIR.mkdir(exist_ok=True)


# -SIMULATION-

class Vehicle:
    def __init__(self, vehicle_id, lane, emergency=False):
        self.vehicle_id = vehicle_id
        self.lane = lane
        self.wait_s = 0
        self.emergency = emergency


class IntersectionSimulation:
    def __init__(self, scenario_key="rush", seed=1):
        if scenario_key not in SCENARIOS:
            raise ValueError(f"Unknown scenario: {scenario_key}")

        self.scenario_key = scenario_key
        self.settings = SCENARIOS[scenario_key]
        self.rng = random.Random(seed)
        self.seed = seed
        self.time = 0
        self.next_vehicle_id = 1
        self.queues = {lane: deque() for lane in LANES}
        self.records = []
        self.finished = False
        self.last_served = []

    def green_lanes(self, second=None):
        """Return the two approaches that have a green signal."""
        if second is None:
            second = self.time
        phase = second % CYCLE_SECONDS
        if phase < GREEN_SECONDS:
            return ["Lane_1", "Lane_2"]
        return ["Lane_3", "Lane_4"]

    def add_vehicle(self, lane, emergency=False):
        vehicle = Vehicle(
            self.next_vehicle_id,
            lane,
            emergency=emergency,
        )
        self.next_vehicle_id += 1
        self.queues[lane].append(vehicle)
        return vehicle

    def current_emergency_flag(self):
        if not self.settings["emergency"]:
            return False
        return 60 <= self.time < 75

    def ground_truth_state(self, queue_length, emergency_flag):
        if emergency_flag:
            return "Emergency"
        if queue_length > UPPER_THRESHOLD:
            return "Congested"
        return "Low"

    def step(self):
        """Advance the model by one simulated second and return its record."""
        if self.finished:
            return None

        emergency_flag = self.current_emergency_flag()

        # 1. Generate normal arrivals.
        arrival_p = self.settings["arrival_probability"]
        for lane in LANES:
            if self.rng.random() < arrival_p:
                self.add_vehicle(lane)

        # 2. Serve vehicles on green approaches.
        green = self.green_lanes(self.time)
        served_now = []

        for lane in green:
            if self.queues[lane]:
                served_now.append(self.queues[lane].popleft())

        # 3. Emergency priority: Lane 1 can release one emergency vehicle
        #    while the emergency is active, even if its normal signal is red.
        #    The emergency vehicle is inserted after normal service below,
        #    so it cannot disappear in the same second it is created.
        if emergency_flag:
            emergency_waiting = next(
                (v for v in self.queues["Lane_1"] if v.emergency),
                None,
            )
            if emergency_waiting is not None:
                self.queues["Lane_1"].remove(emergency_waiting)
                served_now.append(emergency_waiting)

        # Insert the emergency vehicle at t=60 after this second's service.
        # It will be present in the t=60 data record and can be served from
        # the next simulated second onward.
        if self.settings["emergency"] and self.time == 60:
            self.add_vehicle("Lane_1", emergency=True)

        # 4. Increase waiting time for all vehicles still waiting.
        for queue in self.queues.values():
            for vehicle in queue:
                vehicle.wait_s += 1

        self.last_served = served_now

        # 5. Record the state after arrivals and service.
        lane_counts = {
            lane: len(self.queues[lane])
            for lane in LANES
        }
        queue_length = sum(lane_counts.values())

        vehicles = []
        for lane, queue in self.queues.items():
            for vehicle in queue:
                vehicles.append({
                    "id": vehicle.vehicle_id,
                    "lane": lane,
                    "wait_s": vehicle.wait_s,
                    "emergency": vehicle.emergency,
                })

        record = {
            "time": self.time,
            "lane_counts": lane_counts,
            "queue_length": queue_length,
            "emergency_flag": emergency_flag,
            "ground_truth_state": self.ground_truth_state(
                queue_length, emergency_flag
            ),
            "vehicles": vehicles,
        }
        self.records.append(record)

        self.time += 1
        if self.time >= SIMULATION_DURATION:
            self.finished = True

        return record

    def save_csv(self):
        """Save one row per simulated second."""
        filename = OUTPUT_DIR / f"{self.scenario_key}_seed_{self.seed}.csv"
        if not self.records:
            return filename

        fieldnames = [
            "time",
            "lane_counts",
            "queue_length",
            "emergency_flag",
            "ground_truth_state",
            "vehicles",
        ]

        with filename.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            for record in self.records:
                row = record.copy()
                row["lane_counts"] = json.dumps(row["lane_counts"])
                row["vehicles"] = json.dumps(row["vehicles"])
                writer.writerow(row)

        return filename


# -DRAWING-

def draw_text(surface, text, x, y, font, color=(240, 240, 240)):
    surface.blit(font.render(str(text), True, color), (x, y))


def vehicle_color(vehicle):
    return (235, 70, 65) if vehicle.emergency else (70, 160, 235)


def draw_vehicle(surface, vehicle, lane, index):
    """Draw a queued vehicle in the approach lane."""
    color = vehicle_color(vehicle)
    if lane == "Lane_1":          # North: moving down
        rect = pygame.Rect(480, 184 - index * 31, 34, 23)
    elif lane == "Lane_2":        # South: moving up
        rect = pygame.Rect(570, 493 + index * 31, 34, 23)
    elif lane == "Lane_3":        # East: moving left
        rect = pygame.Rect(662 + index * 31, 300, 23, 34)
    else:                         # West: moving right
        rect = pygame.Rect(355 - index * 31, 390, 23, 34)

    pygame.draw.rect(surface, color, rect, border_radius=5)
    pygame.draw.rect(surface, (25, 25, 25), rect, 2, border_radius=5)

    if lane in ("Lane_1", "Lane_2"):
        pygame.draw.rect(surface, (190, 220, 235),
                         (rect.x + 7, rect.y + 4, 20, 6), border_radius=2)
    else:
        pygame.draw.rect(surface, (190, 220, 235),
                         (rect.x + 4, rect.y + 7, 6, 20), border_radius=2)


def draw_signal(surface, center, is_green):
    housing = pygame.Rect(center[0] - 13, center[1] - 29, 26, 58)
    pygame.draw.rect(surface, (35, 35, 35), housing, border_radius=7)
    red = (80, 30, 30) if is_green else (235, 55, 50)
    green = (40, 190, 85) if is_green else (25, 75, 40)
    pygame.draw.circle(surface, red, (center[0], center[1] - 13), 7)
    pygame.draw.circle(surface, green, (center[0], center[1] + 13), 7)


def draw_intersection(screen, simulation, fonts):
    screen.fill((38, 105, 65))

    # Roads.
    pygame.draw.rect(screen, (62, 65, 70), (410, 0, 280, HEIGHT))
    pygame.draw.rect(screen, (62, 65, 70), (0, 240, WIDTH, 280))

    # Road edges and lane markings.
    pygame.draw.line(screen, (220, 220, 220), (410, 0), (410, HEIGHT), 3)
    pygame.draw.line(screen, (220, 220, 220), (690, 0), (690, HEIGHT), 3)
    pygame.draw.line(screen, (220, 220, 220), (0, 240), (WIDTH, 240), 3)
    pygame.draw.line(screen, (220, 220, 220), (0, 520), (WIDTH, 520), 3)

    # Dashed lane markings.
    for y in range(0, HEIGHT, 42):
        pygame.draw.line(screen, (205, 205, 205), (550, y), (550, y + 20), 2)
    for x in range(0, WIDTH, 42):
        pygame.draw.line(screen, (205, 205, 205), (x, 380), (x + 20, 380), 2)

    # Stop lines.
    pygame.draw.line(screen, (245, 245, 245), (410, 220), (690, 220), 5)
    pygame.draw.line(screen, (245, 245, 245), (410, 540), (690, 540), 5)
    pygame.draw.line(screen, (245, 245, 245), (390, 240), (390, 520), 5)
    pygame.draw.line(screen, (245, 245, 245), (710, 240), (710, 520), 5)

    # Approach labels.
    draw_text(screen, "NORTH - LANE 1", 420, 12, fonts["small"])
    draw_text(screen, "SOUTH - LANE 2", 420, 720, fonts["small"])
    draw_text(screen, "WEST - LANE 4", 15, 205, fonts["small"])
    draw_text(screen, "EAST - LANE 3", 930, 535, fonts["small"])

    green_lanes = simulation.green_lanes()
    ns_green = "Lane_1" in green_lanes
    ew_green = "Lane_3" in green_lanes

    # Traffic lights for the two signal groups.
    draw_signal(screen, (720, 205), ns_green)
    draw_signal(screen, (380, 555), ew_green)
    draw_text(screen, "N/S", 740, 185, fonts["tiny"])
    draw_text(screen, "E/W", 345, 570, fonts["tiny"])

    # Queued vehicles.
    for lane, queue in simulation.queues.items():
        for index, vehicle in enumerate(queue):
            draw_vehicle(screen, vehicle, lane, index)

    # Center of intersection.
    draw_text(screen, "4-WAY", 505, 345, fonts["medium"], (210, 210, 210))
    draw_text(screen, "INTERSECTION", 475, 375, fonts["small"], (210, 210, 210))

    # Information panel.
    panel_x, panel_y, panel_w, panel_h = 820, 25, 355, 690
    pygame.draw.rect(screen, (24, 28, 34),
                     (panel_x, panel_y, panel_w, panel_h), border_radius=14)
    pygame.draw.rect(screen, (95, 105, 115),
                     (panel_x, panel_y, panel_w, panel_h), 2, border_radius=14)

    x = panel_x + 22
    y = panel_y + 20
    draw_text(screen, "ECOEDGE TWIN", x, y, fonts["large"], (100, 210, 245))
    y += 48
    draw_text(screen, f"Scenario: {simulation.settings['name']}",
              x, y, fonts["small"])
    y += 30
    draw_text(screen, f"Time: {min(simulation.time, SIMULATION_DURATION)} / "
                      f"{SIMULATION_DURATION} s", x, y, fonts["medium"])
    y += 35

    phase = simulation.time % CYCLE_SECONDS
    phase_remaining = (GREEN_SECONDS - phase) if phase < GREEN_SECONDS else (
        CYCLE_SECONDS - phase
    )
    signal_text = "NORTH/SOUTH GREEN" if ns_green else "EAST/WEST GREEN"
    draw_text(screen, f"Signal: {signal_text}", x, y, fonts["small"],
              (100, 220, 130))
    y += 26
    draw_text(screen, f"Phase changes in: {phase_remaining} s",
              x, y, fonts["tiny"])
    y += 38

    draw_text(screen, "QUEUE BY APPROACH", x, y, fonts["medium"])
    y += 32
    for lane, direction in LANES.items():
        count = len(simulation.queues[lane])
        draw_text(screen, f"{lane} ({direction}): {count} vehicles",
                  x, y, fonts["small"])
        y += 27

    total = sum(len(q) for q in simulation.queues.values())
    y += 8
    pygame.draw.line(screen, (90, 95, 105), (x, y), (panel_x + panel_w - 20, y), 1)
    y += 18
    draw_text(screen, f"TOTAL QUEUE: {total}", x, y, fonts["medium"],
              (255, 220, 100))
    y += 38

    emergency_active = simulation.current_emergency_flag()
    state = simulation.ground_truth_state(total, emergency_active)
    state_color = {
        "Low": (100, 220, 130),
        "Congested": (255, 185, 70),
        "Emergency": (255, 90, 85),
    }[state]
    draw_text(screen, f"Traffic state: {state}", x, y, fonts["medium"], state_color)
    y += 33
    draw_text(screen, f"Emergency active: {'YES' if emergency_active else 'NO'}",
              x, y, fonts["small"],
              (255, 90, 85) if emergency_active else (190, 195, 200))
    y += 42

    draw_text(screen, "MODEL SETTINGS", x, y, fonts["medium"])
    y += 30
    draw_text(screen, f"Congestion threshold: queue > {UPPER_THRESHOLD}",
              x, y, fonts["tiny"])
    y += 23
    draw_text(screen, f"Recovery threshold: queue < {LOWER_THRESHOLD}",
              x, y, fonts["tiny"])
    y += 34

    draw_text(screen, "CONTROLS", x, y, fonts["medium"])
    y += 27
    draw_text(screen, "1 / 2 / 3  Change scenario", x, y, fonts["tiny"])
    y += 21
    draw_text(screen, "SPACE  Pause / resume", x, y, fonts["tiny"])
    y += 21
    draw_text(screen, "UP / DOWN  Change speed", x, y, fonts["tiny"])
    y += 21
    draw_text(screen, "S  Save CSV     R  Restart", x, y, fonts["tiny"])
    y += 29

    if simulation.finished:
        draw_text(screen, "SIMULATION COMPLETE", x, y, fonts["small"],
                  (100, 220, 130))
    else:
        draw_text(screen, "Blue = normal vehicle | Red = emergency",
                  x, y, fonts["tiny"], (190, 195, 200))



def main():
    pygame.init()
    pygame.display.set_caption("EcoEdge Twin - Intersection Simulation")
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    clock = pygame.time.Clock()

    fonts = {
        "large": pygame.font.SysFont("arial", 29, bold=True),
        "medium": pygame.font.SysFont("arial", 21, bold=True),
        "small": pygame.font.SysFont("arial", 16),
        "tiny": pygame.font.SysFont("arial", 13),
    }

    scenario_key = "rush"
    seed = 5
    simulation = IntersectionSimulation(scenario_key, seed)

    paused = False
    seconds_per_step = 0.25
    accumulator = 0.0
    running = True
    last_saved_message = ""

    while running:
        dt = clock.tick(FPS) / 1000.0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False

                elif event.key == pygame.K_SPACE:
                    paused = not paused

                elif event.key == pygame.K_UP:
                    seconds_per_step = max(0.05, seconds_per_step / 1.5)

                elif event.key == pygame.K_DOWN:
                    seconds_per_step = min(2.0, seconds_per_step * 1.5)

                elif event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                    scenario_key = {
                        pygame.K_1: "light",
                        pygame.K_2: "rush",
                        pygame.K_3: "emergency",
                    }[event.key]
                    simulation = IntersectionSimulation(scenario_key, seed)
                    accumulator = 0.0
                    last_saved_message = ""

                elif event.key == pygame.K_r:
                    simulation = IntersectionSimulation(scenario_key, seed)
                    accumulator = 0.0
                    last_saved_message = ""

                elif event.key == pygame.K_s:
                    path = simulation.save_csv()
                    last_saved_message = f"Saved: {path}"

        if not paused and not simulation.finished:
            accumulator += dt
            while accumulator >= seconds_per_step:
                simulation.step()
                accumulator -= seconds_per_step

        draw_intersection(screen, simulation, fonts)

        status = "PAUSED" if paused else (
            "COMPLETE" if simulation.finished else "RUNNING"
        )
        status_surface = fonts["small"].render(
            f"{status} | {1 / seconds_per_step:.1f} simulated steps/sec",
            True, (255, 255, 255)
        )
        screen.blit(status_surface, (20, 20))

        if last_saved_message:
            draw_text(screen, last_saved_message, 20, 48, fonts["small"],
                      (255, 230, 120))

        pygame.display.flip()

    if simulation.records:
        saved_path = simulation.save_csv()
        print(f"Saved {len(simulation.records)} records to: {saved_path}")

    pygame.quit()


if __name__ == "__main__":
    main()
