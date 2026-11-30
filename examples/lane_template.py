"""车道保持练习：从真实相机帧提取车道，再发布控制。"""
import cv2
from smartcar_sim import Node, DriveCommand

node = Node("my_lane_controller")
drive = node.create_publisher("/vehicle/drive")

def on_image(frame):
    image = frame.image
    # TODO 1：灰度化、阈值分割，提取白色车道线
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 185, 255, cv2.THRESH_BINARY)
    # TODO 2：选取图像下方 ROI，找到本车道左右边界和中线
    # TODO 3：将图像中线偏差转换为转角（弧度），定期更新指令
    drive.publish(DriveCommand(speed_mps=0.0, steering_rad=0.0))
    node.show_image("我的二值化图", binary, frame.frame_id)

node.create_subscription("/camera/front/image", on_image)
node.camera("front").open()
node.spin()
