"""Stdlib-only interpreter check used before selecting a Windows Python."""
import platform
import struct
import sys
import sysconfig


def runtime_errors():
    errors = []
    if platform.system() != 'Windows':
        errors.append('本部署包用于 Windows 64 位电脑。')
    if sys.version_info[:2] != (3, 12):
        errors.append('需要 Python 3.12；当前为 ' + sys.version.split()[0] + '。')
    if struct.calcsize('P') != 8 or sysconfig.get_platform().lower() != 'win-amd64':
        errors.append('需要 x64（AMD64）的 Python 3.12，32 位和 ARM64 原生解释器不适用此依赖包。')
    return errors


if __name__ == '__main__':
    issues = runtime_errors()
    if '--quiet' not in sys.argv:
        print('\n'.join(issues) if issues else f'Python {sys.version.split()[0]} / Windows x64：通过')
    sys.exit(1 if issues else 0)
