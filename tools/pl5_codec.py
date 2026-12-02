"""Convert Captive PL5 screens to and from 320x200 indexed PNGs."""

import argparse
from pathlib import Path

from PIL import Image

from unlzexe import OUTPUT, ROOT, SOURCE, load_image

WIDTH, HEIGHT = 320, 200
VGA_PALETTE = 0xE4F0 + 0x07DE


def vga_palette(data):
    return bytes((value << 2) | (value >> 4) for value in data)


def cappo_palette(path):
    return vga_palette(load_image(path)[VGA_PALETTE:VGA_PALETTE + 96])


def decode(data, palette):
    if len(data) != 40_000:
        raise ValueError("PL5 must contain exactly 40,000 bytes")
    pixels = bytearray()
    # CAPPO 1075h–10e7h extracts eight indices from each five-byte group.
    for a, b, c, d, e in zip(*(data[index::5] for index in range(5))):
        pixels.extend((a & 31, b & 31, (b >> 6) << 3 | a >> 5,
                       (c & 15) << 1 | (b >> 5) & 1, d & 31,
                       (d >> 5) << 2 | c >> 6, e & 31,
                       (e >> 5) << 2 | (c >> 4) & 3))
    image = Image.frombytes("P", (WIDTH, HEIGHT), bytes(pixels))
    image.putpalette(palette)
    return image


def encode(image):
    if image.mode != "P" or image.size != (WIDTH, HEIGHT):
        raise ValueError("Expected a 320x200 indexed PNG")
    pixels = image.tobytes()
    if max(pixels) > 31:
        raise ValueError("PL5 supports palette indices 0 through 31")
    data = bytearray()
    for a, b, c, d, e, f, g, h in zip(*(pixels[index::8] for index in range(8))):
        data.extend((a | (c & 7) << 5,
                     b | (d & 1) << 5 | (c >> 3) << 6,
                     d >> 1 | (h & 3) << 4 | (f & 3) << 6,
                     e | (f >> 2) << 5,
                     g | (h >> 2) << 5))
    return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cappo", type=Path, default=OUTPUT / "CAPPO.EXE")
    modes = parser.add_subparsers(dest="mode")
    for mode in ("decode", "encode"):
        command = modes.add_parser(mode)
        command.add_argument("input", type=Path)
        command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.mode == "encode":
        with Image.open(args.input) as image:
            args.output.write_bytes(encode(image))
        return
    palette = cappo_palette(args.cappo)
    if args.mode == "decode":
        decode(args.input.read_bytes(), palette).save(args.output, bits=8)
        return
    output = ROOT / "assets" / "pl5_orig"
    output.mkdir(parents=True, exist_ok=True)
    files = sorted((SOURCE / "CAPICS").glob("*.PL5"))
    if len(files) != 23:
        raise ValueError(f"Expected 23 PL5 files, found {len(files)}")
    for path in files:
        original = path.read_bytes()
        destination = output / f"{path.stem}.png"
        decode(original, palette).save(destination, bits=8)
        with Image.open(destination) as image:
            if encode(image) != original:
                raise ValueError(f"{path.name}: byte-for-byte round trip failed")
    print(f"PL5: {len(files)}/{len(files)} byte-for-byte round trips passed")


if __name__ == "__main__":
    main()
