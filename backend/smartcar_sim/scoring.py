"""Transparent teaching deductions. Evaluation never supplies steering or vehicle poses."""
RULES = {
    'lane_departure': {'points':5,'label':'驶出指定车道','description':'后轴偏离车道中心超过 0.19m；回到 0.15m 内才重新计次。'},
    'collision': {'points':20,'label':'碰撞','description':'车体轮廓触碰停车障碍物或场地边界，停止实验。'},
    'overspeed': {'points':2,'label':'持续超速','description':'车道实验超过 0.65m/s、倒库超过 0.25m/s，持续 1 秒；每段超速计一次。'},
    'parking_timeout': {'points':5,'label':'倒库超时','description':'倒库超过 60 秒，单次实验扣一次。'},
    'invalid_parking': {'points':5,'label':'停车位置或朝向不合格','description':'接近目标且停车 3 秒，车体未完整入库或朝向误差超过 10°。'},
    'camera_off': {'points':5,'label':'视觉实验未开启前摄像头','description':'车道实验运动时前摄像头关闭持续 1 秒，每段计一次。'},
}

class Score:
    def __init__(self,experiment):
        self.experiment=experiment; self.events=[]; self.deductions=0; self._since={}; self._active=set()
    def add(self,rule,time):
        points=min(RULES[rule]['points'],100-self.deductions)
        if points<=0: return
        self.deductions+=points
        self.events.append({'rule':rule,'label':RULES[rule]['label'],'points':points,'time':round(time,2),'total':100-self.deductions})
    def episode(self,rule,condition,time,hold=1.):
        if not condition:
            self._since.pop(rule,None); self._active.discard(rule); return
        start=self._since.setdefault(rule,time)
        if time-start>=hold-1e-8 and rule not in self._active:
            self.add(rule,time); self._active.add(rule)
    def observe(self,time,speed,near_goal=False,parked_valid=False):
        self.episode('overspeed',abs(speed)>(.65 if self.experiment=='lane' else .25),time)
        if self.experiment=='parking':
            if time>=60 and 'parking_timeout' not in self._active:
                self.add('parking_timeout',time); self._active.add('parking_timeout')
            self.episode('invalid_parking',near_goal and abs(speed)<.02 and not parked_valid,time,3.)
    def state(self):
        return {'total':max(0,100-self.deductions),'deductions':self.deductions,'events':self.events[-100:]}
