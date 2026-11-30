"""垂直倒库练习：已知目标车位，通过状态反馈规划并控制倒车。"""
from smartcar_sim import Node, DriveCommand

node = Node("my_parking_controller")
drive = node.create_publisher("/vehicle/drive")
state = None

def on_state(message):
    global state
    state = message

def control():
    if state is None: return
    # state['x'], state['y'], state['yaw']：后轴中点位姿，单位 m / rad
    # state['goal']：目标后轴位姿
    # TODO：规划倒车路径，依据当前位姿更新速度和前轮转角
    drive.publish(DriveCommand(0.0, 0.0))

node.create_subscription("/vehicle/state", on_state)
node.create_timer(0.05, control)
node.camera("rear").open()
node.spin()
