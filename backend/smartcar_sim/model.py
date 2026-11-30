"""Authoritative four-wheel car dynamics and planar teaching world (metres, radians)."""
from dataclasses import dataclass, asdict
import math
from collections import deque
from .scoring import Score
from .physics import VehiclePhysics, validate_config
from .track import LANE_POINTS, TRACK_OBSTACLES
import numpy as np

DT = .02
WHEELBASE = .26
GOAL = {"x": 0., "y": -1.03, "yaw": math.pi / 2}
BAY = (-.20, .20, -1.25, -.55)
OBSTACLES = [(-.775, -.425, -1.225, -.575), (.425, .775, -1.225, -.575)]

def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi

def lane_path():
    # Blender and task evaluation consume the same geometry. This reference is
    # deliberately not read by the vehicle physics or the student's controller.
    return np.asarray(LANE_POINTS)

PATH = lane_path()
SEGMENTS = np.roll(PATH, -1, axis=0) - PATH
LENGTHS = np.linalg.norm(SEGMENTS, axis=1)
STATIONS = np.r_[0, np.cumsum(LENGTHS)][:-1]
TRACK_LENGTH = float(LENGTHS.sum())
LANE_OBSTACLES = tuple(tuple(item['box']) for item in TRACK_OBSTACLES)

def lane_projection(x, y):
    p = np.array([x,y])
    fractions = np.clip(((p-PATH)*SEGMENTS).sum(axis=1)/(LENGTHS**2),0,1)
    projected = PATH + fractions[:,None]*SEGMENTS
    distances = np.linalg.norm(projected-p, axis=1)
    i = int(distances.argmin())
    v=p-projected[i]; cross=SEGMENTS[i][0]*v[1]-SEGMENTS[i][1]*v[0]
    return float(distances[i]) * (1 if cross >= 0 else -1), float(STATIONS[i]+fractions[i]*LENGTHS[i])

def footprint(x, y, yaw):
    c,s=math.cos(yaw),math.sin(yaw)
    return [(x+a*c-b*s,y+a*s+b*c) for a,b in [(-.07,-.11),(.33,-.11),(.33,.11),(-.07,.11)]]

def intersects(poly, box):
    other=[(box[0],box[2]),(box[1],box[2]),(box[1],box[3]),(box[0],box[3])]
    for shape in (poly,other):
        for a,b in zip(shape,shape[1:]+shape[:1]):
            axis=(-(b[1]-a[1]),b[0]-a[0])
            p=[v[0]*axis[0]+v[1]*axis[1] for v in poly]
            q=[v[0]*axis[0]+v[1]*axis[1] for v in other]
            if max(p)<min(q) or max(q)<min(p): return False
    return True

def ray_box(x,y,dx,dy,box):
    near,far=0.,3.
    for origin,direction,lo,hi in [(x,dx,box[0],box[1]),(y,dy,box[2],box[3])]:
        if abs(direction)<1e-9:
            if origin<lo or origin>hi: return 3.
        else:
            a,b=sorted(((lo-origin)/direction,(hi-origin)/direction))
            near=max(near,a); far=min(far,b)
            if far<near: return 3.
    return max(.03,near) if far>=near else 3.

@dataclass
class Car:
    x: float = 0.
    y: float = -3.7
    yaw: float = 0.
    speed_mps: float = 0.
    steering_rad: float = 0.
    distance_m: float = 0.

class Simulation:
    def __init__(self):
        self.physics=VehiclePhysics()
        self.reset("lane")

    def reset(self, experiment="lane", variant=0):
        self.experiment=experiment
        self.start_variant=variant
        self.car=Car() if experiment=="lane" else Car(x=1.1,y=0.)
        if variant==2 and experiment=="parking": self.car=Car(x=.6,y=0.,yaw=math.pi/2)
        elif variant:
            self.car.x+=.04*variant; self.car.y+=.025*variant; self.car.yaw+=.025*variant
        self.time=0.; self.tick=0; self.command=(0.,0.); self.last_command=-10.
        self.running=False; self.result="ready"; self.laps=0; self.progress=0.
        self.lane_error=0.; self.error_sum=0.; self.max_error=0.; self.samples=0
        self.departures=0; self.was_out=False; self.hold=0.; self.collisions=0
        self.previous_station=lane_projection(self.car.x,self.car.y)[1]
        self.score=Score(experiment)
        self.command_trace=deque(maxlen=2000)
        self.control_source="none"; self.source_frame_id=None
        self.requested_command=(0.,0.)
        self.limit_reasons=[]
        self.physics.reset()

    def drive(self, speed, steering, source="python", frame_id=None):
        if not math.isfinite(speed) or not math.isfinite(steering):
            raise ValueError("速度与转角必须是有限数值")
        cfg=self.physics.config
        accepted_speed=max(-cfg.max_reverse_mps,min(cfg.max_speed_mps,speed))
        accepted_steering=max(-cfg.max_steering_rad,min(cfg.max_steering_rad,steering))
        self.limit_reasons=[]
        if not math.isclose(speed,accepted_speed,abs_tol=1e-8): self.limit_reasons.append(f'请求速度 {speed:.2f} m/s 超出车辆上限，接收 {accepted_speed:.2f} m/s')
        if not math.isclose(steering,accepted_steering,abs_tol=1e-8): self.limit_reasons.append(f'请求转角 {math.degrees(steering):.1f}° 超出 ±{math.degrees(cfg.max_steering_rad):.1f}°，接收 {math.degrees(accepted_steering):.1f}°')
        self.command=(accepted_speed,accepted_steering)
        self.last_command=self.time
        self.control_source=source; self.source_frame_id=frame_id; self.requested_command=(speed,steering)
        self.command_trace.append({"time":round(self.time,4),"source":source,"source_frame_id":frame_id,"requested_speed_mps":speed,"requested_steering_rad":steering,"speed_mps":self.command[0],"steering_rad":self.command[1],"limited":bool(self.limit_reasons),"limit_reasons":self.limit_reasons.copy()})

    def stop(self):
        self.drive(0.,0.,source="system:stop")
        self.car.speed_mps=0.; self.running=False
        self.physics.reset()

    def step(self):
        if not self.running: return
        self.time+=DT; self.tick+=1
        target_v,target_s=self.command if self.time-self.last_command<.5 else (0.,self.car.steering_rad)
        car=self.car
        old=(car.x,car.y,car.yaw)
        self.physics.step(car,target_v,target_s,DT)
        poly=footprint(car.x,car.y,car.yaw)
        bounds=8.5 if self.experiment=="lane" else 3.8
        collision=any(abs(x)>bounds or abs(y)>(6.5 if self.experiment=="lane" else 3.3) for x,y in poly)
        boxes=OBSTACLES if self.experiment=="parking" else LANE_OBSTACLES
        collision |= any(intersects(poly,b) for b in boxes)
        if collision:
            car.x,car.y,car.yaw=old; self.collisions+=1; self.score.add("collision",self.time); self.result="collision"; self.stop(); return
        if self.experiment=="lane":
            self.lane_error,station=lane_projection(car.x,car.y)
            delta=(station-self.previous_station+TRACK_LENGTH/2)%TRACK_LENGTH-TRACK_LENGTH/2
            self.progress+=delta; self.previous_station=station
            self.laps=max(0,int(self.progress/TRACK_LENGTH))
            self.samples+=1; self.error_sum+=abs(self.lane_error); self.max_error=max(self.max_error,abs(self.lane_error))
            out=abs(self.lane_error)>.19
            if out and not self.was_out:
                self.departures+=1; self.score.add("lane_departure",self.time)
            self.was_out=out if not self.was_out else abs(self.lane_error)>.15
            self.score.observe(self.time,car.speed_mps)
            if self.laps>=3: self.result="success"; self.stop()
        else:
            inside=all(BAY[0]<=x<=BAY[1] and BAY[2]<=y<=BAY[3] for x,y in poly)
            aligned=abs(wrap(car.yaw-GOAL['yaw']))<=math.radians(10)
            self.hold=self.hold+DT if inside and aligned and abs(car.speed_mps)<.02 else 0.
            self.score.observe(self.time,car.speed_mps,near_goal=math.hypot(car.x-GOAL["x"],car.y-GOAL["y"])<.35,parked_valid=inside and aligned)
            if self.hold>=2.: self.result="success"; self.stop()

    def configure_physics(self,settings):
        if self.running: raise ValueError('请先停止实验再调整车辆物理参数')
        config=validate_config({**asdict(self.physics.config),**settings})
        if not math.isclose(config.front_cg_m+config.rear_cg_m,WHEELBASE,abs_tol=1e-8): raise ValueError('前后质心距离之和必须与模型轴距 0.26m 一致')
        self.physics=VehiclePhysics(config)
        self.command=(0.,0.)
        self.requested_command=(0.,0.)
        self.limit_reasons=[]
        return asdict(config)

    def ranges(self):
        c=self.car; results=[]
        mounts=[('front',.33,0,0),('rear',-.07,0,math.pi),('left',.13,.11,math.pi/2),('right',.13,-.11,-math.pi/2)]
        boxes=OBSTACLES if self.experiment=='parking' else LANE_OBSTACLES
        for name,a,b,angle in mounts:
            x=c.x+a*math.cos(c.yaw)-b*math.sin(c.yaw); y=c.y+a*math.sin(c.yaw)+b*math.cos(c.yaw)
            d=3.
            for offset in np.linspace(-math.pi/12,math.pi/12,7):
                theta=c.yaw+angle+offset
                for box in boxes: d=min(d,ray_box(x,y,math.cos(theta),math.sin(theta),box))
            results.append({'sensor':name,'distance_m':round(d,3),'valid':d<3.,'time':self.time})
        return results

    def state(self):
        return {'experiment':self.experiment,'time':round(self.time,4),'tick':self.tick,'running':self.running,'result':self.result,
                'physics':{'config':asdict(self.physics.config),'telemetry':self.physics.telemetry()},'car':asdict(self.car),'goal':GOAL,'ranges':self.ranges(),'score':self.score.state(),
                'control':{'limited':bool(self.limit_reasons),'limit_reasons':self.limit_reasons,'active':bool(self.running and self.time-self.last_command<.5),'requested_speed_mps':self.requested_command[0],'requested_steering_rad':self.requested_command[1],'applied_speed_mps':self.command[0] if self.time-self.last_command<.5 else 0.,'applied_steering_rad':self.command[1],'last_source':self.control_source,'source_frame_id':self.source_frame_id,'age_s':round(max(0,self.time-self.last_command),3)},
                'metrics':{'laps':self.laps,'lane_error_m':round(self.lane_error,4),'mean_error_m':round(self.error_sum/max(1,self.samples),4),
                           'max_error_m':round(self.max_error,4),'departures':self.departures,'collisions':self.collisions,'parking_hold_s':round(self.hold,2)}}
