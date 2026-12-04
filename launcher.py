"""Windows student launcher: Python 3.12 x64 and bundled offline wheels."""
import argparse
import importlib
from importlib import metadata
import json
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED_FILES = (
    'runtime_probe.py', 'requirements-lock.txt', 'backend/app.py',
    'backend/smartcar_sim/__init__.py', 'backend/smartcar_sim/model.py',
    'backend/smartcar_sim/physics.py', 'backend/smartcar_sim/track.py',
    'backend/smartcar_sim/protocol.py', 'backend/smartcar_sim/scoring.py',
    'backend/smartcar_sim/vision.py', 'docs/使用指南.html',
    'docs/控制与传感器实验.html', 'examples/camera_intro.py',
    'examples/lane_reference.py', 'examples/parking_reference.py',
    'frontend/dist/index.html', 'frontend/dist/assets/car.glb',
    'frontend/dist/assets/track.glb', 'frontend/dist/assets/parking.glb',
)
IMPORTS = ('fastapi', 'uvicorn', 'cv2', 'numpy', 'websockets', 'psutil')


def runtime_issues():
    from runtime_probe import runtime_errors
    return runtime_errors()


class PageAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('src', '').startswith('/assets/'):
            self.paths.append(attrs['src'])
        if tag == 'link' and attrs.get('href', '').startswith('/assets/'):
            self.paths.append(attrs['href'])


def package_issues():
    missing = [path for path in REQUIRED_FILES if not (ROOT / path).is_file()]
    index = ROOT / 'frontend/dist/index.html'
    if index.is_file():
        page = PageAssets()
        page.feed(index.read_text(encoding='utf-8'))
        missing += ['frontend/dist' + path for path in page.paths
                    if not (ROOT / 'frontend/dist' / path.lstrip('/')).is_file()]
    if not list((ROOT / 'wheelhouse').glob('*.whl')):
        missing.append('wheelhouse/（完整离线依赖目录）')
    return missing


def assert_writable():
    try:
        with tempfile.TemporaryFile(prefix='carlab-write-check-', dir=ROOT):
            pass
    except OSError as exc:
        raise RuntimeError('项目目录不可写。请完整解压到自己的文档或其他可写目录；不要直接在压缩包内运行。') from exc


def dependency_issues():
    pins = re.findall(r'^([A-Za-z0-9_.-]+)==([^\s;]+)',
                      (ROOT / 'requirements-lock.txt').read_text(encoding='utf-8'), re.M)
    if not pins:
        return ['requirements-lock.txt 没有有效的锁定依赖']
    issues = []
    for package, expected in pins:
        try:
            actual = metadata.version(package)
            if actual != expected:
                issues.append(f'{package}: 已安装 {actual}，需要 {expected}')
        except metadata.PackageNotFoundError:
            issues.append(f'缺少 {package}=={expected}')
    if not issues:
        for name in IMPORTS:
            try:
                importlib.import_module(name)
            except (ImportError, OSError) as exc:
                issues.append(f'{name} 无法加载：{exc}')
    return issues


def open_local(request, timeout=1):
    # A machine-wide proxy must not intercept this loopback-only service.
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)


def running_health(url):
    try:
        with open_local(url + '/api/health') as response:
            result = json.load(response)
            return result if isinstance(result, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def stop_server(url):
    health = running_health(url)
    if health is None:
        print('CARLAB 未运行，或指定端口没有响应。')
        return 0
    if health.get('application') != 'carlab':
        print('该端口未识别为 CARLAB，没有发送关闭请求。')
        return 1
    request = urllib.request.Request(url + '/api/shutdown', data=b'', method='POST')
    with open_local(request, timeout=5):
        pass
    print('CARLAB 已请求正常关闭。')
    return 0


def port_number(value):
    value = int(value)
    if not 1 <= value <= 65535:
        raise argparse.ArgumentTypeError('端口必须为 1–65535')
    return value


def venv_is_usable(python):
    try:
        result = subprocess.run([str(python), str(ROOT / 'runtime_probe.py'), '--quiet'],
                                capture_output=True, timeout=15, check=False)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description='CARLAB 学生实验室（Windows / Python 3.12 x64）')
    parser.add_argument('--no-browser', action='store_true', help='不自动打开浏览器')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--stop', action='store_true', help='正常关闭指定端口的 CARLAB')
    modes.add_argument('--check', action='store_true', help='检查环境；不会安装依赖或启动服务')
    parser.add_argument('--port', type=port_number, default=8765)
    args = parser.parse_args(arguments)
    url = f'http://127.0.0.1:{args.port}'
    if args.stop:
        return stop_server(url)
    missing = package_issues()
    if missing:
        print('部署文件不完整，请重新完整解压学生包。缺少：\n  ' + '\n  '.join(missing))
        return 1
    issues = runtime_issues()
    if issues:
        print('\n'.join(issues))
        return 1
    assert_writable()
    if not args.check:
        health = running_health(url)
        if health and health.get('application') == 'carlab':
            print('CARLAB 已在运行：' + url + '\n请使用已有实验窗口；更新项目后请先关闭旧服务。')
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', args.port))
            except OSError:
                print(f'端口 {args.port} 被其他程序占用。可使用“启动实验室.bat --port 8766”更换端口。')
                return 1
    folder = ROOT / '.venv'
    python = folder / 'Scripts/python.exe'
    if not folder.exists():
        if args.check:
            print(f'Python：{sys.version.split()[0]} / Windows x64\n解释器：{sys.executable}')
            print('[待初始化] 部署文件完整；尚无项目环境。双击“启动实验室.bat”自动创建环境并从 wheelhouse 离线安装依赖。')
            return 2
        print('正在创建项目独立 Python 环境…', flush=True)
        subprocess.check_call([sys.executable, '-m', 'venv', str(folder)])
    if not python.is_file() or not venv_is_usable(python):
        print('项目 .venv 环境不完整、已失效或版本不符。请关闭服务，将项目中的 .venv 文件夹重命名后重新启动。\n学生代码在 .smartcar-data 中，请保留该目录。')
        return 1
    if Path(sys.executable).resolve() != python.resolve():
        return subprocess.call([str(python), str(ROOT / 'launcher.py'), *arguments], cwd=ROOT)
    issues = dependency_issues()
    if args.check:
        print(f'Python：{sys.version.split()[0]} / Windows x64\n项目解释器：{sys.executable}\n部署文件：完整')
        if issues:
            print('[待初始化] 实验依赖尚未就绪：\n  ' + '\n  '.join(issues))
            print('双击“启动实验室.bat”将从随包 wheelhouse 安装锁定依赖。')
            return 2
        print('[通过] 本机环境和实验依赖已就绪。双击“启动实验室.bat”开始实验。')
        return 0
    if issues:
        print('正在从随包 wheelhouse 离线安装锁定依赖，首次启动需要几分钟…', flush=True)
        command = [sys.executable, '-m', 'pip', '--disable-pip-version-check', 'install',
                   '--no-index', '--find-links', str(ROOT / 'wheelhouse'),
                   '-r', str(ROOT / 'requirements-lock.txt')]
        subprocess.check_call(command, cwd=ROOT)
        issues = dependency_issues()
        if issues:
            print('依赖安装后仍无法加载，请保留以下信息联系老师：\n  ' + '\n  '.join(issues))
            return 1
    if not args.no_browser:
        def open_page():
            for _ in range(60):
                health = running_health(url)
                if health and health.get('application') == 'carlab':
                    webbrowser.open(url)
                    return
                time.sleep(.25)
        threading.Thread(target=open_page, daemon=True).start()
    sys.path.insert(0, str(ROOT / 'backend'))
    import uvicorn
    from app import app
    print(f'CARLAB 智能车实验室：{url}\n请保持本窗口打开。关闭实验时可双击“关闭实验室.bat”。', flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=args.port,
                                         log_level='warning', ws_max_size=8*1024*1024,
                                         timeout_graceful_shutdown=5))
    app.state.request_shutdown = lambda: setattr(server, 'should_exit', True)
    server.run()
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as exc:
        print('启动失败：' + str(exc) + '\n请确认已完整解压，或运行“检查运行环境.bat”并将提示发给老师。')
        sys.exit(1)
