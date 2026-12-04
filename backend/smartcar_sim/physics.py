"""Planar RC-car teaching dynamics, with finite tyre grip and actuator response.

The four-wheel visual model is represented by front/rear axle lateral forces.
Parameters are explicit teaching defaults, not measurements of a real vehicle.
At parking speeds a smooth no-slip regularisation avoids the v=0 singularity;
above .75 m/s the CG lateral/yaw equations are fully dynamic. Rear-axle pose is
retained as the public reference point. No map/track information is used here.
"""
from collections import deque
from dataclasses import asdict, dataclass, replace
import math

G = 9.81


@dataclass(frozen=True)
class PhysicsConfig:
    max_speed_mps: float = 3.0
    max_reverse_mps: float = 1.0
    friction: float = .65
    steering_tau_s: float = .12
    command_delay_s: float = .06
    max_accel_mps2: float = 1.0
    max_brake_mps2: float = 2.0
    mass_kg: float = 1.2
    yaw_inertia_kgm2: float = .018
    front_cg_m: float = .13
    rear_cg_m: float = .13
    front_cornering_n_per_rad: float = 18.0
    rear_cornering_n_per_rad: float = 22.0
    max_steering_rad: float = math.pi / 6
    steering_rate_rps: float = 1.8
    speed_tau_s: float = .20

    def to_dict(self):
        return asdict(self)


BOUNDS = {
    'max_speed_mps': (.1, 6.), 'max_reverse_mps': (.1, 3.),
    'friction': (.1, 1.2), 'steering_tau_s': (.02, .5),
    'command_delay_s': (0., .3), 'max_accel_mps2': (.2, 3.),
    'max_brake_mps2': (.2, 5.), 'mass_kg': (.2, 10.),
    'yaw_inertia_kgm2': (.001, 1.), 'front_cg_m': (.03, .4),
    'rear_cg_m': (.03, .4), 'front_cornering_n_per_rad': (.5, 100.),
    'rear_cornering_n_per_rad': (.5, 100.),
    'max_steering_rad': (.05, .7), 'steering_rate_rps': (.2, 8.),
    'speed_tau_s': (.05, 1.),
}


def validate_config(settings=None, base=None):
    """Return a validated immutable config. Reject unknown/nonfinite/bool values."""
    if isinstance(settings, PhysicsConfig):
        settings = asdict(settings)
    if base is None:
        base = PhysicsConfig()
    elif isinstance(base, dict):
        base = validate_config(base)
    values = {}
    for key, raw in (settings or {}).items():
        if key not in BOUNDS:
            raise ValueError('不支持的车辆参数：' + str(key))
        if isinstance(raw, bool):
            raise ValueError(key + ' 必须为数值')
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError(key + ' 必须为数值') from None
        lower, upper = BOUNDS[key]
        if not math.isfinite(value) or not lower <= value <= upper:
            raise ValueError(f'{key} 超出允许范围 [{lower}, {upper}]')
        values[key] = value
    return replace(base, **values)


validated_config = validate_config


def _clamp(value, low, high):
    return max(low, min(high, value))


class VehiclePhysics:
    """Mutate the public car state using delayed commands and 2.5ms substeps."""
    def __init__(self, config=None):
        self.config = validate_config(config)
        self.reset()

    def reset(self):
        self._time = 0.
        self._yaw_rate = 0.
        self._lateral_speed = 0.  # CG body-frame lateral velocity
        self._queue = deque()
        self._last_input = None
        self._delayed_target = (0., 0.)
        self._telemetry = {
            'model': 'planar_axle_dynamics', 'yaw_rate_rps': 0.,
            'lateral_speed_mps': 0., 'cg_lateral_speed_mps': 0.,
            'lateral_accel_mps2': 0., 'grip_utilization': 0.,
            'grip_demand': 0., 'slipping': False,
            'front_slip_rad': 0., 'rear_slip_rad': 0.,
            'applied_speed_target_mps': 0., 'applied_steering_target_rad': 0.,
            'dynamic_weight': 0., 'command_delay_s': self.config.command_delay_s,
        }

    def clear_pending_drive(self, steering_rad):
        self._queue.clear()
        self._last_input = None
        self._delayed_target = (0., steering_rad)
        self._telemetry.update(applied_speed_target_mps=0., applied_steering_target_rad=steering_rad)

    def telemetry(self):
        return dict(self._telemetry)

    def step(self, car, target_speed, target_steering, dt):
        if not all(math.isfinite(float(x)) for x in (target_speed, target_steering, dt)):
            raise ValueError('车辆输入与步长必须为有限数值')
        if dt <= 0 or dt > .25:
            raise ValueError('车辆积分步长必须大于 0 且不超过 0.25 秒')
        cfg = self.config
        command = (
            _clamp(float(target_speed), -cfg.max_reverse_mps, cfg.max_speed_mps),
            _clamp(float(target_steering), -cfg.max_steering_rad, cfg.max_steering_rad),
        )
        if command != self._last_input:
            self._queue.append((self._time + cfg.command_delay_s, command))
            self._last_input = command
        count = max(1, math.ceil(dt / .0025))
        h = dt / count
        mass, inertia = cfg.mass_kg, cfg.yaw_inertia_kgm2
        a, b = cfg.front_cg_m, cfg.rear_cg_m
        wheelbase = a + b
        front_load = mass * G * b / wheelbase
        rear_load = mass * G * a / wheelbase
        front_grip, rear_grip = cfg.friction * front_load, cfg.friction * rear_load
        for _ in range(count):
            self._time += h
            while self._queue and self._queue[0][0] <= self._time + 1e-10:
                _, self._delayed_target = self._queue.popleft()
            target_v, target_delta = self._delayed_target
            # First-order steering servo plus a finite angular velocity limit.
            rate = _clamp((target_delta - car.steering_rad) / cfg.steering_tau_s,
                          -cfg.steering_rate_rps, cfg.steering_rate_rps)
            car.steering_rad = _clamp(car.steering_rad + rate*h,
                                      -cfg.max_steering_rad, cfg.max_steering_rad)
            delta = car.steering_rad
            velocity = car.speed_mps
            error = target_v - velocity
            braking = velocity * error < 0
            acceleration_limit = cfg.max_brake_mps2 if braking else cfg.max_accel_mps2
            acceleration = _clamp(error/cfg.speed_tau_s, -acceleration_limit, acceleration_limit)
            # Simplified rear drive; braking shares force across both axles.
            drive_grip = front_grip + rear_grip if braking else rear_grip
            acceleration = _clamp(acceleration, -drive_grip/mass, drive_grip/mass)
            fx_front = mass * acceleration * (b/wheelbase) if braking else 0.
            fx_rear = mass * acceleration - fx_front
            cap_front = math.sqrt(max(0., front_grip**2 - fx_front**2))
            cap_rear = math.sqrt(max(0., rear_grip**2 - fx_rear**2))
            velocity += acceleration*h
            cosine, sine = math.cos(delta), math.sin(delta)
            front_lateral = (self._lateral_speed + a*self._yaw_rate)*cosine - velocity*sine
            front_longitudinal = velocity*cosine + (self._lateral_speed+a*self._yaw_rate)*sine
            alpha_front = math.atan2(front_lateral, max(abs(front_longitudinal), .2))
            alpha_rear = math.atan2(self._lateral_speed-b*self._yaw_rate, max(abs(velocity), .2))
            demand_front = cfg.front_cornering_n_per_rad * alpha_front
            demand_rear = cfg.rear_cornering_n_per_rad * alpha_rear
            fy_front = -cap_front*math.tanh(demand_front/cap_front) if cap_front>1e-8 else 0.
            fy_rear = -cap_rear*math.tanh(demand_rear/cap_rear) if cap_rear>1e-8 else 0.
            force_lateral_accel = (fy_front*cosine+fy_rear)/mass
            dynamic_vy = self._lateral_speed + h*(force_lateral_accel-velocity*self._yaw_rate)
            dynamic_r = self._yaw_rate + h*(a*fy_front*cosine-b*fy_rear)/inertia
            # Smooth parking-speed regularisation, no dependence on track geometry.
            blend = _clamp((abs(velocity)-.35)/.40, 0., 1.)
            blend = blend*blend*(3-2*blend)
            kinetic_r = velocity/wheelbase*math.tan(delta)
            lateral_capacity = (cap_front*cosine+cap_rear)/mass
            r_limit = lateral_capacity/max(abs(velocity), .2)
            kinetic_r = _clamp(kinetic_r, -r_limit, r_limit)
            self._yaw_rate = (1-blend)*kinetic_r + blend*dynamic_r
            self._lateral_speed = (1-blend)*b*kinetic_r + blend*dynamic_vy
            # Body-frame longitudinal component includes the front lateral-force rotation.
            velocity += blend*h*(self._yaw_rate*self._lateral_speed-fy_front*sine/mass)
            velocity = _clamp(velocity, -cfg.max_reverse_mps, cfg.max_speed_mps)
            # Below 1mm/s at a zero command, static friction/servo deadband holds rest.
            if abs(velocity)<.001 and abs(target_v)<1e-5:
                velocity=0.
                self._yaw_rate=0.
                self._lateral_speed=0.
            car.speed_mps = velocity
            rear_lateral_speed = self._lateral_speed-b*self._yaw_rate
            middle_yaw = car.yaw+self._yaw_rate*h/2
            car.x += (velocity*math.cos(middle_yaw)-rear_lateral_speed*math.sin(middle_yaw))*h
            car.y += (velocity*math.sin(middle_yaw)+rear_lateral_speed*math.cos(middle_yaw))*h
            car.yaw = (car.yaw+self._yaw_rate*h+math.pi)%(2*math.pi)-math.pi
            car.distance_m += math.hypot(velocity,rear_lateral_speed)*h
            front_use = math.hypot(fx_front,fy_front)/front_grip
            rear_use = math.hypot(fx_rear,fy_rear)/rear_grip
            actual_use = min(1.,max(front_use,rear_use))
            demand = max(abs(demand_front)/max(cap_front,1e-8),
                         abs(demand_rear)/max(cap_rear,1e-8))
            # In the regularised parking branch centrifugal acceleration is reconstructed.
            lateral_accel = (1-blend)*velocity*kinetic_r + blend*force_lateral_accel
            self._telemetry.update(
                yaw_rate_rps=self._yaw_rate,lateral_speed_mps=rear_lateral_speed,
                cg_lateral_speed_mps=self._lateral_speed,lateral_accel_mps2=lateral_accel,
                grip_utilization=actual_use,grip_demand=demand,
                slipping=bool(blend>.5 and (actual_use>.95 or abs(alpha_front)>.16 or abs(alpha_rear)>.16)),
                front_slip_rad=alpha_front,rear_slip_rad=alpha_rear,
                applied_speed_target_mps=target_v,applied_steering_target_rad=target_delta,
                dynamic_weight=blend,
            )
