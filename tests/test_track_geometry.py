"""Check road feasibility and the shared visible/sonar/collision geometry."""
import math

import numpy as np
import pytest

from smartcar_sim.model import Simulation, lane_projection, footprint, intersects
from smartcar_sim.track import (
    ROAD_WIDTH, LANE_OFFSET, REFERENCE_POINTS, LANE_POINTS, REFERENCE_LENGTH,
    TRACK_OBSTACLES, offset_points, sample_reference, metadata,
)


def _assert_simple(points):
    points = np.asarray(points)
    ends = np.roll(points, -1, axis=0)
    lower, upper = np.minimum(points, ends), np.maximum(points, ends)

    def cross(a, b):
        return a[..., 0]*b[..., 1]-a[..., 1]*b[..., 0]

    for i, (a, b) in enumerate(zip(points, ends)):
        # Only non-adjacent segments with intersecting bounding rectangles need
        # detailed checking. Start/end share a deliberate closing vertex.
        candidates = np.flatnonzero(np.all(lower <= upper[i]+1e-9, axis=1)
                                    & np.all(upper >= lower[i]-1e-9, axis=1))
        candidates = candidates[candidates > i+1]
        if i == 0:
            candidates = candidates[candidates != len(points)-1]
        if not len(candidates):
            continue
        c, d = points[candidates], ends[candidates]
        first = cross(b-a, c-a)*cross(b-a, d-a)
        second = cross(d-c, a-c)*cross(d-c, b-c)
        assert not np.any((first <= 1e-14) & (second <= 1e-14)), (i, candidates)


def test_complex_road_is_a_single_regular_corridor_with_left_and_right_bends():
    p = np.asarray(REFERENCE_POINTS)
    edges = np.roll(p, -1, axis=0)-p
    lengths = np.linalg.norm(edges, axis=1)
    assert np.all((lengths > .020) & (lengths < .026))
    angles = np.arctan2(edges[:, 1], edges[:, 0])
    turn = (angles-np.roll(angles, 1)+math.pi)%(2*math.pi)-math.pi
    curvature = turn/((lengths+np.roll(lengths, 1))/2)
    # Both steering directions occur; no offset cusp fits inside the asphalt.
    assert curvature.min() < -.6 and curvature.max() > .6
    assert np.max(np.abs(curvature))*ROAD_WIDTH/2 < .55
    assert np.abs(turn).max() < .025
    assert turn.sum() == pytest.approx(2*math.pi, abs=1e-5)
    for offset in (-ROAD_WIDTH/2, LANE_OFFSET, ROAD_WIDTH/2):
        boundary = offset_points(offset)
        _assert_simple(boundary)
        assert all(abs(x) < 8.0 and abs(y) < 6.0 for x, y in boundary)
    assert REFERENCE_LENGTH > 37.


def test_offsets_and_task_projection_match_road_coordinates():
    points = np.asarray(REFERENCE_POINTS)
    left, right = np.asarray(offset_points(.6)), np.asarray(offset_points(-.6))
    assert np.linalg.norm(left-right, axis=1) == pytest.approx(np.full(len(points), 1.2))
    assert np.asarray(LANE_POINTS) == pytest.approx((points+left)/2)
    assert sample_reference(0., LANE_OFFSET) == pytest.approx((0., -3.7, 0.))
    assert sample_reference(REFERENCE_LENGTH, LANE_OFFSET) == pytest.approx((0., -3.7, 0.))
    assert lane_projection(0., -3.7)[0] == pytest.approx(0., abs=1e-8)
    for x, y in LANE_POINTS[::29]:
        assert abs(lane_projection(x, y)[0]) < 1e-7
    # The old rectangular north edge is no longer the task route at x=0.
    assert abs(lane_projection(0., 3.7)[0]) > 1.
    assert metadata()['sample_count'] == len(REFERENCE_POINTS)
    assert len(metadata()['geometry_sha256']) == 64


def test_roadside_solids_are_outside_the_road_and_drive_both_sonar_and_collision():
    reference = np.asarray(REFERENCE_POINTS)
    for obstacle in TRACK_OBSTACLES:
        x0, x1, y0, y1 = obstacle['box']
        center = np.array(((x0+x1)/2, (y0+y1)/2))
        assert np.linalg.norm(reference-center, axis=1).min() > .95
        assert obstacle['height_m'] > .096
        # Heading towards the actual visible box yields a front echo before
        # contact. Placing the footprint through that same box scores collision.
        sim = Simulation()
        sim.car.x, sim.car.y = x0-1., center[1]
        front = next(r for r in sim.ranges() if r['sensor'] == 'front')
        assert front['valid'] and .05 < front['distance_m'] < 1.
        sim.car.x, sim.car.y = center
        assert intersects(footprint(sim.car.x, sim.car.y, 0.), obstacle['box'])
        sim.running = True
        sim.drive(.1, 0.)
        sim.step()
        assert sim.result == 'collision' and sim.collisions == 1
        assert sim.car.speed_mps == 0.
        assert any(e['rule'] == 'collision' for e in sim.score.events)
