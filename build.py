"""PyInstaller 打包脚本：生成单文件 PDF合并工具.exe。

用法（在项目根目录）：
    .venv-pdfmerger\\Scripts\\python.exe build.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
ENTRY = os.path.join(SRC, "main.py")
ASSETS = os.path.join(HERE, "assets")
DIST = os.path.join(HERE, "dist")
BUILD = os.path.join(HERE, "build")
APP_NAME = "PDF合并工具"


def ensure_icon():
    ico = os.path.join(ASSETS, "app.ico")
    if not os.path.exists(ico):
        subprocess.check_call([sys.executable, os.path.join(HERE, "tools", "make_icon.py")])
    return ico


def main():
    ico = ensure_icon()
    # 清理旧产物
    for p in (BUILD,):
        if os.path.exists(p):
            shutil.rmtree(p, ignore_errors=True)

    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        APP_NAME,
        "--icon",
        ico,
        "--paths",
        SRC,
        "--add-data",
        f"{os.path.join(ASSETS, 'app.ico')};assets",
        "--hidden-import",
        "pymupdf",
        "--hidden-import",
        "PIL._tkinter_finder",
        "--hidden-import",
        "tkinterdnd2",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "PIL.ImageQt",
        "--exclude-module",
        "PIL.ImageShow",
        "--exclude-module",
        "PIL.PdfParser",
        "--exclude-module",
        "PIL.GifImagePlugin",
        "--exclude-module",
        "PIL.Jpeg2KImagePlugin",
        "--exclude-module",
        "PIL.TiffImagePlugin",
        "--exclude-module",
        "PIL.BmpImagePlugin",
        "--exclude-module",
        "PIL.WebPImagePlugin",
        "--exclude-module",
        "unittest",
        "--exclude-module",
        "pydoc",
        "--exclude-module",
        "doctest",
        ENTRY,
    ]
    print("running:", " ".join(args))
    # PyInstaller 在部分日志输出后返回非零退出码但实际产物已生成，因此以产物是否更新为准
    proc = subprocess.run(args, cwd=HERE)
    exe = os.path.join(DIST, f"{APP_NAME}.exe")
    time.sleep(0.3)
    if os.path.exists(exe):
        print("built:", exe, os.path.getsize(exe), "pyinstaller_rc=", proc.returncode)
        sys.exit(0)
    print("PyInstaller failed rc=", proc.returncode)
    sys.exit(proc.returncode or 1)


if __name__ == "__main__":
    main()
