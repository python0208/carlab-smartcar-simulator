"""施工绕行练习。用摄像头保持车道，并在施工区内绕开障碍。"""
from smartcar_sim import Node, DriveCommand
import cv2

node = Node("avoid_practice")
drive = node.create_publisher()
radar_frame = None
last_display = -1.0


def on_radar(frame):
    global radar_frame
    radar_frame = frame


def on_image(frame):
    global last_display
    gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY)
    if frame.time - last_display >= 0.15:
        node.show_image("道路灰度图", gray, frame.frame_id)
        last_display = frame.time

    recent_radar = radar_frame if radar_frame and 0.0 <= frame.time - radar_frame["time"] <= 0.35 else None
    # TODO 根据图像拟合车道。用 recent_radar 辅助判定障碍和可通行方向。
    # TODO 实现「保持车道、绕过障碍、返回原车道」三个阶段。
    target_speed = 0.0
    steering = 0.0
    drive.publish(DriveCommand(target_speed, steering),
                  radar_frame_id=recent_radar["frame_id"] if recent_radar else None)


node.create_subscription("/radar/front/detections", on_radar)
node.create_subscription("/camera/front/image", on_image)
node.radar("front").open()
node.camera("front").configure(fov=100)
node.camera("front").open()
node.spin()
