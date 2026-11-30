"""参考：已知位姿的倒车纯跟踪控制，每 50ms 闭环更新。"""
import math
import numpy as np
import cv2
from smartcar_sim import Node, DriveCommand

node = Node("parking_reference")
drive = node.create_publisher("/vehicle/drive")
state = None
theta = np.linspace(0, math.pi/2, 180)
radius = 1.03
path = np.column_stack((radius-radius*np.sin(theta), -radius+radius*np.cos(theta)))

def on_state(message):
    global state
    state = message

def on_rear_image(frame):
    image=frame.image.copy()
    cv2.putText(image,'Rear view | pose-feedback control',(8,20),cv2.FONT_HERSHEY_SIMPLEX,.4,(0,180,255),1)
    node.show_image('后视观察 · 位姿反馈控制',image,frame.frame_id,camera='rear')

def control():
    if state is None: return
    p = np.array([state['x'], state['y']])
    distance = float(np.linalg.norm(p-path[-1]))
    if distance < 0.025:
        drive.publish(DriveCommand(0.0, 0.0))
        return
    nearest = int(np.linalg.norm(path-p, axis=1).argmin())
    target = path[min(len(path)-1, nearest+14)]
    dx,dy = target-p
    local_y = -math.sin(state['yaw'])*dx + math.cos(state['yaw'])*dy
    steering = math.atan(2*0.26*local_y/max(dx*dx+dy*dy,0.008))
    speed = -min(0.16,max(0.06,distance*0.8))
    drive.publish(DriveCommand(speed, steering))

node.create_subscription("/vehicle/state", on_state)
node.create_subscription("/camera/rear/image", on_rear_image)
node.create_timer(0.05, control)
node.camera("rear").open()
node.log("倒库控制开始：依据车辆实际位姿反馈，驶入车位后持续静止 2 秒。")
node.spin()
