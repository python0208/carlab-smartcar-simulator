"""速度和转向的独立实验。修改下面两个常量，对照控制指令与实际运动。"""
import math
from smartcar_sim import Node, DriveCommand

TARGET_SPEED = 0.25       # m/s；负值倒车；0 停车
STEERING_DEG = 0.0       # 度；正值向左，负值向右。试改成 +15 或 -15。
DURATION = 6.0           # 仿真秒；超过后停车并结束

node = Node('drive_basics')
drive = node.create_publisher('/vehicle/drive')
node.camera('front').open()

def control():
    if node.time >= DURATION:
        drive.publish(DriveCommand(0.0,0.0))
        node.log('指令实验完成：请比较三次运行的轨迹与命令记录。')
        node.close()
        return
    drive.publish(DriveCommand(TARGET_SPEED, math.radians(STEERING_DEG)))

node.create_timer(0.05,control)
node.log(f'本次指令：速度 {TARGET_SPEED}m/s，转角 {STEERING_DEG}°。未使用车道算法。')
node.spin()
