"""Conservative separation test for turns ending on parallel exit lanes."""

import math


def separated(first, second):
    """Prove a gap between two swept car bodies on SUMO internal polylines.

    The line between exit points supplies the separating axis. Project the
    front and rear of each car at both ends of every straight segment, so
    all intermediate positions are covered without sampling in time.
    A failed test simply retains the original lock. Callers also check
    lane topology, turn directions and cell reservations.
    """
    if len(first) < 2 or len(second) < 2:
        return False
    dx, dy = second[-1][0] - first[-1][0], second[-1][1] - first[-1][1]
    span = math.hypot(dx, dy)
    if not math.isfinite(span) or span <= 0.:
        return False

    def extent(points, sign):
        values = []
        for a, b in zip(points, points[1:]):
            x, y = b[0] - a[0], b[1] - a[1]
            length = math.hypot(x, y)
            if not math.isfinite(length):
                return math.inf
            if not length:  # repeated point at a split internal lane
                continue
            rear = -4.76 * sign * (x * dx + y * dy) / (length * span)
            for p in (a, b):
                front = sign * (p[0] * dx + p[1] * dy) / span
                values.append(front + max(0., rear))
        return max(values, default=math.inf)

    # Two half-widths of 0.75 m and an additional 0.50 m gap.
    return -extent(second, -1) - extent(first, 1) > 2.
