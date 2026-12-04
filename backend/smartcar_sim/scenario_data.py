"""Metre-scale scenario data shared with the Blender build. Standard library only."""
from dataclasses import dataclass
import hashlib
import json

if __package__:
    from . import acc_track
else:
    import acc_track


@dataclass(frozen=True)
class Experiment:
    key: str
    title: str
    map_id: str
    map_title: str
    summary: str
    objective: str
    example: str
    camera: str = 'front'
    length: float = 0.
    half_width: float = 0.
    variants: tuple = ('标准',)

    def public(self):
        return {
            'id': self.key, 'title': self.title, 'map_id': self.map_id, 'map_title': self.map_title,
            'summary': self.summary, 'objective': self.objective, 'example': self.example,
            'camera': self.camera, 'length_m': self.length, 'variants': self.variants,
            'radar': self.key in ADAS_IDS,
        }


LANE_CENTER = .36
FOLLOW_TIMEOUT_S = 100.
FOLLOW_GAP_BASE = .45
FOLLOW_GAP_TIME = 1.2
FOLLOW_MIN_GAP = .25
AEB_GATE = 3.
AEB_TARGET_REAR = 6.
AEB_MIN_GAP = .15
AEB_SPEED_BAND = (1., 1.3)
AEB_STOP_SPEED = .02
AEB_STOP_TIME = 1.
AVOID_HALF_WINDOW = 1.8
WORK_ZONES = ((2.7, 'cone', .23, .23, .30), (15.8, 'barrier', .16, .29, .25),
              (26.4, 'cone', .23, .23, .30))
ADAS_IDS = ('acc_follow', 'aeb', 'lane_avoid')
EXPERIMENTS = {
    'lane': Experiment('lane','车道保持','track','综合挑战赛道','双车道 · S 弯',
                       '视觉跟踪指定车道，连续完成 3 个有效圈。','lane_template'),
    'parking': Experiment('parking','垂直倒车入库','parking','垂直倒库训练场','垂直车位 · 周边障碍',
                          '车身完整入位，朝向误差 ≤10°，静止 2 秒且无碰撞。','parking_template','rear'),
    'acc_follow': Experiment('acc_follow','ACC 跟车','riverside','滨江竞速环道','起终点直道 · 发卡弯 · 连续 S 弯',
                             '在直道和连续弯中调整车距，跟随前车完成一圈。','acc_follow_template',
                             length=acc_track.CENTER_LENGTH,half_width=acc_track.HALF_WIDTH),
    'aeb': Experiment('aeb','AEB 制动','braking_lab','工业制动标定场','测距直道 · 双车道',
                       '以 1.0–1.3 m/s 通过预备线，再处理当前目标。','aeb_template',length=14.,half_width=.72,
                       variants=('静止目标','前车制动','邻道车辆')),
    'lane_avoid': Experiment('lane_avoid','车道保持＋避障','track','校园施工绕行','校园赛道 · 三处施工区',
                             '在指定区内绕过三个障碍并返回原车道，完成一圈。','lane_avoid_template'),
}


def work_zone_poses(sample_reference, lane_offset):
    return [(*sample_reference(station, lane_offset), kind, length, width, height)
            for station, kind, length, width, height in WORK_ZONES]


def work_zone_markers(sample_reference):
    for index,(station,*_) in enumerate(WORK_ZONES,1):
        for kind, offset in (('zone_entry',-AVOID_HALF_WINDOW),('zone_exit',AVOID_HALF_WINDOW)):
            x,y,yaw=sample_reference(station+offset,-.74)
            yield {'id':f'{kind}-{index}','kind':kind,'x':x,'y':y,'yaw':yaw,'speed':0.}


def layout_metadata(map_id):
    scene = next(item for item in EXPERIMENTS.values() if item.map_id == map_id)
    geometry = {'id':map_id, 'length_m':scene.length, 'half_width_m':scene.half_width,
                'lane_center_m':LANE_CENTER, 'start_rear_axle':[0.,LANE_CENTER,0.]}
    if map_id == 'riverside':
        geometry.update(start_rear_axle=list(acc_track.sample_lane(0.)),lane_length_m=acc_track.LANE_LENGTH,
                        circuit_points=acc_track.CENTER_POINTS,lane_center_m=acc_track.LANE_OFFSET)
    if map_id == 'braking_lab':
        geometry.update(arming_line_m=AEB_GATE, target_rear_m=AEB_TARGET_REAR)
    digest=hashlib.sha256(json.dumps(geometry,sort_keys=True).encode()).hexdigest()
    geometry.pop('circuit_points',None)
    return {**geometry, 'geometry_sha256':digest}
