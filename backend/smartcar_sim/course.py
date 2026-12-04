"""Validate a lap against the road surface and ordered directional gates."""

import math
import cv2
import numpy as np

from .track import ROAD_WIDTH, REFERENCE_LENGTH, offset_points, sample_reference

GATE_COUNT = 8
TARGET_LAPS = 3
EDGE_TOLERANCE_M = .001
GATES = [sample_reference(REFERENCE_LENGTH * i / GATE_COUNT) for i in range(GATE_COUNT)]
GATE_TANGENTS = [(math.cos(heading), math.sin(heading)) for _, _, heading in GATES]


class RoadSurface:
    def __init__(self, outer, inner):
        self.outer=np.asarray(outer,dtype=np.float32)
        self.inner=np.asarray(inner,dtype=np.float32)
        self.edge_starts=np.concatenate((self.outer,self.inner))
        self.edge_ends=np.concatenate((np.roll(self.outer,-1,axis=0),np.roll(self.inner,-1,axis=0)))
        self.edge_min=np.minimum(self.edge_starts,self.edge_ends)
        self.edge_max=np.maximum(self.edge_starts,self.edge_ends)

    def _on_surface(self, point):
        # The road is inside the outer contour and outside the inner contour.
        return (cv2.pointPolygonTest(self.outer, point, True) >= -EDGE_TOLERANCE_M
                and cv2.pointPolygonTest(self.inner, point, True) <= EDGE_TOLERANCE_M)

    def contains(self, footprint):
        if not all(self._on_surface(point) for point in footprint):
            return False

        # A concave edge can still cut a side between two contained corners.
        polygon = np.asarray(footprint)
        mask = np.all(self.edge_max >= polygon.min(axis=0), axis=1) & np.all(
            self.edge_min <= polygon.max(axis=0), axis=1)
        a, b = self.edge_starts[mask], self.edge_ends[mask]
        if not len(a):
            return True
        border = b - a
        for start, end in zip(polygon, np.roll(polygon, -1, axis=0)):
            side = end - start
            first = (a[:, 0] - start[0]) * side[1] - (a[:, 1] - start[1]) * side[0]
            second = (b[:, 0] - start[0]) * side[1] - (b[:, 1] - start[1]) * side[0]
            third = (start[0] - a[:, 0]) * border[:, 1] - (start[1] - a[:, 1]) * border[:, 0]
            fourth = (end[0] - a[:, 0]) * border[:, 1] - (end[1] - a[:, 1]) * border[:, 0]
            hits = (first * second <= 0) & (third * fourth <= 0) & (first != second)
            offsets = np.sort(first[hits] / (first[hits] - second[hits]))
            if any(not self._on_surface(tuple(start + side * ((left + right) / 2)))
                   for left, right in zip(offsets, offsets[1:])):
                return False
        return True


_CAMPUS=RoadSurface(offset_points(-ROAD_WIDTH/2),offset_points(ROAD_WIDTH/2))


def on_road(footprint):
    return _CAMPUS.contains(footprint)


def _crossings(previous, current):
    for index, ((x, y, _), (tx, ty)) in enumerate(zip(GATES, GATE_TANGENTS)):
        before = (previous[0] - x) * tx + (previous[1] - y) * ty
        after = (current[0] - x) * tx + (current[1] - y) * ty
        if not (before <= 0 < after or after <= 0 < before):
            continue
        fraction = -before / (after - before)
        dx = previous[0] + fraction * (current[0] - previous[0]) - x
        dy = previous[1] + fraction * (current[1] - previous[1]) - y
        if abs(-ty * dx + tx * dy) <= ROAD_WIDTH / 2 + EDGE_TOLERANCE_M:
            yield fraction, index, after > before


class LapProgress:
    def __init__(self, start):
        self.total = 0
        self.consecutive = 0
        self.road_exits = 0
        self.outside = False
        self.reason = None
        # The official start variants place the rear axle at or just past gate 0.
        self.next_gate = 1 if 0 <= start[0] <= .15 and abs(start[1] + 4) < ROAD_WIDTH / 2 else None

    def invalidate(self, reason):
        self.consecutive = 0
        self.next_gate = None
        self.reason = reason

    def update(self, previous, current, footprint):
        if not on_road(footprint):
            if not self.outside:
                self.road_exits += 1
                self.invalidate("road_exit")
            self.outside = True
            return
        if self.outside:
            self.outside = False
            return

        for _, gate, forward in sorted(_crossings(previous, current)):
            if not forward:
                if self.next_gate is not None:
                    self.invalidate("reverse_gate")
            elif gate == 0:
                if self.next_gate == 0:
                    self.total += 1
                    self.consecutive += 1
                    self.reason = None
                elif self.next_gate is not None and self.next_gate != 1:
                    self.invalidate("out_of_order")
                self.next_gate = 1
            elif self.next_gate is not None:
                if gate == self.next_gate:
                    self.next_gate = (gate + 1) % GATE_COUNT
                else:
                    self.invalidate("out_of_order")
