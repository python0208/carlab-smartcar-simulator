from types import SimpleNamespace
import math
import pytest
from smartcar_sim.physics import VehiclePhysics, PhysicsConfig, validate_config


def car():
    return SimpleNamespace(x=0.,y=0.,yaw=0.,speed_mps=0.,steering_rad=0.,distance_m=0.)


def advance(physics,body,speed,steer,seconds):
    for _ in range(round(seconds/.02)):
        physics.step(body,speed,steer,.02)
    return physics.telemetry()


def test_two_metres_per_second_is_not_secretly_clamped_to_one():
    p=VehiclePhysics();body=car()
    advance(p,body,2.,0.,5.)
    assert 1.9<body.speed_mps<=2.01
    assert p.telemetry()['applied_speed_target_mps']==2.


def test_command_delay_and_servo_response_are_actual_state():
    p=VehiclePhysics();body=car()
    advance(p,body,1.,.4,.04)
    assert body.speed_mps==0 and body.steering_rad==0
    advance(p,body,1.,.4,.10)
    assert 0<body.speed_mps<.2 and 0<body.steering_rad<.4


def test_speed_and_steering_limits_follow_public_config():
    p=VehiclePhysics({'max_speed_mps':1.4,'max_reverse_mps':.7});body=car()
    advance(p,body,10,2,5)
    assert body.speed_mps<=1.4 and body.steering_rad<=math.pi/6
    assert p.telemetry()['applied_speed_target_mps']==1.4


def test_low_speed_reverse_turn_has_opposite_yaw():
    forward,reverse=car(),car()
    advance(VehiclePhysics(),forward,.16,.2,4)
    advance(VehiclePhysics(),reverse,-.16,.2,4)
    assert forward.yaw>0 and reverse.yaw<0
    # Same steering: reversing mirrors X and yaw, not the lateral displacement.
    assert forward.y==pytest.approx(reverse.y,abs=.03)
    assert forward.x==pytest.approx(-reverse.x,abs=.03)


def test_actual_lateral_accel_and_force_usage_are_friction_bounded():
    p=VehiclePhysics({'friction':.12});body=car()
    for _ in range(800):
        p.step(body,2.6,.30,.02)
        t=p.telemetry()
        assert math.isfinite(body.x+body.y+body.yaw+body.speed_mps)
        assert abs(t['lateral_accel_mps2'])<=.12*9.81+1e-7
        assert t['grip_utilization']<=1.+1e-8


def test_low_friction_changes_high_speed_response():
    outputs=[]
    for mu in (.8,.12):
        p=VehiclePhysics({'friction':mu});body=car()
        result=advance(p,body,2.6,.15,14)
        outputs.append((body,result))
    # Low-grip rear drive may spin/oversteer, so lower yaw is not a universal law.
    assert abs(outputs[1][0].speed_mps)<abs(outputs[0][0].speed_mps)
    assert outputs[1][1]['grip_utilization']>outputs[0][1]['grip_utilization']


def test_reset_clears_dynamic_and_delayed_state():
    p=VehiclePhysics();body=car();advance(p,body,2,.2,3)
    p.reset();body=car();advance(p,body,0,0,.5)
    assert body.x==0 and body.y==0 and p.telemetry()['yaw_rate_rps']==0


@pytest.mark.parametrize('settings',[{'friction':0},{'max_speed_mps':float('nan')},{'command_delay_s':1},{'unrecognised':3},{'friction':True}])
def test_invalid_config_is_explicitly_rejected(settings):
    with pytest.raises(ValueError):validate_config(settings)
