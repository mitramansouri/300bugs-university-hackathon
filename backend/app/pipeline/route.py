"""Route CSV parsing (data-model.md Route.points)."""
from __future__ import annotations

import csv
import io
import math


class RouteError(ValueError):
    """Plain-language problem with the route file, shown to the user as is."""


def parse_route_csv(text: str) -> list[tuple[float, float]]:
    text = text.lstrip("﻿")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise RouteError("The route file is empty.")
    header = [h.strip().lower() for h in rows[0]]
    if "x" not in header or "y" not in header:
        raise RouteError("Route line 1: the first line must be a header with columns x and y.")
    xi, yi = header.index("x"), header.index("y")

    points: list[tuple[float, float]] = []
    for line_no, row in enumerate(rows[1:], start=2):
        if not row or all(not c.strip() for c in row):
            continue  # blank lines are allowed
        try:
            x, y = float(row[xi]), float(row[yi])
        except (IndexError, ValueError):
            raise RouteError(f"Route line {line_no}: x and y must be numbers (got {','.join(row)!r}).") from None
        if not (math.isfinite(x) and math.isfinite(y)):
            raise RouteError(f"Route line {line_no}: x and y must be finite numbers.")
        points.append((x, y))

    if len(points) < 2:
        raise RouteError("The route needs at least 2 points.")
    return points


def route_to_csv(points: list[tuple[float, float]]) -> str:
    return "x,y\n" + "".join(f"{x:g},{y:g}\n" for x, y in points)
