# CARLAB 智能车仿真教学平台

在自己的电脑上，用 Python 控制四轮仿真小车，完成摄像头感知、车道保持和垂直倒车入库实验。面向课堂教学与学生自主练习，采用 Windows 本地服务、浏览器工作区和 Blender 原创地图。

![综合挑战赛道](frontend/public/assets/promo.png)

## 学生：下载后部署

**请从 [Releases](https://github.com/python0208/carlab-smartcar-simulator/releases/latest) 下载名称以 `CARLAB-student-` 开头的 Windows 学生包。** 它包含已构建网页与离线依赖。GitHub 的 **Code → Download ZIP** 是开发源码，需要自行构建。

1. 使用 Windows 10/11 x64，先安装 [Python 3.12 x64](https://www.python.org/downloads/release/python-31210/)；已验证版本为 3.12.10。
2. 完整解压学生包，打开“学生部署说明.html”。不要在压缩包中直接运行。
3. 双击“启动实验室.bat”。首次从包内 `wheelhouse` 创建独立环境并离线安装依赖，之后保持启动窗口打开。
4. 浏览器访问 `http://127.0.0.1:8765/`。载入“入门 · 开启摄像头”，运行后查看彩色原图与 Python 灰度处理图。

学生不需要安装 Node.js、Blender、ROS 或 Docker。Python 本体安装程序不包含在学生包中。运行时只保留一个仿真控制页面；切到后台或断开会停车并关闭设备。

- `检查运行环境.bat`：检查 Python 版本、位数、部署文件和依赖；首次尚无环境时提示“待初始化”。
- `关闭实验室.bat`：正常关闭本机服务。
- 端口被占用：成对使用 `启动实验室.bat --port 8766`、`关闭实验室.bat --port 8766`。
- 作业代码与结果保存在 `.smartcar-data/`。更换电脑时重新解压安装，保留自己的数据目录，不复制旧虚拟环境。

## 已实现功能

- **四轮教学小车**：发布速度和等效前轮转角，支持前进、倒车与转向；显示请求、限幅后和实际指令。
- **真实图像闭环**：Python 打开仿真摄像头后获取实际场景渲染像素，可展示二值化、白线检测、边界拟合、中心线和控制结果。
- **复杂双车道**：发车直道、东西侧 S 弯与北侧组合弯；2 个锥桶、4 个护墩同时进入模型、碰撞和超声波计算。
- **垂直倒库**：已知车辆后轴位姿及目标位姿的反馈控制，支持相机和四向超声波。
- **教学动力学**：加减速、指令延迟、转向响应、侧偏与附着限制；停止后可以调整参数。
- **评分与追溯**：出界、碰撞和持续超速等事件记录；控制来源、源帧号与处理图对应。

车辆只执行代码发出的控制指令，地图路线用于评价，不用于自动转向。动力学参数尚未实车标定；倒库参考例程使用已知位姿，传感器采用教学近似，详见 [资产说明](docs/ASSET_GUIDE.md) 和 [地图验收](docs/复杂地图验收.md)。

## Python 示例

在网页编辑器运行下列代码，前摄像头开启，并回显同一采集帧的灰度图：

```python
import cv2
from smartcar_sim import Node, DriveCommand

node = Node("student")
drive = node.create_publisher("/vehicle/drive")

def on_image(frame):
    gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY)
    node.show_image("灰度图", gray, frame.frame_id)
    drive.publish(DriveCommand(speed_mps=0.0, steering_rad=0.0))

node.create_subscription("/camera/front/image", on_image)
node.camera("front").open()
node.spin()
```

图像为 BGR `uint8` 数组；速度单位为 m/s，前轮转角单位为 rad，正值向左。位姿原点为后轴中点，X 向前、Y 向左、Z 向上。运行后访问 `/learn` 查看完整示例和接口。

| 话题 | 内容 |
| --- | --- |
| `/vehicle/drive` | `DriveCommand(speed_mps, steering_rad)` |
| `/vehicle/state` | 后轴位姿、实际速度、转角、距离、时间和目标位姿 |
| `/vehicle/dynamics` | 横摆、横向运动、侧偏和抓地状态 |
| `/camera/front/image`、`/camera/rear/image` | 图像、相机、帧号、仿真时间和相机配置 |
| `/ultrasonic/ranges` | 前后左右距离、有效性、设备状态和采样时间 |

默认前进限速 3m/s、倒车限速 1m/s；超限会明确提示。控制指令应持续更新，超过 0.5 秒未更新将减速停车。键盘驾驶需要额外建立网页按键到 Python 的通道，本版尚未提供现成 WASD 控制。

## 开发者：从源码运行

要求 Windows x64、Python 3.12 x64 和 Node.js 22。下面的开发准备步骤需要联网；生成学生包后，学生无需 Node.js。

```powershell
git clone https://github.com/python0208/carlab-smartcar-simulator.git
cd carlab-smartcar-simulator
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: -r requirements-lock.txt -d wheelhouse
cd frontend
npm ci
npm run build
cd ..
.\.venv\Scripts\python.exe launcher.py
```

`frontend/dist`、`wheelhouse`、虚拟环境和实验数据不提交 Git。启动器会检查构建网页和离线依赖是否齐全，因此源码运行需要完成上述准备步骤。

## 测试、模型与发布

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node scripts/test-render-motion.cjs
.\.venv\Scripts\python.exe scripts/package_release.py
.\.venv\Scripts\python.exe scripts/verify_release.py --keep-extracted
```

本机发行验收通过 65 项回归检查，并验证了全新中文及空格目录的离线安装、学生 Python 进程、保存恢复和浏览器真实相机图像。地图与算法检查记录位于 `docs/`；含本机用户名和安装路径的发行诊断记录不提交 Git。验收不是对所有学生硬件性能的保证。

Blender 5.3 源文件位于 `assets-source/`。在 Blender 可执行文件已加入 PATH 的环境中重建：

```powershell
blender --background --python scripts/build_assets.py
blender --background --python scripts/build_assets.py -- --only-track
blender --background --factory-startup --python-exit-code 1 --python assets-source/audit_geometry.py
```

道路、标线和后端评价共用 `backend/smartcar_sim/track.py`。修改地图应从共享几何开始，并重新导出和验收。

| 目录 | 用途 |
| --- | --- |
| `backend/` | 本地服务、Python SDK、动力学、感知和评价 |
| `frontend/` | Three.js 场景、编辑器与实时图像展示 |
| `examples/` | 摄像头、速度转角、超声波、车道保持和倒库例程 |
| `assets-source/` | 可编辑 Blender 模型与几何审计 |
| `scripts/` | 资产重建、打包与发行验收 |
| `tests/` | 模型、接口、传感器、感知与启动器回归 |

## 许可证

代码及项目原创程序化模型使用 [MIT License](LICENSE)。第三方依赖遵循各自许可证，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

这是轻量发布订阅教学接口，不等同于真实 ROS 2。程序在本机用户权限下执行学生代码；平台不上传课堂数据。
