"""Stage DOSBox-X fixtures and convert captured VGA frames to indexed PNG."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import time

from PIL import Image

from build_cappo_zh import NASM, ROOT
from unlzexe import SOURCE

STAGE = ROOT / "build/stage4_test"
DOSBOX = Path(os.environ.get("DOSBOX_X") or shutil.which("dosbox-x") or "dosbox-x")
ARTIFACTS = ROOT / "build/cappo_zh"
ASSETS = SOURCE
SETMODE = """bits 16
org 0x100
xor ax,ax
mov ds,ax
mov word [0x4f0],0
mov word [0x4f2],0x0302
mov byte [0x4f4],0x80
mov ax,0x0013
int 0x10
ret
"""
FRAMES = {
    "HOLAMAP": "holamap_mission",
    "HOLASYS": "holamap_system",
    "HOLACRED": "holamap_credits",
    "PAUSE": "pause",
    "PAUSESND": "pause_sound",
    "SAVE": "save",
    "LOAD": "load",
    "OVERWRIT": "overwrite",
    "LOADOK": "load_confirm",
    "LOADED": "loaded",
    "FORMAT": "format",
    "FORMATOK": "format_confirm",
    "FORMATNO": "format_status",
}


def prepare(stage):
    shutil.copytree(ASSETS, stage, dirs_exist_ok=True)
    for name in ("CAPPO.EXE", "ZHRES.DAT"):
        shutil.copy2(ARTIFACTS / name, stage)
    mode = stage / "setmode.asm"
    mode.write_text(SETMODE, encoding="ascii")
    for source, target in ((mode, "SETMODE.COM"), (ROOT / "src/stage4_vga_probe.asm", "PROBE.COM")):
        subprocess.run([str(NASM), "-f", "bin", "-o", str(stage / target), str(source)], check=True)
    subprocess.run([str(NASM), "-f", "bin", "-DLOAD_ONLY", "-o", str(stage / "LOADTEST.COM"),
                    str(ROOT / "src/stage4_vga_probe.asm")], check=True)
    config = f"""[sdl]
output=surface
autolock=false

[log]
logfile={stage.as_posix()}/dosbox.log
files=true
exec=true

[dosbox]
machine=svga_s3
memsize=16
working directory option=noprompt

[cpu]
core=normal
cycles=22000

[autoexec]
@echo off
mount c "{stage.as_posix()}"
c:
mem > MEM.TXT
setmode.com
"""
    for name, probe, ending in (("stage4.conf", "", ""),
                                ("probe.conf", "probe.com\n", "exit\n"),
                                ("load.conf", "loadtest.com\n", "exit\n")):
        content = config.replace("dosbox.log", f"{Path(name).stem}.log")
        (stage / name).write_text(content + probe + "cappo.exe\n" + ending, encoding="ascii")


def extract(stage, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for source, target in FRAMES.items():
        capture = stage / f"{source}.VGA"
        data = capture.read_bytes()
        if len(data) != 768 + 320 * 200 or max(data[:768]) > 63:
            raise ValueError(f"invalid VGA data in {capture}")
        frame = Image.frombytes("P", (320, 200), data[768:])
        frame.putpalette([(value << 2) | (value >> 4) for value in data[:768]])
        path = destination / f"stage4_{target}.png"
        frame.save(path)
        print(path)


def run(stage):
    for config, last_frame in (("probe.conf", "FORMATNO.VGA"), ("load.conf", "LOADED.VGA")):
        marker = stage / last_frame
        before = marker.stat().st_mtime_ns if marker.exists() else 0
        args = [str(DOSBOX), "-conf", str(stage / config), "-defaultdir", str(stage),
                "-nopromptfolder", "-nomenu", "-noconsole"]
        with subprocess.Popen(args, cwd=stage) as emulator:
            try:
                deadline = time.monotonic() + 75
                while time.monotonic() < deadline:
                    if marker.exists():
                        result = marker.stat()
                        if result.st_mtime_ns > before and result.st_size == 64768:
                            print(f"{config} captured {last_frame}", flush=True)
                            break
                    if emulator.poll() is not None:
                        raise RuntimeError(f"DOSBox-X exited before capturing {last_frame}")
                    time.sleep(0.25)
                else:
                    raise TimeoutError(f"DOSBox-X did not capture {last_frame}")
                try:
                    emulator.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            finally:
                if emulator.poll() is None:
                    emulator.terminate()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run", "extract"))
    parser.add_argument("--stage", type=Path, default=STAGE)
    parser.add_argument("--screenshots", type=Path, default=ROOT / "screenshots")
    args = parser.parse_args()
    stage = args.stage.resolve()
    if args.action == "prepare":
        prepare(stage)
    elif args.action == "run":
        run(stage)
    else:
        extract(stage, args.screenshots)


if __name__ == "__main__":
    main()
