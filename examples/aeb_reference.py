"""可直接运行的 AEB 示例。使用本车速度和同车道雷达回波触发制动。"""
import math

from smartcar_sim import Node, DriveCommand

node = Node("aeb_reference")
drive = node.create_publisher()
speed = 0.0
braking = False


def on_ego(state):
    global speed
    speed = state["speed_mps"]


def on_radar(frame):
    global braking
    for hit in frame["detections"]:
        lateral = hit["range_m"] * math.sin(hit["azimuth_rad"])
        forward = hit["range_m"] * math.cos(hit["azimuth_rad"])
        closing = -hit["range_rate_mps"]
        brake_distance = .48 + .32 * speed ** 2
        if not braking and abs(lateral) < .24 and speed >= .95 and closing > .18 and forward < brake_distance:
            braking = True
            node.log(f"雷达 #{frame['frame_id']}，前方目标 {forward:.2f} m，触发制动")
    drive.publish(DriveCommand(0.0 if braking else 1.2, 0.0))


node.create_subscription("/vehicle/state", on_ego)
node.create_subscription("/radar/front/detections", on_radar)
node.radar("front").open()
node.camera("front").open()
node.spin()
