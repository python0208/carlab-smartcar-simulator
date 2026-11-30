"""实验 01：代码开启前摄像头，显示同一帧的灰度图。"""
import cv2
from smartcar_sim import Node

node = Node("camera_intro")

def on_image(frame):
    gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY)
    node.show_image("摄像头灰度图", gray, frame.frame_id)

node.create_subscription("/camera/front/image", on_image)
node.camera("front").open()
node.log("前摄像头已开启，试着修改灰度图为二值图。")
node.spin()
