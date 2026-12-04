# CARLAB ADAS 实验

在工作台选择「ACC 跟车」「AEB 制动」或「车道保持＋避障」。要先验证运行效果，在编辑器选择「可直接运行 · ADAS 参考」下的对应示例，点击「载入」和「运行代码」。布置练习时可以选择同名模板填写控制逻辑。雷达面板显示实际推送给 Python 的前向检测帧。碰撞、制动时刻和任务结果可在「结果」查看并下载 JSON。

| 实验 | 场景和任务 | 通过条件 |
| --- | --- | --- |
| ACC 跟车 | 滨江竞速环道，发卡弯、连续 S 弯和两段不同弯径的转向区。前车先按 0.75 m/s 行驶，再减到 0.48 m/s，最后加速到 0.87 m/s | 完成一圈，无碰撞和出界，最小车距至少 0.25 米。3 秒后的采样中，至少 80% 的距离误差在 ±0.35 米内。车距沿车道测量，目标为 0.45 m + 1.2 s × 本车速度。 |
| AEB 制动 | 工业制动标定场，支持静止目标、前车制动和邻道车辆三种工况 | 本车以 1.0–1.3 m/s 通过预备线。同车道任务由 Python 持续发出零速指令，经车辆动力学减速。速度低于 0.02 m/s 且保持 1 秒，停车余量至少 0.15 米。邻道任务保持行驶并通过目标标记，避免误制动。 |
| 车道保持＋避障 | 校园施工绕行，在三个标定区域允许借用邻车道 | 绕开全部障碍，在每个 START / END 区域结束前回到原车道，按方向完成一圈。驶出道路、漏过检查点和未回到原车道均会判为未通过。 |

## Python 雷达接口

```python
from smartcar_sim import Node

node = Node("radar_practice")

def on_radar(frame):
    node.log(f"采样 #{frame['frame_id']}，时刻 {frame['time']:.2f}s")
    for hit in frame["detections"]:
        node.log(f"{hit['range_m']:.2f} m | {hit['azimuth_rad']:.2f} rad | {hit['range_rate_mps']:.2f} m/s")

node.create_subscription("/radar/front/detections", on_radar)
node.radar("front").open()
node.spin()
```

- 坐标原点在本车车头传感器处。方位角正值向左，距离变化率为负表示接近，正值表示远离。
- 基础模式为 10 Hz、70° 水平视场、8 米量程。平台计算二维可见目标，近目标可以遮挡远目标。一帧没有检测时仍发送空数组。
- 挑战模式增加 80 ms 仿真延迟，以及有界距离、方位和速度噪声和可复现的短时漏检。同一组设置和随机种子可用于重放比较。
- `frame["time"]` 为采样仿真时间。摄像头与雷达按独立频率运行，组合使用时按采样时间对齐。暂停时传感器与场景时间冻结，恢复后使用新的采样。
- 雷达回调中调用 `publish(DriveCommand(速度, 转角))` 会自动记录雷达帧号。若由定时器或相机回调发布，可用 `radar_frame_id=frame["frame_id"]` 标记仍然有效的雷达帧。迟到或来自暂停前的采样不能继续驱动车辆。
- `/vehicle/state` 提供本车状态。目标精确位置、速度、碰撞和通过条件由场景与判定使用，学生雷达消息只包含检测值。
- 这些参数是小车尺度的教学设置。传感器模拟的是检测输出层，未使用真实雷达硬件或波形。

## 地图和项目验收

滨江竞速环道和工业制动标定场有独立可编辑 Blender 源文件和 GLB。施工道具另有独立 Blender 源文件，校园地图根据实验配置摆放。所有物体尺寸与碰撞和雷达共用米制坐标。

```powershell
blender --background --factory-startup --python-exit-code 1 --python scripts/build_adas_assets.py
python scripts/verify_adas.py
python scripts/verify_adas_browser.py --subset adas --output .verification/adas
python scripts/verify_adas_browser.py --subset legacy --output .verification/legacy
```

浏览器验收需要先构建网页，以本机 Chrome 和独立数据目录运行。验收从网页菜单载入同一份参考代码。ACC 示例使用雷达控速、本车位姿与赛道参考线控向。避障示例使用本车位姿与已知施工区规划绕行。
