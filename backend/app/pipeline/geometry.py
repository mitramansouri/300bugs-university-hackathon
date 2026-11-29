"""Position along the route (constitution Principle V). Tested against shared/geometry_cases.json."""
from __future__ import annotations

import math

Point = tuple[float, float]


def route_length(points: list[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def point_at_distance(points: list[Point], d: float) -> Point:
    """Walk the route until the summed segment lengths reach d; clamp to the ends."""
    if not points:
        raise ValueError("route has no points")
    if d <= 0 or len(points) == 1:
        return (float(points[0][0]), float(points[0][1]))
    walked = 0.0
    for a, b in zip(points, points[1:]):
        seg = math.dist(a, b)
        if seg > 0 and walked + seg >= d:
            t = (d - walked) / seg
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        walked += seg
    last = points[-1]
    return (float(last[0]), float(last[1]))
