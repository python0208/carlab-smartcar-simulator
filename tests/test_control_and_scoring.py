import math
import numpy as np
import pytest
from smartcar_sim.model import Simulation, GOAL
from smartcar_sim.scoring import Score
from smartcar_sim import Node
from smartcar_sim.protocol import unpack

def run_constant(steer,speed=.4,seconds=5):
    sim=Simulation();sim.running=True
    for _ in range(int(seconds/.02)):
        sim.drive(speed,steer,source='python:test',frame_id=7);sim.step()
    return sim

def test_zero_steering_does_not_follow_map_bend():
    sim=run_constant(0,seconds=18)
    assert sim.car.x>6.8 and sim.car.y==pytest.approx(-3.7)
    assert sim.car.yaw==0 and sim.departures>0

def test_python_turn_commands_produce_opposite_arcs():
    left,right=run_constant(.12),run_constant(-.12)
    assert left.car.yaw>0 and right.car.yaw<0
    assert left.car.y+right.car.y==pytest.approx(-7.4,abs=1e-6)
    assert left.state()['control']['last_source']=='python:test'
    assert left.command_trace[-1]['source_frame_id']==7

def test_zero_speed_does_not_move_even_with_steering():
    sim=run_constant(.2,speed=0)
    assert sim.car.x==0 and sim.car.y==pytest.approx(-3.7) and sim.car.yaw==0

def test_scoring_debounces_and_bounds():
    score=Score('lane')
    for i in range(200): score.observe(i*.02,.8)
    assert score.deductions==2
    score.observe(5,0);score.observe(6,.8);score.observe(7.1,.8)
    assert score.deductions==4
    for i in range(30): score.add('collision',i)
    assert score.state()['total']==0 and score.deductions==100

def test_lane_deduction_and_reset():
    sim=run_constant(0,seconds=18)
    assert any(e['rule']=='lane_departure' for e in sim.score.events)
    sim.reset();assert sim.score.state()['total']==100 and not sim.command_trace

def test_sonar_preset_reading_predicts_obstacle():
    sim=Simulation();sim.reset('parking',2)
    rear=next(r for r in sim.ranges() if r['sensor']=='rear')
    assert rear['valid'] and .3<rear['distance_m']<.7

def test_pipeline_binary_uses_actual_images_without_mutating_input():
    class Socket:
        def send(self,data): self.data=data
    import threading
    node=object.__new__(Node);node._ws=Socket();node._lock=threading.Lock()
    image=np.full((32,48,3),(20,80,200),np.uint8);original=image.copy()
    node.show_pipeline({'binary':image[:,:,0],'overlay':image},17,metrics={'left_support':3})
    h,raw=unpack(node._ws.data)
    assert h['frame_id']==17 and h['kind']=='pipeline' and sum(s['length'] for s in h['stages'])==len(raw)
    assert h['metrics']['left_support']==3 and np.array_equal(original,image)

def test_valid_parking_does_not_receive_position_penalty():
    sim=Simulation();sim.reset('parking');sim.running=True
    sim.car.x=GOAL['x'];sim.car.y=GOAL['y'];sim.car.yaw=GOAL['yaw']
    for _ in range(102): sim.step()
    assert sim.result=='success' and sim.score.state()['total']==100
