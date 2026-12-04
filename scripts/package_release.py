"""Build separate student, Blender and developer editions from explicit inputs."""
from pathlib import Path
import argparse
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'release'
EXCLUDED_PARTS = {'__pycache__', '.git', '.venv', '.smartcar-data', 'node_modules', 'backups', '.pytest_cache', '.verification'}
EXCLUDED_SUFFIXES = {'.pyc', '.pyo', '.log', '.blend1', '.blend2', '.map'}
EXCLUDED_RELATIVE = {'docs/evidence/student-release-verification.json'}
STUDENT_INPUTS = [
    'launcher.py', 'runtime_probe.py', '启动实验室.bat', '关闭实验室.bat', '检查运行环境.bat',
    '学生部署说明.html', '学生快速开始.txt', 'requirements.txt', 'requirements-lock.txt',
    'LICENSE', 'THIRD_PARTY_NOTICES.md', 'backend', 'examples', 'frontend/dist', 'wheelhouse',
    'docs/使用指南.html', 'docs/控制与传感器实验.html', 'docs/视觉处理说明.md', 'docs/ADAS实验.md',
]
BLENDER_INPUTS = [
    'assets-source', 'backend/smartcar_sim/track.py', 'backend/smartcar_sim/scenario_data.py','backend/smartcar_sim/acc_track.py',
    'scripts/build_assets.py','scripts/build_adas_assets.py',
    'docs/ASSET_GUIDE.md', 'frontend/public/assets', 'LICENSE',
]
SOURCE_INPUTS = [
    'launcher.py', 'runtime_probe.py', '启动实验室.bat', '关闭实验室.bat', '检查运行环境.bat',
    '学生部署说明.html', '学生快速开始.txt', 'requirements.txt', 'requirements-dev.txt',
    'requirements-lock.txt', 'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md',
    'backend', 'examples', 'docs', 'tests', 'scripts', 'assets-source',
    'frontend/src', 'frontend/public', 'frontend/package.json', 'frontend/package-lock.json',
    'frontend/tsconfig.json', 'frontend/vite.config.ts', 'frontend/index.html',
]

def collect(inputs):
    result = {}
    for relative in inputs:
        base = ROOT / relative
        if not base.exists():
            raise RuntimeError(f'Missing release input: {base}')
        for file in sorted(base.rglob('*')) if base.is_dir() else [base]:
            if file.is_file() and file.relative_to(ROOT).as_posix() not in EXCLUDED_RELATIVE and not EXCLUDED_PARTS.intersection(file.relative_to(ROOT).parts) and file.suffix not in EXCLUDED_SUFFIXES:
                result[file.relative_to(ROOT).as_posix()] = file
    return result

def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def bundle(filename, inputs, student=False):
    entries = collect(inputs)
    destination = OUT / filename
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for relative, file in entries.items():
            archive.write(file, 'CARLAB/' + relative)
        if student:
            version = json.loads((ROOT / 'frontend/package.json').read_text(encoding='utf-8'))['version']
            track = json.loads((ROOT / 'frontend/dist/assets/asset-metadata.json').read_text(encoding='utf-8'))['track']
            adas = json.loads((ROOT / 'frontend/dist/assets/adas-metadata.json').read_text(encoding='utf-8'))
            manifest = {
                'version': version, 'edition': 'student', 'platform': 'Windows x64', 'python': '3.12',
                'offline_dependencies': True,
                'map': {key: track[key] for key in ('id', 'geometry_sha256')},
                'adas_maps': {key:adas[key]['geometry_sha256'] for key in ('riverside','braking_lab')},
                'files': {relative: {'size': file.stat().st_size, 'sha256': digest(file)} for relative, file in entries.items()},
            }
            archive.writestr('CARLAB/release-manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
    print(json.dumps({'file': str(destination), 'bytes': destination.stat().st_size, 'files': len(entries) + int(student)}, ensure_ascii=True))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bundle', choices=('all', 'student', 'blender', 'source'), default='all')
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.bundle in ('all', 'student'):
        bundle('CARLAB-学生部署包.zip', STUDENT_INPUTS, student=True)
    if args.bundle in ('all', 'blender'):
        bundle('CARLAB-Blender模型与宣传图.zip', BLENDER_INPUTS)
    if args.bundle in ('all', 'source'):
        bundle('CARLAB-完整开发源码.zip', SOURCE_INPUTS)
    sums = ''.join(f'{digest(p)}  {p.name}\n' for p in sorted(OUT.glob('*.zip')))
    (OUT / 'SHA256SUMS.txt').write_text(sums, encoding='utf-8')
    (OUT / '发给学生说明.txt').write_text(
        '发给学生的文件：CARLAB-学生部署包.zip\n\n'
        '不要直接分发当前开发目录；学生包已排除个人代码、历史成绩、虚拟环境和开发缓存。\n'
        '学生电脑要求：Windows 10/11 x64，先安装 Python 3.12 x64。Python 安装程序未包含在压缩包中。\n'
        '完整解压后先看“学生部署说明.html”，再双击“启动实验室.bat”。装好 Python 后，运行依赖由包内 wheelhouse 离线安装。\n'
        '网页地址：http://127.0.0.1:8765 。学生各自在自己的电脑上运行。\n'
        '原始 .blend 与开发工程保存在另外两个 ZIP，学生运行不需要它们。\n'
        'SHA256SUMS.txt 可用于检查分发文件是否完整。\n', encoding='utf-8-sig')

if __name__ == '__main__':
    main()
