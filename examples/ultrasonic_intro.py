"""超声波读取示例：倒库场中观察障碍物距离。"""
from smartcar_sim import Node

node = Node("ultrasonic_intro")
last_log = -1.0

def on_ranges(readings):
    global last_log
    if node.time-last_log < 0.5: return
    last_log = node.time
    node.log(" | ".join(f"{r['sensor']}: {r['distance_m']:.2f} m" for r in readings))

node.create_subscription("/ultrasonic/ranges", on_ranges)
node.camera("rear").open()
node.spin()
