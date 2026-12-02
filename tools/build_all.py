"""Rebuild the Chinese DOS release from the original Captive installation."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from stage5_pixels import MEDIA
from unlzexe import ROOT, SOURCE

STEPS = (
    "unlzexe.py",
    "validate_translation.py",
    "build_cappo_zh.py",
    "build_pl5_zh.py",
    "build_anm_zh.py",
    "build_intro_zh.py",
)

CONFIG = """[sdl]
output = surface
fullresolution = desktop
windowresolution = original
autolock = true
autolock_feedback = none
middle_unlock = both
mouse_emulation = locked
showmenu = true

[dosbox]
machine = svga_s3
memsize = 16
int33 = true
working directory option = config
dpi aware = auto

[render]
aspect = true
scaler = normal3x forced

[cpu]
core = normal
cycles = 13400

[sblaster]
sbtype = sbpro1
sbbase = 220
irq = 5
dma = 1
hdma = 5

[autoexec]
@echo off
mount C "CAPTIVE"
C:
CALL CAPTIVE.BAT
"""

LAUNCHER = r"""@echo off
setlocal
set "DOSBOX=%DOSBOX_X%"
if not defined DOSBOX if exist "%~dp0dosbox-x.exe" set "DOSBOX=%~dp0dosbox-x.exe"
if not defined DOSBOX if exist "%~dp0DOSBox-X\dosbox-x.exe" set "DOSBOX=%~dp0DOSBox-X\dosbox-x.exe"
if not defined DOSBOX if exist "%ProgramFiles%\DOSBox-X\dosbox-x.exe" set "DOSBOX=%ProgramFiles%\DOSBox-X\dosbox-x.exe"
if not defined DOSBOX if exist "%ProgramFiles(x86)%\DOSBox-X\dosbox-x.exe" set "DOSBOX=%ProgramFiles(x86)%\DOSBox-X\dosbox-x.exe"
if not defined DOSBOX if exist "C:\DOSBox-X\dosbox-x.exe" set "DOSBOX=C:\DOSBox-X\dosbox-x.exe"
if not defined DOSBOX for %%E in (dosbox-x.exe) do set "DOSBOX=%%~$PATH:E"
if not defined DOSBOX goto missing
pushd "%~dp0" || exit /b 1
"%DOSBOX%" -conf "%~dp0dosbox-x.conf"
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
:missing
echo DOSBox-X (dosbox-x.exe) was not found.
echo Install DOSBox-X (https://dosbox-x.com/), add it to PATH, or set DOSBOX_X.
pause
exit /b 1
"""

README = """《囚徒》（Captive DOS）简体中文版

双击「开始游戏.bat」启动。启动器会自动检测当前目录、常见安装目录或系统 PATH
中的 DOSBox-X（dosbox-x.exe），也可通过环境变量 DOSBOX_X 指定路径。
请将启动器、dosbox-x.conf 和 CAPTIVE 文件夹放在同一目录下。

首次进入设置时依次按 1 → 1 → 1，选择 VGA、Sound Blaster 音效和音乐。
片头结束后，在标题画面点击鼠标左键进入全息星图。

点击星图目标与右侧指令图标操作飞船。进入基地后，可用画面上的方向按钮
移动或转向，点击机兵面板查看状态。点击左侧红色按钮可打开暂停菜单。
点击软盘 SAVE 图标可进入存档菜单。

鼠标与窗口快捷键：
- 左键点击游戏窗口内即自动锁定鼠标并控制游戏内手形光标；
- 按「鼠标中键」或「Ctrl+F10」释放鼠标回到 Windows；
- 按「Alt+Enter」一键切换全屏 / 窗口，也可直接拖拽或最大化窗口等比放大。

密码和终端沿用原版的英文字母、数字与符号。输入前请切换到英文键盘，
关闭中文输入法。游戏画面文字已汉化，原版的英文密码仍照原样输入。

原作设计：安东尼·克劳瑟（Antony Crowther）｜发行：Mindscape
PC 移植与品控：TAG｜序幕美术：皮特·詹姆斯（Pete James）
简体中文翻译、程序适配与图像重绘：Captive DOS 中文汉化项目
中文字库：Fusion Pixel（缝合像素字体）
"""


def assemble(stage):
    game = stage / "CAPTIVE"
    shutil.copytree(SOURCE, game)
    for name in ("CAPPO.EXE", "ZHRES.DAT"):
        shutil.copyfile(ROOT / "build/cappo_zh" / name, game / name)
    shutil.copyfile(MEDIA / "INTRO.EXE", game / "INTRO.EXE")
    catalog = json.loads((ROOT / "translation/media_text_zh.json").read_text(encoding="utf-8"))
    for key, folder in (("pl5", "CAPICS"), ("anm", "ANIMS")):
        for record in catalog[key]:
            asset = Path(folder) / record["asset"]
            shutil.copyfile(MEDIA / asset, game / asset)
    (stage / "dosbox-x.conf").write_text(CONFIG, encoding="ascii", newline="\n")
    (stage / "开始游戏.bat").write_text(LAUNCHER, encoding="ascii", newline="\r\n")
    (stage / "README_中文.txt").write_text(README, encoding="utf-8-sig", newline="\r\n")


def publish(stage, destination):
    paths = {path.relative_to(stage) for path in stage.rglob("*")}
    extras = sorted(path.relative_to(destination) for path in destination.rglob("*")
                    if path.relative_to(destination) not in paths)
    if extras:
        raise ValueError("Unexpected files in dist; preserve or move them before rebuilding: "
                         + ", ".join(map(str, extras)))
    for path in sorted(paths):
        source = stage / path
        target = destination / path
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
    files = [destination / path for path in paths if (destination / path).is_file()]
    print(f"dist: {len(files)} files, {sum(path.stat().st_size for path in files):,} bytes")


def main():
    for step in STEPS:
        print(f"Building with {step}", flush=True)
        subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools" / step)],
                       cwd=ROOT, check=True)
    build = (ROOT / "build").resolve()
    stage = build / f"release-{uuid4().hex}"
    stage.mkdir()
    try:
        assemble(stage)
        publish(stage, ROOT / "dist")
    finally:
        if stage.resolve().parent == build:
            shutil.rmtree(stage)


if __name__ == "__main__":
    main()
