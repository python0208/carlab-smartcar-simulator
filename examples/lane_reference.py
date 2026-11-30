"""参考：真实相机像素 -> 二值化 -> 双侧白线 -> 拟合 -> 中心线 -> Python 控制。"""
from smartcar_sim import Node, DriveCommand
from smartcar_sim.vision import LaneTracker

node = Node("vision_lane_reference")
drive = node.create_publisher("/vehicle/drive")
tracker = LaneTracker(lane_width=0.60, wheelbase=0.26)
last_display_time = -1.0

def on_image(frame):
    global last_display_time
    result = tracker.process(frame.image, frame.config)
    # 每次相机回调都计算并发布指令；平台只执行这里产生的速度和转角。
    drive.publish(DriveCommand(result.speed, result.steering))
    # 展示限频，避免 JPEG 编码/网络回显抢占控制回调。
    if frame.time-last_display_time >= 0.10:
        last_display_time = frame.time
        node.show_pipeline(result.stages, frame.frame_id, camera=frame.camera,
                           metrics={**result.metrics, "source_frame_id":frame.frame_id})

node.create_subscription("/camera/front/image", on_image)
node.camera("front").configure(fov=100)
node.camera("front").open()
node.log("Python 视觉闭环：不订阅地图或车辆位姿。两侧有像素则检测；虚线间隙会明确标注推算。")
node.spin()
