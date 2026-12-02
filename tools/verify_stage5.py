"""Run Captive's unchanged DOS batch and compare both INTRO versions live."""

import argparse
import itertools
import shutil
import subprocess
import time

from PIL import Image

from anm_inspect import decode
from build_cappo_zh import NASM
from build_pl5_zh import rectangles
from capture_cappo_zh import DOSBOX
from pl5_codec import vga_palette
from stage5_pixels import MEDIA, ROOT
from unlzexe import SOURCE

STAGE = ROOT / "build/stage5_test"
SHOTS = ROOT / "screenshots"
FILMS = ((0, (0,)), (2, (3, 4)), (7, (0,)), (15, (0,)))
SCREENS = {
    "INTRO1": "intro_1", "INTROEND": "intro_done",
    **{f"ANM{number}": f"anm_test{number}" for number, _ in FILMS},
    "TITLE": "title", "HOLAMAP": "holamap_ui",
}


def selections():
    for video, effects, music in itertools.product(range(2), range(4), range(3)):
        preferences = range(3) if effects - 1 == music else (None,)
        for preference in preferences:
            choices = [video, effects, music]
            if preference is not None:
                choices.append(preference)
            keys = bytes(key for choice, upper in zip(choices, b"3544")
                         for key in (0, ord("0"), upper, ord("1") + choice))
            setting = 3 if preference is None else (1, 2, 128)[preference]
            yield keys, bytes((video, effects, music, 3, setting, 0, len(keys)))


def build_probe(directory, cases, matrix=False):
    lines = ["test_keys:"]
    for keys in cases:
        lines.append("    db " + ",".join(map(str, bytes((len(keys),)) + keys)))
    lines.append("test_keys_end:")
    if not matrix:
        def signature(label, indices, frame):
            if len(indices) < 12:
                raise ValueError(f"{label}: not enough signature pixels")
            lines.append(f"signature_{label}:")
            for point in indices[::len(indices) // 12][:12]:
                lines.extend((f"    dw {point}", f"    db {frame[point]}"))
            lines.append("    dw 0xffff")

        lines.append("films:")
        for number, _ in FILMS:
            lines.append(f"    dw signature_{number}, filename{number}")
        lines.append("    dw 0,0")
        for number, indices in FILMS:
            palette, frames, _ = decode((MEDIA / "ANIMS" / f"TEST{number}.ANM").read_bytes())
            if palette[254 * 3] != 63:
                raise ValueError("Unexpected VGA DAC fade check entry")
            frame = frames[indices[0]]
            floor = 145 * 320 if number == 2 else 0
            matches = [i for i, pixel in enumerate(frame)
                       if i >= floor and pixel == 224 and all(frames[j][i] == pixel for j in indices)]
            signature(number, matches, frame)
            lines.append(f"filename{number} db 'ANM{number}.VGA',0")
        frame = pl5_png("GAMESCRN", True).tobytes()
        matches = [i for i in range(103 * 320, 163 * 320)
                   if 33 <= i % 320 < 175 and frame[i] in (17, 25, 31, 11, 26)]
        signature("title", matches, frame)
    (directory / "stage5_probe.inc").write_text("\n".join(lines) + "\n", encoding="ascii")
    subprocess.run([str(NASM), "-f", "bin", *(["-DMATRIX"] if matrix else []),
                    "-I", str(directory) + "/", "-o", str(directory / "PROBE.COM"),
                    str(ROOT / "src/stage5_vga_probe.asm")], check=True)


def config(directory, commands):
    path = directory / "stage5.conf"
    path.write_text(f"""[sdl]
output=surface
autolock=false

[log]
logfile={directory.as_posix()}/dosbox.log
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
mount c "{directory.as_posix()}"
c:
probe.com
{commands}
exit
""", encoding="ascii")
    return path


def run(directory, commands, markers, timeout):
    settings = config(directory, commands)
    for marker in markers:
        marker.unlink(missing_ok=True)
    args = [str(DOSBOX), "-conf", str(settings), "-defaultdir", str(directory),
            "-nopromptfolder", "-nomenu", "-noconsole"]
    with subprocess.Popen(args, cwd=directory) as emulator:
        try:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if emulator.poll() is not None:
                    break
                time.sleep(0.2)
            missing = [marker.name for marker in markers if not marker.is_file()]
            if missing or emulator.poll() is None:
                raise RuntimeError(f"{directory.name}: DOSBox-X did not complete, missing {missing}")
        finally:
            if emulator.poll() is None:
                emulator.terminate()


def matrix():
    cases = list(selections())
    for label, executable in (("original", SOURCE / "INTRO.EXE"), ("localized", MEDIA / "INTRO.EXE")):
        directory = STAGE / f"bda_{label}"
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(executable, directory / "INTRO.EXE")
        (directory / "RESET.COM").write_bytes(bytes.fromhex("b8 03 00 cd 10 c3"))
        build_probe(directory, (keys for keys, _ in cases), matrix=True)
        markers = [directory / f"BDA{i:02}.BIN" for i in range(len(cases))]
        run(directory, "reset.com\nintro.exe\n" * len(cases), markers, 25)
        for marker, (keys, expected) in zip(markers, cases):
            if marker.read_bytes() != expected:
                raise ValueError(f"{label}/{marker.name}: keys={keys.hex()} "
                                 f"expected={expected.hex()} found={marker.read_bytes().hex()}")
        print(f"{label}: {len(cases)}/{len(cases)} BDA, key rejection, and exit-code cases passed", flush=True)


def chain():
    shutil.copytree(SOURCE, STAGE, dirs_exist_ok=True)
    for directory in ("ANIMS", "CAPICS"):
        shutil.copytree(MEDIA / directory, STAGE / directory, dirs_exist_ok=True)
    for source in (MEDIA / "INTRO.EXE", ROOT / "build/cappo_zh/CAPPO.EXE", ROOT / "build/cappo_zh/ZHRES.DAT"):
        shutil.copyfile(source, STAGE / source.name)
    keys = b"031544343"
    build_probe(STAGE, (keys,))
    markers = [STAGE / f"{name}.VGA" for name in SCREENS]
    bda = STAGE / "BDA00.BIN"
    run(STAGE, "call captive.bat", [*markers, bda], 115)
    if bda.read_bytes() != bytes((0, 3, 2, 3, 128, 0, len(keys))):
        raise ValueError(f"Unexpected live BDA snapshot: {bda.read_bytes().hex(' ')}")
    print(f"CAPTIVE.BAT: BDA 04F0..04F4 = {bda.read_bytes()[:5].hex(' ')}", flush=True)
    verify_frames()
    extract()


def pl5_png(name, localized):
    return Image.open(ROOT / "assets" / ("pl5_zh" if localized else "pl5_orig") / f"{name}.png")


def screen(stem):
    return Image.frombytes("P", (320, 200), (STAGE / f"{stem}.VGA").read_bytes()[768:])


def verify_frames():
    for number, allowed in FILMS:
        palette, frames, _ = decode((MEDIA / "ANIMS" / f"TEST{number}.ANM").read_bytes())
        capture = (STAGE / f"ANM{number}.VGA").read_bytes()
        if capture[:768] != palette or not any(capture[768:] == frames[i] for i in allowed):
            raise ValueError(f"TEST{number}: live FILEPLAY framebuffer or palette differs from decoder")
    print("FILEPLAY: all four live frames and their DAC palettes match the decoder exactly", flush=True)

    game = pl5_png("GAMESCRN", True)
    title = screen("TITLE")
    for bounds in ((265, 0, 312, 7), (33, 61, 174, 165)):
        if title.crop(bounds).tobytes() != game.crop(bounds).tobytes():
            raise ValueError(f"CAPPO title does not match GAMESCRN in {bounds}")
    holamap = screen("HOLAMAP")
    if holamap.crop((265, 0, 312, 7)).tobytes() != game.crop((265, 0, 312, 7)).tobytes():
        raise ValueError("CAPPO Holamap camera bezel does not match GAMESCRN")
    icons = pl5_png("ICONS", True)
    for name, (left, top) in {"save": (264, 105), "orbit": (192, 65), "land": (240, 65)}.items():
        x, y, right, bottom = rectangles()[name]
        for j in range(bottom - y):
            for i in range(right - x):
                pixel = icons.getpixel((x + i, y + j))
                if pixel not in (0, 16, 18) and holamap.getpixel((left + i, top + j)) != pixel:
                    raise ValueError(f"CAPPO Holamap {name} differs from localized atlas")
    print("CAPPO: title art, credits, camera and three Holamap command sprites match the atlas", flush=True)


def extract():
    SHOTS.mkdir(parents=True, exist_ok=True)
    for stem, name in SCREENS.items():
        capture = (STAGE / f"{stem}.VGA").read_bytes()
        if len(capture) != 64768 or max(capture[:768]) > 63:
            raise ValueError(f"{stem}: invalid VGA capture")
        image = Image.frombytes("P", (320, 200), capture[768:])
        image.putpalette(vga_palette(capture[:768]))
        path = SHOTS / f"stage5_{name}.png"
        image.save(path)
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {"matrix": matrix, "chain": chain, "extract": extract, "check": verify_frames}
    parser.add_argument("mode", choices=actions)
    actions[parser.parse_args().mode]()
