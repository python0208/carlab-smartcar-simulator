"""可直接运行的 ACC 跟车示例。雷达控速，本车位姿与赛道参考线控向。"""
import math

from smartcar_sim import Node, DriveCommand
from smartcar_sim.acc_course import lane_position, station_delta
from smartcar_sim.acc_track import sample_lane

node = Node("acc_follow_reference")
drive = node.create_publisher()
ego = None
previous_speed = 0.0
last_detection = -1.0
last_log = -1.0


def on_ego(car):
    global ego
    ego = car


def on_radar(frame):
    global previous_speed, last_detection, last_log
    if ego is None:
        return

    x, y, yaw = ego["x"], ego["y"], ego["yaw"]
    speed = ego["speed_mps"]
    station, _ = lane_position(x, y)
    goal_x, goal_y, _ = sample_lane(station + .58)
    dx, dy = goal_x - x, goal_y - y
    lateral_goal = -math.sin(yaw) * dx + math.cos(yaw) * dy
    steering = math.atan(.52 * lateral_goal / max(.04, dx * dx + dy * dy))

    # 在弯道上，前车可以偏离雷达朝向的正前方。把回波投到赛道坐标后再筛选。
    sensor_x = x + .33 * math.cos(yaw)
    sensor_y = y + .33 * math.sin(yaw)
    sensor_station, _ = lane_position(sensor_x, sensor_y)
    candidates = []
    for detection in frame["detections"]:
        direction = yaw + detection["azimuth_rad"]
        distance = detection["range_m"]
        hit_x = sensor_x + distance * math.cos(direction)
        hit_y = sensor_y + distance * math.sin(direction)
        hit_station, hit_error = lane_position(hit_x, hit_y)
        gap = station_delta(sensor_station, hit_station)
        if abs(hit_error) < .22 and 0 < gap < 5.0:
            candidates.append((gap, hit_station, detection))

    now = frame["time"]
    if candidates:
        gap, hit_station, target = min(candidates, key=lambda hit: hit[0])
        _, _, target_heading = sample_lane(hit_station)
        ray_heading = yaw + target["azimuth_rad"]
        lead_projection = max(.50, math.cos(target_heading - ray_heading))
        lead_speed = (target["range_rate_mps"] + speed * math.cos(target["azimuth_rad"])) / lead_projection
        target_speed = (lead_speed + 1.3 * (gap - .45)) / (1 + 1.3 * 1.2)
        previous_speed = max(0.0, min(1.2, target_speed))
        last_detection = now
        if now - last_log >= 2.0:
            node.log(f"雷达 #{frame['frame_id']}，沿车道车距 {gap:.2f} m，目标车速 {previous_speed:.2f} m/s")
            last_log = now
    elif now - last_detection > .30:
        previous_speed = 0.0

    drive.publish(DriveCommand(previous_speed, steering))


node.create_subscription("/vehicle/state", on_ego)
node.create_subscription("/radar/front/detections", on_radar)
node.radar("front").open()
node.camera("front").open()
node.spin()
