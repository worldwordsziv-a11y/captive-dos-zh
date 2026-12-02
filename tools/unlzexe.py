"""Unpack Captive's LZEXE 0.91 DOS executables."""

import argparse
import os
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("CAPTIVE_ORIG_DIR", str(ROOT.parent / "captive-dos" / "CAPTIVE")))
OUTPUT = ROOT / "build" / "orig_unpacked"
MZ = struct.Struct("<14H")
EXPECTED = {"CAPPO.EXE": 172, "INTRO.EXE": 2, "FILEPLAY.EXE": 11, "GM.EXE": 2}


class PackedStream:
    def __init__(self, data):
        self.data = data
        self.position = 0

    def byte(self):
        value = self.data[self.position]
        self.position += 1
        return value

    def word(self):
        low = self.byte()
        return low | self.byte() << 8

    def bit(self):
        value = self.bits & 1
        self.bits >>= 1
        self.remaining -= 1
        # The real stub fetches the next control word before reading operands.
        if self.remaining == 0:
            self.bits = self.word()
            self.remaining = 16
        return value


def expand_image(data):
    stream = PackedStream(data)
    stream.bits = stream.word()
    stream.remaining = 16
    image = bytearray()
    while True:
        if stream.bit():
            image.append(stream.byte())
            continue
        if stream.bit():
            low, high = stream.byte(), stream.byte()
            displacement = (low | (high & 0xF8) << 5) - 0x2000
            length = (high & 7) + 2
            if length == 2:
                extension = stream.byte()
                if extension == 0:
                    return bytes(image)
                if extension == 1:
                    # Segment normalization leaves the linear cursor unchanged.
                    continue
                length = extension + 1
        else:
            length = (stream.bit() << 1 | stream.bit()) + 2
            displacement = stream.byte() - 0x100
        if -displacement > len(image):
            raise ValueError("LZ91 back-reference precedes the image")
        for _ in range(length):
            image.append(image[displacement])


def expand_relocations(data):
    stream = PackedStream(data)
    segment = offset = 0
    relocations = []
    while True:
        delta = stream.byte()
        if delta == 0:
            delta = stream.word()
            if delta == 0:
                segment += 0xFFF
                continue
            if delta == 1:
                return relocations
        paragraphs, offset = divmod(offset + delta, 16)
        segment += paragraphs
        relocations.append((offset, segment))


def unpack(data):
    header = list(MZ.unpack_from(data))
    if header[0] != 0x5A4D or data[28:32] != b"LZ91":
        raise ValueError("Expected an LZ91-packed MZ executable")
    stub = (header[4] + header[11]) * 16
    ip, cs, sp, ss, compressed, extra, stub_size = struct.unpack_from("<7H", data, stub)
    image = expand_image(data[stub - compressed * 16:stub])
    relocations = expand_relocations(data[stub + 0x158:stub + stub_size])
    if any(segment * 16 + offset + 2 > len(image) for offset, segment in relocations):
        raise ValueError("LZ91 relocation outside the load image")
    table = b"".join(struct.pack("<HH", *entry) for entry in relocations)
    # Conventional UNLZEXE layout. LZEXE does not retain original header padding.
    relocation_offset = 0x1C
    header_size = (relocation_offset + len(table) + 511) & ~511
    size = header_size + len(image)
    allocation = extra + (stub_size + 15) // 16
    minalloc = header[5] - allocation
    maxalloc = header[6] if header[6] == 0xFFFF else header[6] - allocation
    fields = (0x5A4D, size % 512, (size + 511) // 512, len(relocations),
              header_size // 16, minalloc, maxalloc, ss, sp, 0, ip, cs,
              relocation_offset, 0)
    return (MZ.pack(*fields) + table).ljust(header_size, b"\0") + image


def load_image(path):
    data = path.read_bytes()
    return data[MZ.unpack_from(data)[4] * 16:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name, expected in EXPECTED.items():
        data = unpack((args.source / name).read_bytes())
        count = MZ.unpack_from(data)[3]
        if count != expected:
            raise ValueError(f"{name}: expected {expected} relocations, decoded {count}")
        (args.output / name).write_bytes(data)
        print(f"{name}: {len(data):,} bytes, {count} relocations")


if __name__ == "__main__":
    main()
