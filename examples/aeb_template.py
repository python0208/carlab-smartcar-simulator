"""AEB 练习。先驶过预备线，再判断何时制动。"""
from smartcar_sim import Node, DriveCommand

node = Node("aeb_practice")
drive = node.create_publisher()
ego_speed = 0.0
last_log = -1.0


def on_ego(state):
    global ego_speed
    ego_speed = state["speed_mps"]


def on_radar(frame):
    global last_log
    if frame["time"] - last_log >= 0.5:
        node.log(f"本车 {ego_speed:.2f} m/s，雷达 #{frame['frame_id']}：{frame['detections']}")
        last_log = frame["time"]

    # TODO 筛出本车道目标，估计碰撞风险与所需制动距离。
    # TODO 补上入场速度、危险触发和停稳阶段的控制。
    target_speed = 0.0
    drive.publish(DriveCommand(target_speed, 0.0))


node.create_subscription("/vehicle/state", on_ego)
node.create_subscription("/radar/front/detections", on_radar)
node.radar("front").open()
node.camera("front").open()
node.spin()
