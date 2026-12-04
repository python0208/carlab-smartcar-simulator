"""Deterministic 2-D radar detections expressed in the ego sensor frame."""
from collections import deque
import math
import random

FOV_DEG = 70.
MAX_RANGE = 8.
RATE_HZ = 10
PERIOD_TICKS = 5  # World integration step is 20 ms.
MOUNT_X = .33
PROFILES = {'basic': {'delay_ticks':0,'range_noise_m':0.,'angle_noise_deg':0.,'rate_noise_mps':0.,'miss_every':0},
            'challenge': {'delay_ticks':4,'range_noise_m':.02,'angle_noise_deg':1.,'rate_noise_mps':.05,'miss_every':13}}


def local_hit(origin, direction, rectangle, max_range):
    """Ray entry into an oriented rectangle (x, y, yaw, rear, front, half width)."""
    x,y,yaw,rear,front,half = rectangle
    c,s=math.cos(yaw),math.sin(yaw)
    ox,oy=origin[0]-x,origin[1]-y
    dx,dy=direction
    near,far=0.,max_range
    for p,v,low,high in ((c*ox+s*oy,c*dx+s*dy,rear,front),(-s*ox+c*oy,-s*dx+c*dy,-half,half)):
        if abs(v)<1e-12:
            if not low <= p <= high:
                return None
            continue
        first, last=sorted(((low-p)/v,(high-p)/v))
        near=max(near,first)
        far=min(far,last)
        if near>far:
            return None
    return near


class Radar:
    def __init__(self, profile='basic', seed=7):
        self.profile=profile
        self.seed=seed
        self.settings=PROFILES[profile]
        self.random=random.Random(seed)
        self.enabled=False
        self.latest=None
        self.pending=deque()
        self.sequence=0

    def enable(self, enabled):
        if enabled != self.enabled:
            self.clear()
        self.enabled=enabled

    def clear(self):
        self.pending.clear()
        self.latest=None

    def state(self):
        return {'enabled':self.enabled,'profile':self.profile,'seed':self.seed,'max_range_m':MAX_RANGE,
                'fov_deg':FOV_DEG,'rate_hz':RATE_HZ,**self.settings,'sample':self.latest}

    def step(self, tick, time, car, ego_velocity, targets):
        if not self.enabled:
            return None
        if tick % PERIOD_TICKS == 0:
            self.sequence += 1
            hits=self._measure(car,ego_velocity,targets)
            self.pending.append((tick+self.settings['delay_ticks'],
                                 {'frame_id':self.sequence,'tick':tick,'time':round(time,4),'detections':hits}))
        if self.pending and self.pending[0][0] <= tick:
            _,self.latest=self.pending.popleft()
            return self.latest
        return None

    def _measure(self, car, ego_velocity, targets):
        x=car.x+MOUNT_X*math.cos(car.yaw)
        y=car.y+MOUNT_X*math.sin(car.yaw)
        origin=(x,y)
        nearest={}
        # Sample the horizontal beam. Keep the nearest visible hit per target.
        for degrees in range(-35,36):
            angle=math.radians(degrees)
            heading=car.yaw+angle
            direction=(math.cos(heading),math.sin(heading))
            winner=None
            distance=MAX_RANGE
            for index, (bounds, vx, vy) in enumerate(targets):
                hit=local_hit(origin,direction,bounds,distance)
                if hit is not None and hit<distance:
                    winner,distance=index,hit
            if winner is None or winner in nearest and nearest[winner][0] <= distance:
                continue
            _,vx,vy=targets[winner]
            rate=(vx-ego_velocity[0])*direction[0]+(vy-ego_velocity[1])*direction[1]
            nearest[winner]=(distance,angle,rate)
        output=[]
        for index,(distance,angle,rate) in sorted(nearest.items()):
            if self.settings['miss_every'] and (self.sequence+index)%self.settings['miss_every']==0:
                continue
            r=self.random
            distance=max(0.,min(MAX_RANGE,distance+r.uniform(-1,1)*self.settings['range_noise_m']))
            angle+=math.radians(r.uniform(-1,1)*self.settings['angle_noise_deg'])
            rate+=r.uniform(-1,1)*self.settings['rate_noise_mps']
            output.append({'range_m':round(distance,4),'azimuth_rad':round(angle,5),'range_rate_mps':round(rate,4)})
        return sorted(output,key=lambda hit:hit['range_m'])
