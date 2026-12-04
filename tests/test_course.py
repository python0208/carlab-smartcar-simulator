"""Regression checks for directional gates and full-footprint road limits."""

import math

from smartcar_sim.course import GATE_COUNT, LapProgress, on_road
from smartcar_sim.model import Simulation, footprint
from smartcar_sim.track import LANE_OFFSET, REFERENCE_LENGTH, sample_reference


def test_road_boundaries_include_entire_footprint():
    assert on_road(footprint(0., -3.7, 0.))
    assert not on_road(footprint(0., 0., 0.))
    assert not on_road(footprint(0., 5.6, 0.))
    assert not on_road(footprint(0., -4.51, 0.))


def test_ordered_laps_then_road_exit_resets_only_consecutive_count():
    progress = LapProgress((0., -3.7))
    previous = (0., -3.7)
    for step in range(1, 3 * 400 + 2):
        pose = sample_reference(REFERENCE_LENGTH * step / 400, LANE_OFFSET)
        progress.update(previous, pose[:2], footprint(*pose))
        previous = pose[:2]
    assert (progress.consecutive, progress.total, progress.road_exits) == (3, 3, 0)

    progress.update(previous, (0., 0.), footprint(0., 0., 0.))
    progress.update((0., 0.), (0., .2), footprint(0., .2, 0.))
    assert (progress.consecutive, progress.total, progress.road_exits) == (0, 3, 1)
    assert progress.reason == 'road_exit'
    assert progress.next_gate is None
    progress.update((0., .2), (-.02, -3.7), footprint(-.02, -3.7, 0.))
    progress.update((-.02, -3.7), (.02, -3.7), footprint(.02, -3.7, 0.))
    assert progress.next_gate == 1


def test_skips_and_backtracking_never_count_as_laps():
    progress = LapProgress((0., -3.7))
    at = REFERENCE_LENGTH * 2 / GATE_COUNT
    before = sample_reference(at - .03, LANE_OFFSET)
    after = sample_reference(at + .03, LANE_OFFSET)
    progress.update(before[:2], after[:2], footprint(*after))
    assert progress.reason == 'out_of_order'
    assert progress.total == 0
    for _ in range(5):
        progress.update((-.03,-3.7),(.03,-3.7),footprint(.03,-3.7,0.))
        progress.update((.03,-3.7),(-.03,-3.7),footprint(-.03,-3.7,math.pi))
    assert progress.reason == 'reverse_gate'
    assert progress.total == 0


def test_car_can_be_recovered_without_fake_collisions():
    sim = Simulation()
    sim.running = True
    sim.car.x = 0.
    sim.car.y = 0.
    for _ in range(250):
        sim.drive(.4, 0.)
        sim.step()
    assert sim.car.x > 1.
    assert sim.state()['metrics']['road_exits'] == 1
    assert sim.collisions == 0 and sim.laps == 0