"""ACC 练习。保持目标车距 0.45 + 1.2 × 本车速度（米）。"""
from smartcar_sim import Node, DriveCommand

node = Node("acc_practice")
drive = node.create_publisher()
ego_speed = 0.0
last_log = -1.0


def on_ego(state):
    global ego_speed
    ego_speed = state["speed_mps"]


def on_radar(frame):
    global last_log
    detections = frame["detections"]
    if frame["time"] - last_log >= 1.0:
        node.log(f"雷达 #{frame['frame_id']}  本车 {ego_speed:.2f} m/s  回波 {detections}")
        last_log = frame["time"]

    # TODO 根据方位角筛选同车道目标，注意邻道或短时无回波。
    # TODO 计算车距误差并利用距离变化率调节目标速度。
    target_speed = 0.0
    drive.publish(DriveCommand(target_speed, 0.0))


node.create_subscription("/vehicle/state", on_ego)
node.create_subscription("/radar/front/detections", on_radar)
node.radar("front").open()
node.camera("front").open()
node.spin()
