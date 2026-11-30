"""Audit regressions: command provenance and sensor measurement freshness."""
import queue
import runpy
import asyncio
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import smartcar_sim
from smartcar_sim import CameraFrame, DriveCommand, Node
from smartcar_sim.protocol import pack


def test_image_provenance_is_scoped_to_image_callback_not_later_pose_timer():
    """A rear-view debug callback must not claim to drive a pose-only parking timer."""
    node = object.__new__(Node)
    node.name = 'audit'
    node._closed = False
    node.time = .1
    node._events = queue.Queue()
    node._ws = SimpleNamespace(close=lambda: None)
    captured = []
    node._send = captured.append
    drive = node.create_publisher('/vehicle/drive')

    def on_image(frame):
        drive.publish(DriveCommand(.1, .01))

    def pose_control():
        drive.publish(DriveCommand(-.1, -.02))
        node._closed = True

    node._callbacks = {'/camera/rear/image': on_image}
    node._timers = [[.05, pose_control, 0.]]
    frame = CameraFrame(np.zeros((2, 2, 3), np.uint8), 17, .08, 'rear')
    node._events.put(('/camera/rear/image', frame))
    node.spin()

    assert captured[0]['source_frame_id'] == 17
    assert captured[1]['source_frame_id'] is None


def test_ultrasonic_example_uses_measurement_timestamp_not_callback_arrival(monkeypatch):
    """Queued range data can be stale even though the callback runs just now."""
    sent = []

    class FakeNode:
        time = 10.

        def __init__(self, *args): pass
        def create_publisher(self, *args):
            return SimpleNamespace(publish=lambda command: sent.append(command))
        def create_subscription(self, *args): pass
        def create_timer(self, *args): pass
        def ultrasonic(self, *args): return self
        def camera(self, *args): return self
        def open(self): pass
        def log(self, *args): pass
        def spin(self): pass

    monkeypatch.setattr(smartcar_sim, 'Node', FakeNode)
    example = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'examples' / 'ultrasonic_stop.py'))
    example['on_ranges']([{'sensor': 'rear', 'time': 9., 'valid': True, 'distance_m': 1.}])
    example['control']()
    assert sent[-1].speed_mps == 0., 'A one-second-old measurement must not command reverse motion'


@pytest.mark.parametrize('case', ['expired_frame', 'wrong_camera', 'camera_closed'])
def test_pipeline_requires_live_corresponding_camera_frame(monkeypatch, case):
    """A gallery must not claim same-source diagnostics when the source cannot be matched."""
    import app

    class Recorder:
        def __init__(self): self.packets = []
        async def send_bytes(self, value): self.packets.append(value)
        async def send_json(self, value): pass

    header = {'kind': 'pipeline', 'camera': 'front', 'frame_id': 17,
              'stages': [{'name': 'binary', 'length': 1}], 'metrics': {}}
    if case == 'wrong_camera': header['camera'] = 'rear'
    payloads = [
        {'type': 'websocket.receive', 'bytes': pack(header, b'x')},
        {'type': 'websocket.disconnect'},
    ]

    class FakeWorker:
        query_params = {'token': 'audit-token'}
        async def accept(self): pass
        async def receive(self): return payloads.pop(0)

    source_header = {'camera': 'front'}
    source = (source_header, np.zeros((2, 2, 3), np.uint8), time.monotonic())
    recorder = Recorder()
    monkeypatch.setattr(app, 'run_token', 'audit-token')
    monkeypatch.setattr(app, 'worker', None)
    monkeypatch.setattr(app, 'ui', recorder)
    monkeypatch.setattr(app, 'latest_pipeline', None)
    monkeypatch.setattr(app, 'frames', {} if case == 'expired_frame' else {17: source})
    monkeypatch.setattr(app, 'devices', {'front': {'enabled': case != 'camera_closed'}, 'rear': {'enabled': True}})

    asyncio.run(app.worker_socket(FakeWorker()))
    assert recorder.packets == []
    assert app.latest_pipeline is None
