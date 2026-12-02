"""Decode and preview the Captive intro's FILEPLAY animations."""

import argparse
from struct import unpack_from

from PIL import Image

from pl5_codec import HEIGHT, WIDTH, vga_palette
from unlzexe import ROOT, SOURCE

PALETTE_SIZE = 256 * 3
FRAME_SIZE = WIDTH * HEIGHT


def word(data, offset):
    return unpack_from("<H", data, offset)[0]


def script_frames(script):
    """Read FILEPLAY's playback commands, retaining each range endpoint."""
    endpoints = set()
    cursor = 0
    while cursor < len(script):
        command = script[cursor]
        cursor += 1
        if command == 0:
            first, last, _delay = script[cursor:cursor + 3]
            endpoints.update((first, last))
            cursor += 3
        elif command == 1:
            cursor += 1
        elif command > 5:
            return endpoints
    raise ValueError("ANM playback script has no terminator")


def apply_delta(data, start, pixels):
    """Emulate FILEPLAY 04c3h, including its odd-byte terminator."""
    cursor, pixel = start, 0
    while True:
        low, high = data[cursor:cursor + 2]
        cursor += 2
        if low and high:
            pixels[pixel] ^= low
            pixels[pixel + 1] ^= high
            pixel += 2
            continue
        if low:
            pixels[pixel] ^= low
            pixel += 1
            high = data[cursor]
            cursor += 1
        if high == 0:
            break
        pixel += high
        if pixel > FRAME_SIZE:
            raise ValueError("ANM delta skip exceeds frame bounds")
    end = cursor + 2
    if word(data, cursor) != end - start:
        raise ValueError(f"ANM reverse link mismatch at {cursor:#x}")
    return end


def decode(data):
    cursor = word(data, PALETTE_SIZE)
    endpoints = script_frames(data[PALETTE_SIZE + 2:cursor])
    pixels = bytearray(FRAME_SIZE)
    frames = []
    while cursor < len(data):
        cursor = apply_delta(data, cursor, pixels)
        frames.append(bytes(pixels))
    if not frames or max(endpoints, default=0) >= len(frames):
        raise ValueError("ANM playback references a missing frame")
    return data[:PALETTE_SIZE], frames, endpoints


def previews(frames, endpoints, major_change):
    selected = {0, len(frames) - 1} | endpoints
    changes = [sum(a != b for a, b in zip(previous, current))
               for previous, current in zip(frames, frames[1:])]
    for index, changed in enumerate(changes, 1):
        if changed >= major_change * FRAME_SIZE:
            selected.add(index)
    if len(frames) > 2:
        selected.add(max(range(1, len(frames) - 1), key=lambda index: changes[index - 1]))
    return sorted(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--major-change", type=float, default=0.25,
                        help="fraction of pixels changed since the previous frame")
    args = parser.parse_args()
    if not 0 <= args.major_change <= 1:
        parser.error("--major-change must be between 0 and 1")
    output = ROOT / "assets" / "anm_preview"
    output.mkdir(parents=True, exist_ok=True)
    total = saved = 0
    for number in range(16):
        name = f"TEST{number}"
        data = (SOURCE / "ANIMS" / f"{name}.ANM").read_bytes()
        palette, frames, endpoints = decode(data)
        indices = previews(frames, endpoints, args.major_change)
        for index in indices:
            image = Image.frombytes("P", (WIDTH, HEIGHT), frames[index])
            image.putpalette(vga_palette(palette))
            image.save(output / f"{name}_frame{index}.png", bits=8)
        total += len(frames)
        saved += len(indices)
        print(f"{name}: {len(frames)} decoded, {len(indices)} previews")
    print(f"ANM: {total} frames decoded, {saved} previews saved")


if __name__ == "__main__":
    main()
