"""Verify a fresh student ZIP through its Windows BAT entry points.

--keep-extracted preserves the stopped installation for real-browser camera QA.
This script never manufactures camera pixels or touches the user's port 8765.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.5.0'
EXAMPLES = ('camera_intro', 'lane_template', 'lane_reference', 'parking_template',
            'parking_reference', 'ultrasonic_intro', 'drive_basics', 'ultrasonic_stop',
            'acc_follow_template','aeb_template','lane_avoid_template',
            'acc_follow_reference','aeb_reference','lane_avoid_reference')
SAVED_CODE = '# CARLAB release persistence verification\nprint("Saved after a clean deployment")\n'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
HIDDEN = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def clean_environment():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('PYTHON', 'PIP'))
           and k.upper() not in ('SMARTCAR_URL', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'CONDA_DEFAULT_ENV')}
    env.update(PYTHONUTF8='1', PYTHONUNBUFFERED='1', PIP_NO_INDEX='1', PIP_NO_CACHE_DIR='1',
               PIP_DISABLE_PIP_VERSION_CHECK='1', PIP_CONFIG_FILE=os.devnull,
               CARLAB_NO_PAUSE='1', NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
    return env


def base_python(env):
    candidates = [getattr(sys, '_base_executable', ''), str(Path(sys.base_prefix) / 'python.exe'),
                  str(Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/Python/Python312/python.exe')]
    code = ('import json,sys,struct,sysconfig;print(json.dumps({"version":list(sys.version_info[:3]),'
            '"bits":struct.calcsize("P")*8,"platform":sysconfig.get_platform()}))')
    for name in dict.fromkeys(candidates):
        if not name or not Path(name).is_file():
            continue
        p = subprocess.run([name, '-I', '-c', code], env=env, capture_output=True,
                           text=True, encoding='utf-8', timeout=15, **HIDDEN)
        if p.returncode:
            continue
        info = json.loads(p.stdout)
        if info['version'][:2] == [3, 12] and info['bits'] == 64 and info['platform'] == 'win-amd64':
            return Path(name).resolve(), info
    raise RuntimeError('需要安装原生 Windows x64 Python 3.12 才能执行发行验收')


def safe_extract(package, target):
    with zipfile.ZipFile(package) as z:
        require(z.testzip() is None, 'ZIP CRC 检查失败')
        for member in z.infolist():
            path = Path(member.filename)
            require(not path.is_absolute() and '..' not in path.parts and
                    (target / path).resolve().is_relative_to(target), 'ZIP 包含越界路径：' + member.filename)
            require(not stat.S_ISLNK(member.external_attr >> 16), 'ZIP 不应包含符号链接')
        z.extractall(target)


def verify_manifest(app):
    p = app / 'release-manifest.json'
    m = json.loads(p.read_text(encoding='utf-8'))
    require(m.get('version') == VERSION and m.get('platform') == 'Windows x64', '发行清单版本/平台不符')
    py = m.get('python', m.get('python_version'))
    require(str(py) == '3.12', '发行清单 Python 版本不符')
    entries = m.get('files')
    require(isinstance(entries, dict) and entries, '发行清单缺少文件哈希')
    actual = {f.relative_to(app).as_posix() for f in app.rglob('*') if f.is_file() and f != p}
    require(actual == set(entries), '清单与包内实际文件列表不一致')
    for name, item in entries.items():
        f = (app / name).resolve()
        require(f.is_relative_to(app.resolve()), '非法清单路径：' + name)
        data = f.read_bytes()
        require(len(data) == item['size'] and hashlib.sha256(data).hexdigest() == item['sha256'],
                '文件校验失败：' + name)
    return {'result': 'passed', 'files': len(entries), 'version': VERSION,
            'platform': m['platform'], 'python': str(py)}


def get(base, path):
    with OPENER.open(base + path, timeout=3) as r:
        return json.load(r)


def post(base, payload):
    req = urllib.request.Request(base + '/api/action', data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    with OPENER.open(req, timeout=10) as r:
        return json.load(r)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    require(port != 8765, '验收不得占用用户的 8765 端口')
    return port


def listening(port):
    with socket.socket() as s:
        s.settimeout(.3)
        return s.connect_ex(('127.0.0.1', port)) == 0


def bat(name, *args):
    return [os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/c', 'call', name, *map(str, args)]


def kill_owned_tree(p):
    if p is None or p.poll() is not None:
        return
    # Only a PID from this script's own Popen; never select a process by name.
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(p.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **HIDDEN)
    else:
        p.kill()
    try:
        p.wait(timeout=8)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(timeout=5)


def start(app, port, env, log, timeout=120):
    with log.open('ab', buffering=0) as output:
        p = subprocess.Popen(bat('启动实验室.bat', '--no-browser', '--port', port), cwd=app,
                             env=env, stdin=subprocess.DEVNULL, stdout=output,
                             stderr=subprocess.STDOUT, **HIDDEN)
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            require(p.poll() is None, f'启动 BAT 提前退出：{p.returncode}')
            try:
                h = get(f'http://127.0.0.1:{port}', '/api/health')
                if h.get('application') == 'carlab':
                    require(h.get('version') == VERSION, '服务版本不是本次发行版本')
                    return p
            except (OSError, ValueError):
                pass
            time.sleep(.25)
        raise TimeoutError(f'离线启动超过 {timeout} 秒')
    except BaseException:
        kill_owned_tree(p)
        raise


def stop(app, port, env, p, log):
    with log.open('ab') as output:
        r = subprocess.run(bat('关闭实验室.bat', '--port', port), cwd=app, env=env,
                           stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                           timeout=20, **HIDDEN)
    require(r.returncode == 0, f'关闭 BAT 失败：{r.returncode}')
    require(p.wait(timeout=20) == 0, '启动 BAT 未正常退出')
    deadline = time.monotonic() + 5
    while listening(port) and time.monotonic() < deadline:
        time.sleep(.1)
    require(not listening(port), f'关闭 BAT 后端口 {port} 仍在监听')


def runtime_probe(base, app):
    """Executed by the fresh venv so the verifier itself needs no dev packages."""
    from websockets.sync.client import connect
    expected = str((app / '.venv').resolve())
    code = f'''import sys
from pathlib import Path
from smartcar_sim import Node, DriveCommand
if Path(sys.prefix).resolve() != Path({expected!r}):
    raise RuntimeError("Worker is not using the fresh virtual environment")
node = Node("student_release_probe")
drive = node.create_publisher("/vehicle/drive")
seen_state = False
seen_sonar = False
def on_state(message):
    global seen_state
    if not seen_state:
        node.log("RELEASE_STATE_CALLBACK")
        seen_state = True
def on_sonar(message):
    global seen_sonar
    if not seen_sonar and len(message) == 4:
        node.log("RELEASE_SONAR_CALLBACK")
        seen_sonar = True
def control():
    drive.publish(DriveCommand(0.2, 0.0))
node.create_subscription("/vehicle/state", on_state)
node.create_subscription("/ultrasonic/ranges", on_sonar)
node.create_timer(0.05, control)
node.camera("front").open()
node.log("RELEASE_FRESH_VENV_CONFIRMED")
node.spin()
'''
    with connect(base.replace('http://', 'ws://') + '/ws/ui', origin=base,
                 open_timeout=5, max_size=8*1024*1024) as ui:
        require(json.loads(ui.recv(timeout=5)).get('type') == 'state', 'UI WebSocket 未收到状态')
        post(base, {'type': 'run', 'code': code})
        deadline, ping_at, observed = time.monotonic() + 18, 0., None
        while time.monotonic() < deadline:
            if time.monotonic() >= ping_at:
                ui.send(json.dumps({'type': 'ping'}))
                ping_at = time.monotonic() + .5
            try:
                ui.recv(timeout=.1)  # Drain snapshots, avoiding UI backpressure.
            except TimeoutError:
                pass
            payload = get(base, '/api/bootstrap')
            state = payload['state']
            messages = '\n'.join(str(v.get('message', '')) for v in payload['logs'])
            callbacks = all(v in messages for v in ('RELEASE_FRESH_VENV_CONFIRMED',
                            'RELEASE_STATE_CALLBACK', 'RELEASE_SONAR_CALLBACK'))
            if (state['program_running'] and callbacks and state['devices']['front']['enabled']
                    and state['control']['last_source'] == 'python:student_release_probe'
                    and state['car']['speed_mps'] > .05 and state['car']['x'] > .05):
                observed = state
                break
        require(observed is not None, '学生子进程、定时控制、状态或超声波回调未通过')
        require(observed['devices']['front']['frames'] == 0, '本验收不应生成/伪装摄像头帧')
        result = {'ui_websocket': 'passed', 'student_worker': 'passed', 'state_callback': 'passed',
                  'ultrasonic_callback': 'passed', 'timer_drive': 'passed', 'camera_open': 'passed',
                  'camera_pixels_verified': False, 'source': observed['control']['last_source'],
                  'actual_speed_mps': observed['car']['speed_mps'],
                  'forward_displacement_m': observed['car']['x']}
        post(base, {'type': 'stop'})
        stopped = get(base, '/api/bootstrap')['state']
        require(not stopped['program_running'] and not stopped['running'], '停止后学生进程仍运行')
        require(not any(v['enabled'] for v in stopped['devices'].values()), '停止后摄像头未关闭')
        require(stopped['car']['speed_mps'] == 0, '停止后车辆未停车')
        result['stop_program_and_devices'] = 'passed'
        post(base, {'type': 'save', 'code': SAVED_CODE})
        require(get(base, '/api/bootstrap')['code'] == SAVED_CODE, '保存后代码读取不一致')
        result['code_saved'] = 'passed'
    return result


def tail(p):
    return '\n'.join(p.read_text(encoding='utf-8', errors='replace').splitlines()[-35:]) if p.exists() else ''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--keep-extracted', action='store_true')
    parser.add_argument('--runtime-probe', help=argparse.SUPPRESS)
    parser.add_argument('--app', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.runtime_probe:
        require(args.app is not None, 'Runtime probe needs --app')
        print(json.dumps(runtime_probe(args.runtime_probe, args.app.resolve()), ensure_ascii=False))
        return 0
    require(os.name == 'nt', '此验收针对 Windows 学生发行包')
    package = ROOT / 'release' / 'CARLAB-学生部署包.zip'
    require(package.is_file(), f'请先生成学生 ZIP：{package}')
    parent = (ROOT / '.verification').resolve()
    require(parent.is_relative_to(ROOT.resolve()), '验收父目录必须位于当前工程')
    parent.mkdir(exist_ok=True)
    temporary = None
    if args.keep_extracted:
        target = Path(tempfile.mkdtemp(prefix='学生部署 中文 空格-', dir=parent)).resolve()
    else:
        temporary = tempfile.TemporaryDirectory(prefix='学生部署 中文 空格-', dir=parent)
        target = Path(temporary.name).resolve()
    require(target.is_relative_to(parent) and target != parent, '拒绝使用 .verification 外的目标')
    app, log, shutdown_log = target / 'CARLAB', target / 'startup-and-checks.log', target / 'shutdown.log'
    evidence_path = ROOT / 'docs/evidence/student-release-verification.json'
    evidence = {'success': False, 'version': VERSION,
                'package_sha256': hashlib.sha256(package.read_bytes()).hexdigest(),
                'chinese_and_space_path': True, 'extracted_path': str(app), 'keep_extracted': args.keep_extracted,
                'student_entry': '启动实验室.bat --no-browser --port <free-port>',
                'shutdown_entry': '关闭实验室.bat --port <same-port>', 'startup_log': str(log),
                'camera_pixels_verified': False}
    process, env, port = None, clean_environment(), free_port()
    evidence['port'] = port
    try:
        original, info = base_python(env)
        env['PATH'] = str(original.parent) + os.pathsep + env.get('PATH', '')
        evidence['base_python'] = {'executable': str(original), **info}
        safe_extract(package, target)
        evidence['manifest'] = verify_manifest(app)
        require(not (app / '.venv').exists(), '发行包不应携带开发机虚拟环境')
        require(not (app / '.smartcar-data').exists(), '发行包不应携带已有学生代码')
        evidence['fresh_virtualenv'] = True
        process = start(app, port, env, log)
        evidence['offline_install'] = {'result': 'passed', 'no_public_index': True,
                                       'pip_cache_disabled': True, 'existing_venv_used': False}
        python = app / '.venv/Scripts/python.exe'
        info_code = ('import json,sys,struct;print(json.dumps({"version":sys.version,"prefix":sys.prefix,'
                     '"base_prefix":sys.base_prefix,"bits":struct.calcsize("P")*8}))')
        info = json.loads(subprocess.check_output([str(python), '-I', '-c', info_code], cwd=app,
                         env=env, text=True, encoding='utf-8', **HIDDEN))
        require(Path(info['prefix']).resolve() == (app / '.venv').resolve(), '虚拟环境路径不正确')
        require(info['bits'] == 64 and info['version'].startswith('3.12.'), '虚拟环境版本不正确')
        config = (app / '.venv/pyvenv.cfg').read_text(encoding='utf-8').lower()
        require('include-system-site-packages = false' in config, '虚拟环境意外继承全局依赖')
        evidence['virtualenv'] = {**info, 'system_site_packages': False}
        with log.open('ab') as output:
            for command in ([str(python), '-m', 'pip', 'check'], [str(python), 'launcher.py', '--check']):
                subprocess.run(command, cwd=app, env=env, stdout=output, stderr=subprocess.STDOUT,
                               check=True, timeout=30, **HIDDEN)
        evidence.update(pip_check='passed', launcher_check='passed')
        base = f'http://127.0.0.1:{port}'
        routes = {}
        for path in ('/', '/learn', '/api/guide', '/assets/car.glb', '/assets/track.glb', '/assets/parking.glb',
                     '/assets/riverside.glb','/assets/braking_lab.glb','/assets/workzone_cone.glb','/assets/workzone_barrier.glb',
                     '/assets/workzone_zone_entry.glb','/assets/workzone_zone_exit.glb'):
            with OPENER.open(base + path, timeout=10) as response:
                data = response.read()
                require(response.status == 200 and data, '发行资源不可用：' + path)
            if path.endswith('.glb'):
                require(data[:4] == b'glTF', '模型不是有效 GLB：' + path)
                require(data == (app / 'frontend/dist' / path.lstrip('/')).read_bytes(),
                        'HTTP 模型与发行文件不一致：' + path)
            routes[path] = 'passed'
        for name in EXAMPLES:
            require(isinstance(get(base, '/api/examples/' + name).get('code'), str), '示例不可用：' + name)
            routes['/api/examples/' + name] = 'passed'
        evidence['http_assets_and_examples'] = routes
        runtime = subprocess.run([str(python), str(Path(__file__).resolve()), '--runtime-probe', base,
                                  '--app', str(app)], cwd=app, env=env, capture_output=True,
                                 text=True, encoding='utf-8', timeout=35, **HIDDEN)
        with log.open('a', encoding='utf-8') as output:
            output.write(runtime.stdout + runtime.stderr)
        require(runtime.returncode == 0, '真实学生 Python 进程闭环验收失败')
        evidence['runtime'] = json.loads(runtime.stdout.strip().splitlines()[-1])
        stop(app, port, env, process, shutdown_log)
        process = None
        evidence['custom_port_shutdown'] = 'passed'
        process = start(app, port, env, log, timeout=30)
        require(get(base, '/api/bootstrap')['code'] == SAVED_CODE, '重启后保存的代码丢失')
        evidence['saved_code_after_restart'] = 'passed'
        stop(app, port, env, process, shutdown_log)
        process = None
        evidence.update(restart_and_second_shutdown='passed', service_left_running=False, success=True)
    except BaseException as error:
        evidence.update(error=f'{type(error).__name__}: {error}', log_tail=tail(log), shutdown_log_tail=tail(shutdown_log))
        raise
    finally:
        if process is not None and process.poll() is None:
            try:
                stop(app, port, env, process, shutdown_log)
            except Exception:
                kill_owned_tree(process)
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
        if temporary is not None:
            require(Path(temporary.name).resolve() == target and target.is_relative_to(parent),
                    '拒绝清理未经验证的目录')
            temporary.cleanup()
    print(json.dumps({'success': True, 'evidence': str(evidence_path), 'app': str(app),
                      'port': port, 'kept': args.keep_extracted}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        print('发行验收失败：' + str(error), file=sys.stderr)
        report = ROOT / 'docs/evidence/student-release-verification.json'
        if report.exists():
            failed = json.loads(report.read_text(encoding='utf-8'))
            print(failed.get('log_tail', ''), file=sys.stderr)
            print(f'诊断记录：{report}', file=sys.stderr)
        raise SystemExit(1)
