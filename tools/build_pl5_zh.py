"""Localize the VGA title credits and two commands in CAPPO's PL5 atlas."""

import json
from struct import unpack_from

from PIL import Image, ImageDraw

from pl5_codec import cappo_palette, decode, encode
from stage5_pixels import MEDIA, ROOT, draw
from unlzexe import OUTPUT, SOURCE, load_image

def title(image, strings):
    # The logo's descending white pixels and black shadow reach row 97.
    for y in range(93, 98):
        for x in range(89, 174):
            if not 100 <= x <= 105:
                image.putpixel((x, y), 4)
    image.paste(4, (33, 98, 175, 166))
    lines = (
        (strings["title_edition"], 101, 17),
        (strings["subtitle_design"], 114, 25),
        (strings["pc_conversion_qa"], 127, 31),
        (strings["intro_art"], 140, 11),
        (strings["copyright"], 153, 26),
    )
    for message, y, color in lines:
        draw(image, message, 104, y, color, shadow=0)
    return {"Camera bezel": (265, 0, 312, 15), "Title viewport": (27, 53, 184, 172)}


def sprite_box(offset, groups, height):
    y, within_row = divmod(offset, 200)
    if within_row % 5:
        raise ValueError(f"Unaligned CAPPO sprite offset {offset:#x}")
    x = within_row // 5 * 8
    return x, y, x + groups * 8, y + height


def rectangles():
    image = load_image(OUTPUT / "CAPPO.EXE")
    ds = 0xE4F0
    # The command atlas has 24-pixel cells. The VGA blitters use CH
    # for the height and CL for the group count (8 decoded pixels each).
    save = unpack_from("<H", image, ds + 0x9DD2)[0]
    orbit, land = (unpack_from("<H", image, offset)[0] for offset in (0x561C, 0x5618))
    if image[0x5B0A:0x5B0E] != bytes.fromhex("b5 13 b1 03"):
        raise ValueError("CAPPO map command blit dimensions differ")
    boxes = {"save": sprite_box(save, 3, 19),
             "orbit": sprite_box(orbit, 3, 19),
             "land": sprite_box(land, 3, 19)}
    for name, offset in (("life", 0x23130), ("power", 0x23138)):
        source, _, groups, height, _, _ = unpack_from("<HH4B", image, offset)
        boxes[name] = sprite_box(source, groups, height)
    if boxes != {"save": (160, 0, 184, 19), "orbit": (160, 19, 184, 38),
                 "land": (152, 102, 176, 121), "life": (256, 110, 288, 117),
                 "power": (240, 117, 288, 124)}:
        raise ValueError(f"Unexpected sprite atlas layout: {boxes}")
    return boxes


def icons(image, strings):
    boxes = rectangles()
    # Reconstruct the backdrop behind the English words. Keep the
    # surrounding green tile, planet disk, spacecraft silhouette and floppy shutter.
    for y in range(11, 16):
        for x in range(167, 178):
            if image.getpixel((x, y)) == 24:
                image.putpixel((x, y), 26)
    draw(image, strings["save"], 172, 7, 17, outline=18)
    for y in range(20, 26):
        for x in range(163, 180):
            image.putpixel((x, y), 27 if x < 178 else 18)
    for y in range(102, 107):
        for x in range(155, 170):
            image.putpixel((x, y), 7 if x < 158 else 5)
    for name in ("orbit", "land"):
        x, y, right, _ = boxes[name]
        draw(image, strings[name], (x + right) // 2, y + 1, 17, outline=18)
    # Render 9px Chinese LIFE/POWER labels in the unused bottom-right yellow atlas area
    # using transparent background (index 0) and 1px black drop shadow (index 18).
    boxes["life_zh"] = (240, 128, 272, 138)
    boxes["power_zh"] = (240, 140, 272, 150)
    for key, label, color in (("life_zh", "life", 31), ("power_zh", "power", 25)):
        x, y, right, bottom = boxes[key]
        image.paste(0, (x, y, right, bottom))
        draw(image, strings[label], x + 19, y - 1, color, shadow=18)
    return boxes


def compare(before_after):
    crops = list(before_after)
    sheet = Image.new("RGB", (680, 24 + sum(18 + scale * (box[3] - box[1])
                                          for _, _, _, box, scale in crops)),
                      "#151a22")
    caption = ImageDraw.Draw(sheet)
    caption.text((8, 6), "ORIGINAL", fill="white")
    caption.text((348, 6), "LOCALIZED", fill="white")
    y = 24
    for name, original, localized, box, scale in crops:
        caption.text((8, y), f"{name}  /  {scale}x", fill="white")
        y += 15
        for x, image in ((8, original), (348, localized)):
            crop = image.crop(box).convert("RGB")
            sheet.paste(crop.resize((crop.width * scale, crop.height * scale), Image.Resampling.NEAREST), (x, y))
        y += scale * (box[3] - box[1]) + 3
    sheet.save(MEDIA / "pl5_compare.png")


def build():
    rows = json.loads((ROOT / "translation/media_text_zh.json").read_text(encoding="utf-8"))
    palette = cappo_palette(OUTPUT / "CAPPO.EXE")
    assets = ROOT / "assets/pl5_zh"
    assets.mkdir(parents=True, exist_ok=True)
    (MEDIA / "CAPICS").mkdir(parents=True, exist_ok=True)
    previews = []
    for row in rows["pl5"]:
        name = row["asset"]
        original = Image.open(ROOT / "assets/pl5_orig" / name.replace(".PL5", ".png"))
        source = (SOURCE / "CAPICS" / name).read_bytes()
        if encode(original) != source or bytes(original.getpalette()[:96]) != palette:
            raise ValueError(f"{name}: source PNG does not match the original PL5 and CAPPO palette")
        localized = original.copy()
        strings = {entry["id"]: entry["zh_annotated"] for entry in row["labels"]}
        regions = (title if name == "GAMESCRN.PL5" else icons)(localized, strings)
        editable = ("Title viewport",) if name == "GAMESCRN.PL5" else ("save", "orbit", "land", "life_zh", "power_zh")
        for i, (before, after) in enumerate(zip(original.tobytes(), localized.tobytes())):
            if before != after and not any(x <= i % 320 < r and y <= i // 320 < b
                                           for x, y, r, b in (regions[key] for key in editable)):
                raise ValueError(f"{name}: edit outside atlas region at {(i % 320, i // 320)}")
        png = assets / name.replace(".PL5", ".png")
        localized.save(png, bits=8)
        with Image.open(png) as indexed:
            packed = encode(indexed)
            if len(packed) != 40_000 or decode(packed, palette).tobytes() != indexed.tobytes():
                raise ValueError(f"{name}: 40,000-byte round trip failed")
            if bytes(indexed.getpalette()[:96]) != palette or encode(decode(packed, palette)) != packed:
                raise ValueError(f"{name}: palette or packed bytes changed during round trip")
        (MEDIA / "CAPICS" / name).write_bytes(packed)
        previews.extend((label, original, localized, box,
                         4 if label in ("save", "orbit", "land", "life_zh", "power_zh") else 2)
                        for label, box in regions.items())
        print(f"{name}: {len(packed)} bytes, palette and pixel/byte round trip exact")
    compare(previews)


if __name__ == "__main__":
    build()
