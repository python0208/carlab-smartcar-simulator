"""Student-installation boundary checks; network and installers are isolated."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('student_launcher', ROOT / 'launcher.py')
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
probe_spec = importlib.util.spec_from_file_location('student_runtime_probe', ROOT / 'runtime_probe.py')
probe = importlib.util.module_from_spec(probe_spec)
probe_spec.loader.exec_module(probe)


@pytest.fixture
def package(tmp_path, monkeypatch):
    for relative in launcher.REQUIRED_FILES:
        file = tmp_path / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text('', encoding='utf-8')
    (tmp_path / 'requirements-lock.txt').write_text('fastapi==0.165.0\n', encoding='utf-8')
    (tmp_path / 'wheelhouse').mkdir()
    (tmp_path / 'wheelhouse/placeholder.whl').touch()
    monkeypatch.setattr(launcher, 'ROOT', tmp_path)
    monkeypatch.setattr(launcher, 'runtime_issues', lambda: [])
    return tmp_path


def test_first_environment_check_is_pending_without_creating_environment(package, capsys):
    assert launcher.main(['--check']) == 2
    assert not (package / '.venv').exists()
    assert '待初始化' in capsys.readouterr().out


def test_missing_compiled_script_is_reported_before_initialization(package, capsys):
    (package / 'frontend/dist/index.html').write_text(
        '<script type="module" src="/assets/missing-compiled.js"></script>', encoding='utf-8')
    assert launcher.main(['--check']) == 1
    assert 'missing-compiled.js' in capsys.readouterr().out
    assert not (package / '.venv').exists()


def test_broken_environment_reports_recovery_without_overwriting_it(package, monkeypatch, capsys):
    folder = package / '.venv'
    folder.mkdir()
    marker = folder / 'student-marker'
    marker.write_text('preserve', encoding='utf-8')
    monkeypatch.setattr(launcher.subprocess, 'call', lambda *a, **k: pytest.fail('must not run a corrupt environment'))
    assert launcher.main(['--check']) == 1
    assert marker.read_text(encoding='utf-8') == 'preserve'
    assert '.smartcar-data' in capsys.readouterr().out


def test_virtual_environment_reentry_preserves_mode_and_custom_port(package, monkeypatch):
    python = package / '.venv/Scripts/python.exe'
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(launcher, 'venv_is_usable', lambda path: True)
    calls = []
    monkeypatch.setattr(launcher.subprocess, 'call', lambda command, **kwargs: calls.append((command, kwargs)) or 7)
    args = ['--check', '--port', '8899', '--no-browser']
    assert launcher.main(args) == 7
    assert calls == [([str(python), str(package / 'launcher.py'), *args], {'cwd': package})]


def test_installer_uses_only_local_locked_wheels_and_reports_remaining_failure(package, monkeypatch, capsys):
    python = package / '.venv/Scripts/python.exe'
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(launcher.sys, 'executable', str(python))
    monkeypatch.setattr(launcher, 'venv_is_usable', lambda path: True)
    monkeypatch.setattr(launcher, 'running_health', lambda url: None)
    monkeypatch.setattr(launcher, 'dependency_issues', lambda: ['missing dependency'])
    class Socket:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def bind(self, address): pass
    monkeypatch.setattr(launcher.socket, 'socket', Socket)
    calls = []
    monkeypatch.setattr(launcher.subprocess, 'check_call', lambda command, **kwargs: calls.append(command) or 0)
    assert launcher.main(['--no-browser', '--port', '8898']) == 1
    assert len(calls) == 1
    command = calls[0]
    assert '--no-index' in command and '--disable-pip-version-check' in command
    assert command[command.index('--find-links') + 1] == str(package / 'wheelhouse')
    assert command[command.index('-r') + 1] == str(package / 'requirements-lock.txt')
    assert '仍无法加载' in capsys.readouterr().out


def test_shutdown_does_not_post_to_an_unrelated_local_service(monkeypatch):
    monkeypatch.setattr(launcher, 'running_health', lambda url: {'application': 'other-service'})
    monkeypatch.setattr(launcher, 'open_local', lambda *a, **k: pytest.fail('must not shut down another application'))
    assert launcher.main(['--stop', '--port', '8897']) == 1


@pytest.mark.parametrize('port', ['0', '65536'])
def test_invalid_ports_are_rejected_before_startup(port):
    with pytest.raises(SystemExit) as exc:
        launcher.main(['--port', port])
    assert exc.value.code == 2


def test_non_x64_python_is_rejected_even_when_64_bit_pointer_matches(monkeypatch):
    monkeypatch.setattr(probe.platform, 'system', lambda: 'Windows')
    monkeypatch.setattr(probe.struct, 'calcsize', lambda format: 8)
    monkeypatch.setattr(probe.sysconfig, 'get_platform', lambda: 'win-arm64')
    assert any('x64' in issue for issue in probe.runtime_errors())
