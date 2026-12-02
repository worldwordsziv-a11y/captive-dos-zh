"""Build the seven localized FILEPLAY animations with their original scripts."""

import json

from PIL import Image, ImageDraw

from anm_inspect import FRAME_SIZE, PALETTE_SIZE, apply_delta, decode, word
from pl5_codec import vga_palette
from stage5_pixels import MEDIA, ROOT, draw, width
from unlzexe import OUTPUT, SOURCE, load_image

COUNTS = {0: 1, 2: 5, 4: 11, 7: 1, 11: 1, 12: 2, 15: 1}


def encode_delta(previous, frame):
    """Encode a reversible XOR delta for FILEPLAY 04c3h."""
    if len(previous) != FRAME_SIZE or len(frame) != FRAME_SIZE:
        raise ValueError("Invalid frame length")
    xor = bytes(a ^ b for a, b in zip(previous, frame))
    out = bytearray()
    pos = 0
    end = len(xor.rstrip(b"\0"))
    while pos < end:
        if not xor[pos]:
            start = pos
            while pos < end and pos - start < 255 and not xor[pos]:
                pos += 1
            out.extend((0, pos - start))
        elif pos + 1 < end and xor[pos + 1]:
            out.extend(xor[pos:pos + 2])
            pos += 2
        else:
            value = xor[pos]
            pos += 1
            if pos == end:
                out.extend((value, 0, 0))
                break
            start = pos
            while pos < end and pos - start < 255 and not xor[pos]:
                pos += 1
            out.extend((value, 0, pos - start))
    else:
        out.extend((0, 0))
    out.extend((len(out) + 2).to_bytes(2, "little"))
    return bytes(out)


def translate(number, index, frame, lines, palette):
    image = Image.frombytes("P", (320, 200), frame)
    image.putpalette(vga_palette(palette))
    orange = 224
    if number == 2 and index < 3:
        return image
    if number in (0, 7, 11):
        image.paste(0, (0, 0, 320, 200))
        messages = lines[0].split("{NL}") if number == 7 else [
            lines[0].replace("{NL}", "  ")]
        for i, message in enumerate(messages):
            y = (200 - (len(messages) - 1) * 27 - 20) // 2 + i * 27
            draw(image, message, 160, y, orange, scale=2, shadow=9)
    elif number in (2, 4):
        # The two nonblack courtroom pixels on TEST2 row 144 are artwork.
        image.paste(0, (0, 145, 320, 200))
        draw(image, lines[0].replace("{NL}", ""), 160, 163, orange, shadow=9)
    elif number == 12:
        message = lines[0] if index == 0 else "：".join(lines)
        if image.crop((0, 145, 320, 200)).getbbox():
            raise ValueError("CRT subtitle region must be black")
        draw(image, message, 160, 158, 80, shadow=89)
    else:
        # The red logos sit outside the original title/copyright ink.
        image.paste(0, (78, 20, 240, 48))
        image.paste(0, (0, 55, 320, 165))
        credits = [lines[0] + "  CAPTIVE", "(C) 1992 Mindscape", *lines[2:]]
        for message, y, color, scale in zip(credits, (18, 43, 65, 91, 137),
                                             (orange, 73, 85, 103, 148), (2, 1, 1, 1, 1)):
            if y == 18 and width(message) * scale > 200:
                raise ValueError("Credits would overlap the logos")
            draw(image, message, 160, y, color, scale=scale)
    return image


def build():
    catalog = json.loads((ROOT / "translation/media_text_zh.json").read_text(encoding="utf-8"))
    player = load_image(OUTPUT / "FILEPLAY.EXE")
    if player[0x57:0x5c] != bytes.fromhex("bb b6 35 b4 48"):
        raise ValueError("FILEPLAY animation allocation has changed")
    capacity = word(player, 0x58) * 16
    destination = MEDIA / "ANIMS"
    destination.mkdir(parents=True, exist_ok=True)
    previews = []
    for row in catalog["anm"]:
        name = row["asset"]
        number = int(name[4:-4])
        original = (SOURCE / "ANIMS" / name).read_bytes()
        palette, frames, endpoints = decode(original)
        if len(frames) != COUNTS[number]:
            raise ValueError(f"{name}: unexpected original frame count")
        first = word(original, PALETTE_SIZE)
        header = original[:first]
        lines = [cue["zh_annotated"] for cue in row["cues"]]
        images = [translate(number, i, frame, lines, palette) for i, frame in enumerate(frames)]
        localized = [image.tobytes() for image in images]
        old_pixels = bytearray(FRAME_SIZE)
        cursor = first
        chunks = [header]
        previous = bytes(FRAME_SIZE)
        for i, (initial, replacement) in enumerate(zip(frames, localized)):
            end = apply_delta(original, cursor, old_pixels)
            if old_pixels != initial:
                raise ValueError(f"{name}: original frame scan disagrees with decoder")
            if initial == replacement and (i == 0 or frames[i - 1] == previous):
                delta = original[cursor:end]
            else:
                delta = encode_delta(previous, replacement)
            if len(delta) > 0xffe0:
                raise ValueError(f"{name}: one delta exceeds FILEPLAY's normalized segment window")
            # FILEPLAY uses the size footer when stepping backwards.
            reversed_pixels = bytearray(replacement)
            if apply_delta(delta, 0, reversed_pixels) != len(delta) or reversed_pixels != previous:
                raise ValueError(f"{name}: reverse frame mismatch")
            chunks.append(delta)
            previous = replacement
            cursor = end
        result = b"".join(chunks)
        if len(result) > capacity or result[:first] != header:
            raise ValueError(f"{name}: FILEPLAY buffer or header mismatch")
        if decode(result) != (palette, localized, endpoints):
            raise ValueError(f"{name}: forward frame mismatch")
        (destination / name).write_bytes(result)
        for i in {2: (3, 4), 4: (0, 10), 12: (0, 1)}.get(number, (0,)):
            previews.append((f"{name}  FRAME {i}", images[i]))
        print(f"{name}: {len(result)} bytes, {len(frames)} frames, forward/reverse OK")
    if len(previews) != 10:
        raise ValueError("Incomplete ANM preview")
    sheet = Image.new("RGB", (656, 1120), "#151a22")
    labels = ImageDraw.Draw(sheet)
    for i, (name, frame) in enumerate(previews):
        x, y = 4 + i % 2 * 328, 4 + i // 2 * 224
        sheet.paste(frame.convert("RGB"), (x, y))
        labels.text((x + 2, y + 203), name, fill="white")
    sheet.save(MEDIA / "anm_zh_preview.png")


if __name__ == "__main__":
    build()
