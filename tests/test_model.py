import math
import numpy as np
import pytest
import runpy
from pathlib import Path
import smartcar_sim
from smartcar_sim.model import Simulation, lane_projection, GOAL, footprint, intersects, OBSTACLES
from smartcar_sim.protocol import pack, unpack

def test_low_speed_car_forward_reverse_and_steering():
    s=Simulation()
    s.running=True
    for _ in range(100): s.drive(.4,.2); s.step()
    assert s.car.x>0 and s.car.yaw>0
    yaw=s.car.yaw
    for _ in range(150): s.drive(-.3,.2); s.step()
    assert s.car.yaw<yaw

def test_control_watchdog_and_invalid_values():
    s=Simulation(); s.running=True; s.drive(.5,0.)
    for _ in range(100): s.step()
    assert abs(s.car.speed_mps)<1e-8
    with pytest.raises(ValueError): s.drive(float('nan'),0)
    s.drive(200,200); assert s.command==pytest.approx((3,math.pi/6))

def test_lane_geometry_and_collision():
    error,_=lane_projection(0,-3.7); assert abs(error)<1e-8
    assert lane_projection(0,-3.5)[0]==pytest.approx(.2)
    assert intersects(footprint(.6,-.9,math.pi/2),OBSTACLES[1])
    assert not intersects(footprint(0,-1.03,math.pi/2),OBSTACLES[1])

def test_parking_requires_full_footprint_heading_and_hold():
    s=Simulation(); s.reset('parking'); s.running=True
    s.car.x=GOAL['x'];s.car.y=GOAL['y'];s.car.yaw=GOAL['yaw']
    for _ in range(99): s.step()
    assert s.result!='success'
    s.step(); assert s.result=='success'
    s.reset('parking'); s.running=True; s.car.x=.18;s.car.y=-1.03;s.car.yaw=math.pi/2
    for _ in range(110): s.step()
    assert s.result!='success'

def test_sonar_obstacles_and_no_return():
    s=Simulation();s.reset('parking');s.car.x=.6;s.car.y=0;s.car.yaw=math.pi/2
    ranges={r['sensor']:r for r in s.ranges()}
    assert ranges['rear']['valid'] and ranges['rear']['distance_m']<1
    assert not ranges['front']['valid']

def test_protocol_binary_roundtrip():
    h={'camera':'front','width':320,'title':'二值图'}; raw=bytes([0,255,31])*10
    assert unpack(pack(h,raw))==(h,raw)
    with pytest.raises(ValueError): unpack(b'xx')

@pytest.mark.parametrize('variant',[-1,0,1])
def test_actual_parking_reference_with_feedback(monkeypatch,variant):
    sim=Simulation();sim.reset('parking',variant);sim.running=True
    class StubNode:
        def __init__(self,*a): pass
        def create_publisher(self,*a):
            class P:
                def publish(self,cmd): sim.drive(cmd.speed_mps,cmd.steering_rad)
            return P()
        def create_subscription(self,*a): pass
        def create_timer(self,*a): pass
        def camera(self,*a): return self
        def open(self): pass
        def log(self,*a): pass
        def spin(self): pass
    monkeypatch.setattr(smartcar_sim,'Node',StubNode)
    code=runpy.run_path(str(Path(__file__).resolve().parents[1]/'examples'/'parking_reference.py'))
    for tick in range(3000):
        code['on_state']({**vars(sim.car),'goal':GOAL})
        if tick%2==0: code['control']()
        sim.step()
        if sim.result in ('success','collision'): break
    assert sim.result=='success',sim.state()
