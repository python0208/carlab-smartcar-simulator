"""Scripted targets and task assessment. Student controls always pass through physics."""
from dataclasses import dataclass, asdict
from collections import deque
import math

import numpy as np

from . import scenario_data as config, acc_track
from .acc_course import lane_position, station_delta
from .radar import Radar, MOUNT_X
from .track import REFERENCE_POINTS, LANE_OFFSET, sample_reference, REFERENCE_LENGTH

REFERENCE = np.asarray(REFERENCE_POINTS)
EDGES = np.roll(REFERENCE, -1, axis=0) - REFERENCE
LENGTHS = np.linalg.norm(EDGES, axis=1)
STATIONS = np.r_[0., np.cumsum(LENGTHS)[:-1]]


def reference_station(x, y):
    delta=np.array((x,y))-REFERENCE
    fractions=np.clip(np.sum(delta*EDGES,axis=1)/LENGTHS**2,0.,1.)
    distances=np.sum((delta-fractions[:,None]*EDGES)**2,axis=1)
    i=int(distances.argmin())
    return float(STATIONS[i]+fractions[i]*LENGTHS[i])


def polygon(bounds):
    x,y,yaw,rear,front,half=bounds
    c,s=math.cos(yaw),math.sin(yaw)
    return [(x+c*u-s*v,y+s*u+c*v) for u,v in ((rear,-half),(front,-half),(front,half),(rear,half))]


def overlap(a, b):
    for poly in (a,b):
        for p,q in (zip(poly[:2],poly[1:3])):
            nx,ny=p[1]-q[1],q[0]-p[0]
            ap=[x*nx+y*ny for x,y in a]
            bp=[x*nx+y*ny for x,y in b]
            if max(ap)<min(bp) or max(bp)<min(ap):
                return False
    return True


@dataclass
class Actor:
    id: str
    kind: str
    x: float
    y: float
    yaw: float
    rear: float
    front: float
    half: float
    height: float
    speed: float = 0.

    @property
    def bounds(self):
        return self.x,self.y,self.yaw,self.rear,self.front,self.half

    def radar_target(self):
        return self.bounds,self.speed*math.cos(self.yaw),self.speed*math.sin(self.yaw)


class AdasTrial:
    def __init__(self, experiment, variant, profile, seed):
        self.kind=experiment
        self.variant=variant
        self.scene=config.EXPERIMENTS[experiment]
        self.radar=Radar(profile,seed)
        self.radar_sample=None
        self.lead_station=acc_track.LEAD_START_M
        self.actors=self._actors()
        self.reason=None
        self.events=[]
        self.trace=deque(maxlen=3000)
        self.metrics={}
        self.ego_velocity=(0.,0.)
        self.minimum_gap=None
        self.samples=self.in_band=0
        self.accel_sum=0.
        self.previous_speed=0.
        self.previous_time=0.
        self.armed=False
        self.brake_time=None
        self.target_braking=False
        self.hold=0.
        self.obstacle_index=0
        self.obstacle_passed=False
        self.offroad_count=0
        self.lane_departures=0
        self.track_station=0.
        self.lap_distance=0.
        self.recent_frames=deque(maxlen=8)

    def _actors(self):
        if self.kind=='lane_avoid':
            return [Actor(f'work-{i+1}',kind,x,y,yaw,-length/2,length/2,width/2,height)
                    for i,(x,y,yaw,kind,length,width,height) in enumerate(
                        config.work_zone_poses(sample_reference,LANE_OFFSET))]
        if self.kind=='acc_follow':
            return [Actor('lead','vehicle',*acc_track.sample_lane(self.lead_station),-.07,.33,.11,.21,.75)]
        rear=config.AEB_TARGET_REAR if self.variant!=1 else 4.20
        lane=-config.LANE_CENTER if self.variant==2 else config.LANE_CENTER
        return [Actor('target','vehicle',rear+.07,lane,0.,-.07,.33,.11,.21,.45 if self.variant==1 else 0.)]

    def reset_buffers(self):
        self.radar.clear()
        self.radar_sample=None
        self.recent_frames.clear()

    def enable_radar(self, enabled):
        self.radar.enable(enabled)
        if not enabled:
            self.reset_buffers()
        return {'sensor':'front',**self.radar.state()}

    def move_targets(self, time, dt, car):
        if self.kind=='lane_avoid':
            return
        lead=self.actors[0]
        if self.kind=='acc_follow':
            if time<7.:
                speed=.75
            elif time<9.:
                speed=.75-.135*(time-7.)
            elif time<16.:
                speed=.48
            elif time<19.:
                speed=.48+.13*(time-16.)
            else:
                speed=.87
            self.lead_station+=.5*(lead.speed+speed)*dt
            lead.x,lead.y,lead.yaw=acc_track.sample_lane(self.lead_station)
            lead.speed=speed
        elif self.variant==1:
            if self.target_braking or car.x>=config.AEB_GATE:
                if not self.target_braking:
                    self.record('lead_brake',time)
                self.target_braking=True
                speed=max(0.,lead.speed-dt)
            else:
                speed=lead.speed
            lead.x+=.5*(lead.speed+speed)*dt
            lead.speed=speed

    def record(self, event, time, detail=None):
        self.events.append({'type':event,'time_s':round(time,3),'detail':detail})

    def command(self, target_speed, source, radar_frame, time):
        if self.kind!='aeb' or not self.armed or self.brake_time is not None or target_speed!=0.:
            return
        if source.startswith('python:'):
            self.brake_time=time
            self.metrics['brake_trigger_s']=round(time,3)
            self.metrics['brake_radar_frame_id']=radar_frame
            self.record('brake_requested',time,radar_frame)

    def fail(self, reason, time):
        self.reason=reason
        self.record(reason,time)
        return 'failed'

    def collision(self, car, time):
        self.reason='adas_collision'
        self.metrics['impact_speed_mps']=round(abs(car.speed_mps),3)
        self.record(self.reason,time,self.metrics['impact_speed_mps'])

    def step(self, tick, time, dt, old, car, footprint, road_ok, lane_error, course, command):
        self.ego_velocity=((car.x+MOUNT_X*math.cos(car.yaw)-old[0]-MOUNT_X*math.cos(old[2]))/dt,
                           (car.y+MOUNT_X*math.sin(car.yaw)-old[1]-MOUNT_X*math.sin(old[2]))/dt)
        self.radar_sample=self.radar.step(tick,time,car,self.ego_velocity,[a.radar_target() for a in self.actors])
        if self.radar_sample:
            self.recent_frames.append(self.radar_sample)
        if not road_ok:
            self.offroad_count+=1
            return self.fail('adas_road_exit',time)

        accel=(car.speed_mps-self.previous_speed)/max(dt,time-self.previous_time)
        self.previous_speed=car.speed_mps
        self.previous_time=time
        if self.kind=='lane_avoid':
            return self._avoid(time,car,lane_error,course)

        if self.kind=='acc_follow':
            return self._follow(tick,time,car,footprint,accel)

        lead=self.actors[0]
        gap=lead.x+lead.rear-max(x for x,y in footprint)
        if abs(car.y-config.LANE_CENTER)>.21:
            self.lane_departures+=1
            return self.fail('adas_lane_departure',time)

        if not self.armed and car.x>=config.AEB_GATE:
            self.metrics['approach_speed_mps']=round(car.speed_mps,3)
            if not config.AEB_SPEED_BAND[0]<=car.speed_mps<=config.AEB_SPEED_BAND[1]:
                return self.fail('aeb_approach_speed',time)
            self.armed=True
            self.record('aeb_armed',time)
        if self.brake_time is not None and 'actual_brake_s' not in self.metrics and accel<-.20:
            self.metrics['actual_brake_s']=round(time,3)
            self.metrics['brake_response_delay_s']=round(time-self.brake_time,3)
        self.metrics.update(gap_m=round(gap,3),speed_mps=round(car.speed_mps,3),armed=self.armed)
        if tick%5==0:
            self.trace.append({'time_s':round(time,2),'gap_m':round(gap,3),'speed_mps':round(car.speed_mps,3),
                               'lead_speed_mps':round(lead.speed,3),'accel_mps2':round(accel,3)})
        if self.variant==2 and self.armed:
            if self.brake_time is not None or car.speed_mps<.80:
                return self.fail('aeb_false_brake',time)
            if car.x>config.AEB_TARGET_REAR+.75:
                return 'success'
        elif self.armed and abs(car.speed_mps)<config.AEB_STOP_SPEED:
            self.hold+=dt
            self.metrics['hold_s']=round(self.hold,2)
            if self.hold>=config.AEB_STOP_TIME-1e-8:
                if self.brake_time is None or not command:
                    return self.fail('aeb_watchdog_stop',time)
                self.metrics['stop_margin_m']=round(gap,3)
                if gap<config.AEB_MIN_GAP:
                    return self.fail('aeb_stop_margin',time)
                return 'success'
        else:
            self.hold=0.
        if time>=35.:
            return self.fail('adas_timeout',time)
        return None

    def _follow(self,tick,time,car,footprint,accel):
        station,error=lane_position(car.x,car.y)
        self.lap_distance+=station_delta(self.track_station,station)
        self.track_station=station
        if abs(error)>.21:
            self.lane_departures+=1
            return self.fail('adas_lane_departure',time)

        # Measure bumper clearance as distance along the driving lane.
        leader=self.actors[0]
        rear=lane_position(leader.x+leader.rear*math.cos(leader.yaw),
                           leader.y+leader.rear*math.sin(leader.yaw))[0]
        front=max(station_delta(station,lane_position(x,y)[0]) for x,y in footprint[1:3])
        gap=station_delta(station,rear)-front
        desired=config.FOLLOW_GAP_BASE+config.FOLLOW_GAP_TIME*max(0.,car.speed_mps)
        self.minimum_gap=gap if self.minimum_gap is None else min(gap,self.minimum_gap)
        if tick%5==0:
            self.trace.append({'time_s':round(time,2),'gap_m':round(gap,3),'desired_gap_m':round(desired,3),
                               'speed_mps':round(car.speed_mps,3),'lead_speed_mps':round(leader.speed,3),
                               'accel_mps2':round(accel,3)})
            if time>=3.:
                self.samples+=1
                self.in_band+=abs(gap-desired)<=.35
                self.accel_sum+=accel**2
        fraction=self.in_band/max(1,self.samples)
        progress=max(0.,min(1.,self.lap_distance/acc_track.LANE_LENGTH))
        self.metrics.update(min_gap_m=round(self.minimum_gap,3),gap_m=round(gap,3),desired_gap_m=round(desired,3),
                            lap_fraction=round(progress,4),in_band_fraction=round(fraction,4),
                            accel_rms_mps2=round(math.sqrt(self.accel_sum/max(1,self.samples)),3))
        if self.lap_distance>=acc_track.LANE_LENGTH:
            if fraction>=.80 and self.minimum_gap>=config.FOLLOW_MIN_GAP:
                self.record('acc_lap',time)
                return 'success'
            return self.fail('acc_gap_quality',time)
        if time>=config.FOLLOW_TIMEOUT_S or (time>=12. and self.lap_distance<.75):
            return self.fail('acc_gap_quality',time)
        return None

    def _avoid(self, time, car, lane_error, course):
        station=reference_station(car.x,car.y)
        delta=(station-self.track_station+REFERENCE_LENGTH/2)%REFERENCE_LENGTH-REFERENCE_LENGTH/2
        previous=self.track_station
        self.track_station+=delta
        if course.reason in ('reverse_gate','out_of_order'):
            return self.fail('avoid_wrong_route',time)
        window=next((start for start,*_ in config.WORK_ZONES
                     if abs(station-start)<=config.AVOID_HALF_WINDOW),None)
        if self.obstacle_index<len(config.WORK_ZONES):
            target=config.WORK_ZONES[self.obstacle_index][0]
            if previous<=target<self.track_station:
                self.obstacle_passed=True
            finish=target+config.AVOID_HALF_WINDOW
            if previous<=finish<self.track_station:
                if not self.obstacle_passed or abs(lane_error)>.19:
                    return self.fail('avoid_return_lane',time)
                self.obstacle_index+=1
                self.obstacle_passed=False
                self.record('avoid_cleared',time,self.obstacle_index)
        if window is None and abs(lane_error)>.19:
            self.lane_departures+=1
            return self.fail('adas_lane_departure',time)
        self.metrics.update(obstacles_cleared=self.obstacle_index,total_obstacles=len(config.WORK_ZONES),
                            in_work_zone=window is not None)
        if course.consecutive>=1 and self.obstacle_index==len(config.WORK_ZONES):
            return 'success'
        if time>=200.:
            return self.fail('adas_timeout',time)
        return None

    def state(self):
        return {'variant':self.variant,'reason':self.reason,'metrics':self.metrics.copy(),
                'radar':self.radar.state(),'actors':[asdict(actor) for actor in self.actors],
                'events':self.events[-8:],
                'markers':list(config.work_zone_markers(sample_reference)) if self.kind=='lane_avoid' else []}
