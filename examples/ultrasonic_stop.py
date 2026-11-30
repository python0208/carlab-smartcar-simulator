"""从示例页载入：车辆位于停放车辆前，向后倒车，依据后超声波距离停车。"""
from smartcar_sim import Node, DriveCommand

node=Node('ultrasonic_stop')
drive=node.create_publisher('/vehicle/drive')
rear=None
last_reading=-10.0
last_log=-1.0
node.ultrasonic('rear').open()  # 改成 close() 可观察失去测距后自动停车
node.camera('rear').open()

def on_ranges(readings):
    global rear,last_reading
    value=next((r for r in readings if r['sensor']=='rear'),None)
    if value is not None:
        rear=value
        last_reading=value['time']

def control():
    global last_log
    # 无新测量或设备关闭时停车；无回波(valid=False)代表量程内无障碍。
    fresh=rear is not None and node.time-last_reading<0.35
    blocked=fresh and rear['valid'] and rear['distance_m']<0.20
    speed=-0.10 if fresh and not blocked else 0.0
    drive.publish(DriveCommand(speed,0.0))
    if node.time-last_log>.5:
        node.log(f"后超声波：{rear['distance_m'] if fresh else '无新数据'} m，指令 {speed} m/s")
        last_log=node.time

node.create_subscription('/ultrasonic/ranges',on_ranges)
node.create_timer(0.05,control)
node.spin()
