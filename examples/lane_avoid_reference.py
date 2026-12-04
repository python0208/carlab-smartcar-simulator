"""可直接运行的绕行示例。使用已知施工区和本车位姿跟踪预设绕行路线。"""
import math

from smartcar_sim import Node, DriveCommand
from smartcar_sim.adas import reference_station
from smartcar_sim.scenario_data import WORK_ZONES
from smartcar_sim.track import sample_reference

node = Node("lane_avoid_reference")
drive = node.create_publisher()


def on_ego(car):
    station = reference_station(car["x"], car["y"])
    look_ahead = station + .32
    distance_to_zone = min(abs(look_ahead - zone[0]) for zone in WORK_ZONES)
    blend = .5 + .5 * math.cos(math.pi * max(0.0, min(1.0, (distance_to_zone - .43) / 1.02)))
    goal_x, goal_y, _ = sample_reference(look_ahead, .30 - .60 * blend)
    dx, dy = goal_x - car["x"], goal_y - car["y"]
    lateral_goal = -math.sin(car["yaw"]) * dx + math.cos(car["yaw"]) * dy
    steering = math.atan(.52 * lateral_goal / max(.04, dx * dx + dy * dy))
    drive.publish(DriveCommand(.44, steering))


node.create_subscription("/vehicle/state", on_ego)
node.radar("front").open()
node.camera("front").open()
node.log("绕行演示使用已知施工区规划路线。打开「感知」和「雷达」可观察同一场景。")
node.spin()
