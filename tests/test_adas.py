"""ADAS mechanics, sensor boundaries, failure cases and deterministic replay."""
from pathlib import Path
from types import SimpleNamespace
import math
import runpy

import pytest

from smartcar_sim.model import Simulation
from smartcar_sim import acc_track
from smartcar_sim.radar import Radar
from smartcar_sim.scenario_data import AEB_GATE, LANE_CENTER, WORK_ZONES, layout_metadata
from smartcar_sim.track import sample_reference


QA = runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts'/'verify_adas.py'))


def measured(radar, targets):
    car=SimpleNamespace(x=0.,y=0.,yaw=0.)
    radar.enable(True)
    return radar.step(5,.1,car,(1.,0.),targets)


def test_radar_has_relative_velocity_and_no_target_truth():
    radar=Radar()
    sample=measured(radar,[((2.,0.,0.,-.07,.33,.11),.4,0.)])
    assert sample['time']==.1 and sample['tick']==5
    detection=sample['detections'][0]
    assert set(detection)=={'range_m','azimuth_rad','range_rate_mps'}
    assert detection['range_m']==pytest.approx(1.60)
    assert detection['azimuth_rad']==pytest.approx(0.)
    assert detection['range_rate_mps']==pytest.approx(-.6)


def test_radar_fov_range_and_occlusion_keep_real_empty_frames():
    targets=[((1.,0.,0.,-.10,.10,.25),0.,0.),
             ((2.,0.,0.,-.07,.33,.11),.4,0.),
             ((2.,3.,0.,-.07,.33,.11),.4,0.),
             ((9.,0.,0.,-.07,.33,.11),.4,0.)]
    detections=measured(Radar(),targets)['detections']
    assert len(detections)==1
    assert detections[0]['range_m']==pytest.approx(.57)
    empty=measured(Radar(),targets[2:])['detections']
    assert empty==[]


def test_challenge_delay_and_reset_flush_pending_frame():
    car=SimpleNamespace(x=0.,y=0.,yaw=0.)
    radar=Radar('challenge')
    radar.enable(True)
    target=[((2.,0.,0.,-.07,.33,.11),.4,0.)]
    assert radar.step(5,.10,car,(0.,0.),target) is None
    assert radar.step(8,.16,car,(0.,0.),target) is None
    radar.clear()
    assert radar.step(9,.18,car,(0.,0.),target) is None
    assert radar.step(10,.20,car,(0.,0.),target) is None
    sample=radar.step(14,.28,car,(0.,0.),target)
    assert sample['frame_id']==2 and sample['time']==.20


@pytest.mark.parametrize('experiment,variant',[('acc_follow',0),('aeb',0),('aeb',1),('aeb',2),('lane_avoid',0)])
def test_graybox_teaching_profiles_complete(experiment,variant):
    for profile in ('basic','challenge'):
        first=QA['graybox'](experiment,variant,profile)
        assert first['result']=='success',first
        assert first==QA['graybox'](experiment,variant,profile)


def test_acc_waiting_at_start_fails_and_aeb_late_brake_collides():
    sim=Simulation()
    sim.reset('acc_follow')
    sim.running=True
    while sim.running:
        sim.step()
    assert sim.result=='failed' and sim.adas.reason=='acc_gap_quality'

    sim.reset('aeb')
    sim.running=True
    while sim.running:
        sim.drive(1.2,0.,source='python:test')
        sim.step()
    assert sim.result=='collision' and sim.adas.metrics['impact_speed_mps']>1.


def test_adjacent_vehicle_false_brake_does_not_pass():
    sim=Simulation()
    sim.reset('aeb',2)
    sim.running=True
    while sim.running:
        sim.drive(0. if sim.car.x>AEB_GATE+.15 else 1.2,0.,source='python:test')
        sim.step()
    assert sim.result=='failed' and sim.adas.reason=='aeb_false_brake'


def test_watchdog_stop_has_separate_aeb_result():
    sim=Simulation()
    sim.reset('aeb')
    sim.running=True
    while sim.running:
        if sim.car.x<AEB_GATE+.1:
            sim.drive(1.2,0.,source='python:test')
        sim.step()
    assert sim.result=='failed' and sim.adas.reason=='aeb_watchdog_stop'


def test_avoidance_does_not_count_leaving_road_or_staying_in_passing_lane():
    sim=Simulation()
    sim.reset('lane_avoid')
    sim.running=True
    sim.car.y=-4.85
    sim.step()
    assert sim.result=='failed' and sim.adas.reason=='adas_road_exit'

    sim.reset('lane_avoid')
    trial=sim.adas
    station=WORK_ZONES[0][0]+1.84
    trial.obstacle_passed=True
    trial.track_station=station-.08
    sim.car.x,sim.car.y,sim.car.yaw=sample_reference(station,-.3)
    assert trial._avoid(5.,sim.car,-.60,sim.course)=='failed'
    assert trial.reason=='avoid_return_lane'


def test_blender_layout_metadata_matches_runtime():
    import json
    assets=Path(__file__).resolve().parents[1]/'frontend'/'public'/'assets'
    payload=json.loads((assets/'adas-metadata.json').read_text(encoding='utf-8'))
    for key in ('riverside','braking_lab'):
        assert payload[key]==layout_metadata(key)
        assert (assets/f'{key}.glb').stat().st_size<8*1024*1024
    first=Simulation()
    first.reset('aeb')
    assert first.car.y==LANE_CENTER and math.isclose(first.adas.actors[0].x+first.adas.actors[0].rear,6.)


def test_acc_lead_turns_and_lap_wraps_on_the_shared_racing_line():
    from smartcar_sim.acc_course import lane_position, station_delta

    sim=Simulation()
    sim.reset('acc_follow')
    starting_yaw=sim.adas.actors[0].yaw
    for tick in range(1,901):
        sim.adas.move_targets(tick*.02,.02,sim.car)
    leader=sim.adas.actors[0]
    station,error=lane_position(leader.x,leader.y)
    assert abs(leader.yaw-starting_yaw)>.5
    assert error==pytest.approx(0.,abs=1e-8)
    assert station==pytest.approx(sim.adas.lead_station)
    assert station_delta(acc_track.LANE_LENGTH-.2,.3)==pytest.approx(.5)
