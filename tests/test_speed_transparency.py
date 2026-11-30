"""Independent acceptance checks for explicit command limits and physical response."""
import math
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

import smartcar_sim
from smartcar_sim.model import GOAL, Simulation
from smartcar_sim.model import Car
from smartcar_sim.physics import PhysicsConfig, VehiclePhysics


def test_two_mps_is_accepted_and_not_silently_changed_to_one():
    sim = Simulation()
    sim.running = True
    sim.drive(2.0, 0.0, source='python:speed_audit')
    assert sim.command[0] == pytest.approx(2.0)
    assert sim.requested_command[0] == pytest.approx(2.0)
    assert sim.command_trace[-1]['requested_speed_mps'] == pytest.approx(2.0)
    assert sim.command_trace[-1]['speed_mps'] == pytest.approx(2.0)
    assert sim.state()['control']['limited'] is False
    control = sim.state()['control']
    assert control['applied_speed_mps'] == pytest.approx(2.0)
    assert not control['limited'] and control['limit_reasons'] == []


def test_six_mps_is_explicitly_limited_to_default_three():
    sim = Simulation()
    sim.running = True
    sim.drive(6.0, 0.0, source='python:speed_audit')
    assert sim.requested_command[0] == pytest.approx(6.0)
    assert sim.command[0] == pytest.approx(3.0)
    assert sim.command_trace[-1]['requested_speed_mps'] == pytest.approx(6.0)
    assert sim.command_trace[-1]['speed_mps'] == pytest.approx(3.0)
    assert sim.state()['control']['limited'] is True
    assert sim.state()['control']['limit_reasons']
    assert sim.command_trace[-1]['limited'] is True
    assert sim.command_trace[-1]['limit_reasons']


def test_configured_speed_limit_is_public_and_config_edits_are_atomic():
    sim = Simulation()
    sim.configure_physics({'max_speed_mps': 1.5})
    sim.drive(2.0, 0.0)
    assert sim.command[0] == pytest.approx(1.5)
    assert sim.state()['physics']['config']['max_speed_mps'] == pytest.approx(1.5)
    control = sim.state()['control']
    assert control['limited'] and control['limit_reasons']
    assert sim.command_trace[-1]['limited'] and sim.command_trace[-1]['limit_reasons']
    before = sim.state()['physics']['config']
    with pytest.raises(ValueError):
        sim.configure_physics({'friction': float('nan')})
    assert sim.state()['physics']['config'] == before
    sim.running = True
    with pytest.raises(ValueError):
        sim.configure_physics({'friction': .3})
    assert sim.state()['physics']['config'] == before


def test_configured_steering_limit_matches_control_trace_and_physical_target():
    sim = Simulation()
    sim.configure_physics({'max_steering_rad': .2})
    sim.running = True
    sim.drive(.3, .3, source='python:steering_limit_audit')
    assert sim.requested_command[1] == pytest.approx(.3)
    assert sim.command[1] == pytest.approx(.2)
    assert sim.state()['control']['limited'] is True
    assert sim.state()['control']['limit_reasons']
    assert sim.command_trace[-1]['requested_steering_rad'] == pytest.approx(.3)
    assert sim.command_trace[-1]['steering_rad'] == pytest.approx(.2)
    assert sim.command_trace[-1]['limit_reasons']


def test_platform_configuration_preserves_visible_wheelbase():
    sim = Simulation()
    before = sim.state()['physics']['config']
    with pytest.raises(ValueError):
        sim.configure_physics({'front_cg_m': .16})
    assert sim.state()['physics']['config'] == before
    accepted = sim.configure_physics({'front_cg_m': .12, 'rear_cg_m': .14})
    assert accepted['front_cg_m'] + accepted['rear_cg_m'] == pytest.approx(.26)


def test_straight_car_can_physically_reach_two_without_speed_based_failure():
    sim = Simulation()
    # Start far enough back to leave acceleration distance inside the existing arena.
    sim.car.x = -5.0
    sim.car.y = -3.7
    sim.running = True
    for _ in range(200):
        sim.drive(2.0, 0.0, source='python:speed_audit')
        sim.step()
    assert sim.car.speed_mps > 1.95
    assert sim.running and sim.result not in ('collision', 'overspeed', 'slip', 'unstable')
    assert sim.collisions == 0
    assert sim.car.y == pytest.approx(-3.7, abs=.02)


def test_reverse_is_a_negative_physical_velocity_not_a_display_only_value():
    sim = Simulation()
    start_x = sim.car.x
    sim.running = True
    for _ in range(100):
        sim.drive(-.4, 0.0, source='python:reverse_audit')
        sim.step()
    assert sim.command[0] == pytest.approx(-.4)
    assert sim.car.speed_mps < -.35 and sim.car.x < start_x - .3
    assert sim.car.y == pytest.approx(-3.7, abs=.02)


def test_configured_limit_is_explicit_and_changes_command_acceptance():
    sim = Simulation()
    sim.configure_physics({'max_speed_mps': 1.5})
    sim.running = True
    sim.drive(2.0, 0.0)
    control = sim.state()['control']
    assert sim.command[0] == pytest.approx(1.5)
    assert control['limited'] and control['limit_reasons']
    assert sim.state()['physics']['config']['max_speed_mps'] == pytest.approx(1.5)


def test_physics_configuration_rejected_while_running_and_invalid_change_is_atomic():
    sim = Simulation()
    previous = sim.state()['physics']['config']
    with pytest.raises(ValueError):
        sim.configure_physics({'friction': -.1})
    assert sim.state()['physics']['config'] == previous
    sim.running = True
    with pytest.raises(ValueError):
        sim.configure_physics({'friction': .2})
    assert sim.state()['physics']['config'] == previous


def test_low_speed_parking_reference_still_completes_with_feedback(monkeypatch):
    sim = Simulation()
    sim.reset('parking')
    sim.running = True
    requests = []

    class AuditNode:
        def __init__(self, *args): pass
        def create_publisher(self, *args):
            def publish(command):
                requests.append(command.speed_mps)
                sim.drive(command.speed_mps, command.steering_rad, source='python:parking_audit')
            return SimpleNamespace(publish=publish)
        def create_subscription(self, *args): pass
        def create_timer(self, *args): pass
        def camera(self, *args): return self
        def open(self): pass
        def log(self, *args): pass
        def spin(self): pass

    monkeypatch.setattr(smartcar_sim, 'Node', AuditNode)
    example = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'examples' / 'parking_reference.py'))
    for tick in range(3000):
        example['on_state']({**vars(sim.car), 'goal': GOAL})
        if tick % 2 == 0:
            example['control']()
        sim.step()
        if not sim.running:
            break
    assert sim.result == 'success', sim.state()
    assert sim.collisions == 0
    assert requests and min(requests) >= -.17 and max(requests) <= 0.0
    assert abs(sim.car.speed_mps) < .02
    assert abs(math.atan2(math.sin(sim.car.yaw-GOAL['yaw']), math.cos(sim.car.yaw-GOAL['yaw']))) <= math.radians(10)


def test_command_delay_and_steering_response_are_physical_not_cosmetic():
    delayed = VehiclePhysics(PhysicsConfig(command_delay_s=.2))
    car = Car(x=0., y=0.)
    for _ in range(7):
        delayed.step(car, 1., .2, .02)
    assert car.speed_mps == 0. and car.steering_rad == 0.
    assert delayed.telemetry()['applied_speed_target_mps'] == 0.
    for _ in range(12):
        delayed.step(car, 1., .2, .02)
    assert car.speed_mps > .1 and car.steering_rad > .05
    assert delayed.telemetry()['applied_speed_target_mps'] == pytest.approx(1.)

    fast = VehiclePhysics(PhysicsConfig(command_delay_s=0., steering_tau_s=.02))
    slow = VehiclePhysics(PhysicsConfig(command_delay_s=0., steering_tau_s=.5))
    fast_car, slow_car = Car(x=0., y=0.), Car(x=0., y=0.)
    for _ in range(10):
        fast.step(fast_car, .3, .2, .02)
        slow.step(slow_car, .3, .2, .02)
    assert fast_car.steering_rad > slow_car.steering_rad + .08


def test_tyre_forces_and_dynamic_yaw_obey_grip_and_inertia_bounds():
    results = []
    for friction in (.12, .8):
        config = PhysicsConfig(friction=friction)
        physics = VehiclePhysics(config)
        car = Car(x=0., y=0.)
        # Standalone dynamics deliberately remove map collision and task evaluation.
        for _ in range(300):
            physics.step(car, 2.6, 0., .02)
        assert car.speed_mps > 2.5
        peak_accel = 0.
        slipping = False
        previous = physics.telemetry()
        front_load = config.mass_kg * 9.81 * config.rear_cg_m / (config.front_cg_m + config.rear_cg_m)
        rear_load = config.mass_kg * 9.81 * config.front_cg_m / (config.front_cg_m + config.rear_cg_m)
        max_yaw_accel = friction * (front_load*config.front_cg_m + rear_load*config.rear_cg_m) / config.yaw_inertia_kgm2
        for _ in range(100):
            physics.step(car, 2.6, .15, .02)
            telemetry = physics.telemetry()
            peak_accel = max(peak_accel, abs(telemetry['lateral_accel_mps2']))
            slipping |= telemetry['slipping']
            assert abs(telemetry['lateral_accel_mps2']) <= friction*9.81 + .05
            assert 0. <= telemetry['grip_utilization'] <= 1. + 1e-9
            if previous['dynamic_weight'] == 1. and telemetry['dynamic_weight'] == 1.:
                assert abs(telemetry['yaw_rate_rps']-previous['yaw_rate_rps']) <= max_yaw_accel*.02 + .002
            assert all(math.isfinite(getattr(car, name)) for name in ('x', 'y', 'yaw', 'speed_mps'))
            previous = telemetry
        results.append((car, peak_accel, slipping))
    wet, dry = results
    assert wet[2], 'Low grip should reach force/slip saturation in this manoeuvre'
    assert dry[1] > wet[1] + .8
    assert math.hypot(dry[0].x-wet[0].x, dry[0].y-wet[0].y) > .3
