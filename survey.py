"""Pure survey-grid and movement logic; kept independent of Tkinter for testing."""

import math
import time


def valid_position(position):
    return (isinstance(position, (tuple, list)) and len(position) == 3 and
            all(isinstance(value, (int, float)) and math.isfinite(value)
                for value in position))


class WaypointGrid:
    def __init__(self, width, length, height, spacing):
        self.configure(width, length, height, spacing)

    def configure(self, width, length, height, spacing):
        values = (float(width), float(length), float(height), float(spacing))
        if any(value < 0 for value in values[:3]) or values[3] <= 0:
            raise ValueError("room dimensions must be non-negative and spacing positive")
        self.dimensions = values[:3]
        self.spacing = values[3]
        self.waypoints = []
        for x in self._axis(width):
            for y in self._axis(length):
                for z in self._axis(height):
                    self.waypoints.append({"id": f"wp-{len(self.waypoints)+1:04d}",
                                           "position": (x, y, z), "visited": False})

    def _axis(self, size):
        size = float(size)
        values = []
        current = 0.0
        while current < size - 1e-9:
            values.append(round(current, 6))
            current += self.spacing
        if not values or abs(values[-1] - size) > 1e-9:
            values.append(round(size, 6))
        return values

    @property
    def visited_count(self):
        return sum(item["visited"] for item in self.waypoints)

    @property
    def remaining_count(self):
        return len(self.waypoints) - self.visited_count

    def next_target(self, position=None):
        candidates = [item for item in self.waypoints if not item["visited"]]
        if not candidates:
            return None
        if not valid_position(position):
            return candidates[0]
        return min(candidates, key=lambda item: distance(position, item["position"]))

    def mark(self, waypoint_id):
        for item in self.waypoints:
            if item["id"] == waypoint_id:
                if item["visited"]:
                    return False
                item["visited"] = True
                return True
        return False


def distance(a, b):
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def interpolate_idw(points, values, queries, power=2, min_distance=0.08):
    """Estimate values at query points with inverse-distance weighting."""
    if len(points) != len(values):
        raise ValueError("points and values must have equal length")
    if not points:
        return []
    if power <= 0 or min_distance <= 0:
        raise ValueError("power and minimum distance must be positive")
    estimates = []
    for query in queries:
        exact = [float(value) for point, value in zip(points, values)
                 if distance(query, point) < min_distance]
        if exact:
            estimates.append(sum(exact) / len(exact))
            continue
        weights = []
        for point in points:
            d = distance(query, point)
            weights.append(1.0 / max(d, min_distance) ** power)
        estimates.append(sum(w * float(v) for w, v in zip(weights, values)) / sum(weights))
    return estimates


def floor_levels(rows):
    return sorted({round(float(row["z"]), 2) for row in rows})


def rows_on_floor(rows, floor):
    if floor is None:
        return list(rows)
    return [row for row in rows if round(float(row["z"]), 2) == float(floor)]


def guidance(current, target):
    if not valid_position(current) or not valid_position(target):
        return {"distance_m": None, "direction": "Tracking unavailable", "suggested_distance_m": None}
    delta = tuple(float(t) - float(c) for c, t in zip(current, target))
    components = [(abs(delta[0]), "right" if delta[0] >= 0 else "left"),
                  (abs(delta[1]), "forward" if delta[1] >= 0 else "backward"),
                  (abs(delta[2]), "up" if delta[2] >= 0 else "down")]
    major = max(components, key=lambda value: value[0])
    total = distance(current, target)
    return {"distance_m": round(total, 3), "direction": major[1],
            "suggested_distance_m": round(major[0], 3),
            "delta_m": tuple(round(value, 3) for value in delta)}


def fresh(position_packet, max_age_ms=500, now_ms=None):
    if not valid_position(tuple(position_packet.get("xyz", ()))):
        return False
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    return 0 <= now_ms - int(position_packet.get("ts_ms", 0)) <= max_age_ms
