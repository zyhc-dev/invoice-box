"""一键生成软件图标、PyInstaller 打包 Windows 单文件 .exe、组装面包多发货压缩包。"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.sample_generator import generate_demo_dataset


def generate_app_icon(ico_path: Path) -> Path:
    """绘制现代简约科技蓝票据风格应用图标 (.ico)。"""
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 科技蓝圆角背景
    draw.rounded_rectangle((12, 12, 244, 244), radius=52, fill=(37, 99, 235, 255))
    # 白色票据卡片
    draw.rounded_rectangle((54, 42, 202, 214), radius=18, fill=(255, 255, 255, 255))
    # 顶部红棕发票横条
    draw.rounded_rectangle((74, 62, 182, 78), radius=6, fill=(220, 38, 38, 220))
    # 票面线条
    for y in (100, 124, 148):
        draw.rounded_rectangle((74, y, 168, y + 10), radius=4, fill=(148, 163, 184, 210))
    # 右下角翠绿对勾徽章（代表智能查重通过）
    draw.ellipse((146, 146, 224, 224), fill=(16, 185, 129, 255), outline=(255, 255, 255, 255), width=8)
    draw.line([(168, 185), (182, 199), (204, 170)], fill=(255, 255, 255, 255), width=10, joint="curve")

    img.save(str(ico_path), format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    return ico_path


def main() -> int:
    icon_path = generate_app_icon(ROOT / "docs" / "assets" / "app_icon.ico")
    print(f"[OK] 图标已生成: {icon_path}")

    pyinstaller_exe = ROOT / ".venv" / "Scripts" / "pyinstaller.exe"
    if not pyinstaller_exe.exists():
        print("[ERR] 未找到 pyinstaller.exe")
        return 1

    excludes = [
        "tkinter",
        "unittest",
        "pytest",
        "matplotlib",
        "scipy",
        "numpy",
        "pandas",
        "onnxruntime",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.QtNetwork",
        "PySide6.QtSql",
        "PySide6.QtMultimedia",
        "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets",
        "PySide6.QtPositioning",
        "PySide6.QtSensors",
        "PySide6.QtBluetooth",
        "PySide6.QtWebSockets",
        "PySide6.QtSvg",
        "PySide6.QtTest",
        "PySide6.QtDBus",
    ]

    cmd = [
        str(pyinstaller_exe),
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "票小助_InvoiceBox",
        "--icon",
        str(icon_path),
        "--paths",
        str(ROOT),
    ]
    for mod in excludes:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "main_gui.py"))

    print("[RUN] 开始 PyInstaller 单文件打包...")
    proc = subprocess.run(cmd, cwd=str(ROOT), check=False)
    if proc.returncode != 0:
        print(f"[ERR] PyInstaller 打包失败，返回码 {proc.returncode}")
        return proc.returncode

    exe_path = ROOT / "dist" / "票小助_InvoiceBox.exe"
    if not exe_path.exists():
        print("[ERR] 未找到打包产物 .exe")
        return 1

    size_mb = exe_path.stat().st_size / (1024 * 1024)
    print(f"[OK] 单文件打包完成: {exe_path} ({size_mb:.1f} MB)")

    # 组装面包多发货 ZIP 压缩包
    release_dir = ROOT / "release_output"
    staging_dir = release_dir / "票小助_InvoiceBox_v1.0_Win64"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(exe_path, staging_dir / "票小助_InvoiceBox.exe")
    shutil.copy2(ROOT / "docs" / "30秒上手说明书.md", staging_dir / "30秒上手说明书.md")
    shutil.copy2(ROOT / "LICENSE", staging_dir / "LICENSE.txt")
    generate_demo_dataset(staging_dir / "演示测试发票(可直接拖入体验)")

    zip_path = release_dir / "票小助_InvoiceBox_v1.0_Win64.zip"
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file in sorted(staging_dir.rglob("*")):
            if file.is_file():
                rel = file.relative_to(release_dir)
                zf.write(file, arcname=str(rel))

    zip_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"[OK] 发货压缩包已生成: {zip_path} ({zip_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
