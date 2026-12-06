"""Build the Stage 4 VGA edition from the validated unpacked MZ image."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from validate_translation import BYTES, DS, parse, read_json, validate

ROOT = Path(__file__).resolve().parents[1]
NASM = Path(os.environ.get("NASM") or shutil.which("nasm") or "nasm")
FONT = ROOT / "assets/fonts/fusion-pixel-10px-monospaced-zh_hans.bdf"
MENU_BLIT_Y_OFFSET = 3
MENU_CATEGORIES = {"pause_menu", "save_load_format", "disk_status"}
HEADER = struct.Struct("<4s5H")
MAGIC = b"CPZ4"
EXPORTS = (
    "startup", "render", "mission", "copyright", "system_title", "shop_gate",
    "shop_home", "list_row", "material_row", "grade_row", "skills_row",
    "disk_click", "skip_row", "skill_confirm", "disk_format", "numeric_segment",
    "disk_gui_segment", "end",
)
TRAINER_EXPORTS = (
    "trainer_irq", "trainer_tick", "trainer_hp", "trainer_condition", "trainer_ammo",
    "trainer_present", "trainer_password", "trainer_transition",
)


def u16(number):
    return struct.pack("<H", number)


def hex_bytes(data):
    return data.hex(" ").upper()


def atlas(bdf, characters, *, baseline=9):
    """Place BDF pixels relative to the baseline in a 10×10 cell."""
    wanted = {ord(character) for character in characters}
    found = {}
    for block in bdf.split("STARTCHAR ")[1:]:
        lines = block.splitlines()
        encoding = int(lines[1].split()[1])
        if encoding not in wanted:
            continue
        bbx = next(line for line in lines if line.startswith("BBX "))
        width, height, x, y = map(int, bbx.split()[1:])
        top = baseline - (y + height)
        pixels = lines[lines.index("BITMAP") + 1:][:height]
        if x < 0 or x + width > 10 or top < 0 or top + height > 10:
            raise ValueError(f"U+{encoding:04X} BBX exceeds 10x10: {bbx}")
        rows = [0] * 10
        for row, bits in enumerate(pixels, top):
            bits = int(bits, 16) >> (-width % 8)
            rows[row] = bits << (16 - x - width)
        found[encoding] = struct.pack(">10H", *rows)
    return b"".join(found[ord(c)] for c in characters)


def encode(row, glyphs):
    key = row["id"][6:]
    parts = parse(row["zh_annotated"], row["patch_mode"])
    output = bytearray()
    line_y = row.get("line_y")
    y_offset = MENU_BLIT_Y_OFFSET if row["category"] in MENU_CATEGORIES else 0
    lines = iter(y - y_offset for y in line_y or ())
    if line_y:
        first_y = next(lines)
        if not row["has_header_3b"]:
            output.extend((7, first_y))
    bold_count = 0
    skill = key == "1906f"
    for kind, operand in parts:
        if kind == "text" and key == "18dea" and operand == "?":
            output.append(9)
        elif kind == "text":
            output.extend(glyphs[operand] if operand in glyphs else operand.encode("ascii"))
        elif kind in {"C", "NOP"}:
            output.append(operand)
        elif kind in {"NL", "HNL"} and line_y:
            output.extend((7, next(lines)))
        elif kind == "VAR" and skill and operand == 0x14:
            output.append(8)
            skill = False
        elif kind == "B" and key == "14274":
            output.append(0x0B + bold_count)
            bold_count += 1
        else:
            output.append(BYTES[kind])
            if operand is not None:
                output.append(operand)
    if key == "1ae10":
        if not output.endswith(b"0001"):
            raise ValueError("mission digit field moved")
        output[-4:] = b"\x09"
    if key == "1a5e3":
        score = output.index(b"0000000000")
        expected = 0xC1DA - 0xC0F3 - 3
        extra = score - expected
        if extra < 0 or output[score-extra:score] != b"\x01" * extra:
            raise ValueError("ending score no longer fits the fixed field")
        del output[score-extra:score]
    if row["category"] == "disk_status":
        # A08C clears the bottom row before drawing the status. Restore the
        # cancel label on its right in the two slot lists.
        output.extend((0x0E, 0x02, 0x6C, 0x91, 0x05))
        output.extend(glyphs[chr(0x53D6)] + glyphs[chr(0x6D88)])
        output.append(0x06)
    return bytes(output) + b"\0"


def record_header(row):
    header = bytearray.fromhex(row["raw_hex"])[:3]
    if "layout_x" in row:
        header[1] = row["layout_x"]
    if row.get("line_y"):
        y_offset = MENU_BLIT_Y_OFFSET if row["category"] in MENU_CATEGORIES else 0
        header[2] = row["line_y"][0] - y_offset
    return bytes(header)


def redirect(index, length=4):
    lo, hi = index % 255, index // 255
    if length < 4:
        raise ValueError("redirect token requires at least 4 bytes")
    return bytes((0x0F, lo + 1, hi + 1)) + b"\x01" * (length - 4) + b"\x00"


def resource_pack(rows, glyphs, bitmaps):
    records = {}
    strings = bytearray()
    pointers = bytearray()
    start = HEADER.size + 2 * len(rows)
    for index, row in enumerate(rows):
        data = encode(row, glyphs)
        records[row["id"]] = index
        pointers.extend(u16(start + len(strings)))
        strings.extend(data)
    glyph_offset = start + len(strings)
    header = HEADER.pack(MAGIC, 1, len(rows), len(glyphs), HEADER.size, glyph_offset)
    resource = header + pointers + strings + bitmaps
    if len(resource) >= 0xFFFF:
        raise ValueError("resource pack exceeds one segment")
    return resource, records, glyph_offset


class Image:
    def __init__(self, original):
        self.original = original
        self.data = bytearray(original)
        self.patches = []
        self.relocations = []
        self.changed = set()

    def patch(self, offset, expected, replacement, name, reloc=()):
        if isinstance(expected, str):
            expected = bytes.fromhex(expected)
        if self.original[offset:offset + len(expected)] != expected:
            raise ValueError(f"{name} at {offset:05X} has an unexpected original signature")
        if len(replacement) > len(expected):
            raise ValueError(f"{name} exceeds the {len(expected)}-byte patch site")
        modified = set(range(offset, offset + len(replacement)))
        if self.changed & modified:
            raise ValueError(f"patch overlap at {name} ({offset:05X})")
        self.changed.update(modified)
        self.data[offset:offset + len(replacement)] = replacement
        self.relocations.extend(offset + index for index in reloc)
        self.patches.append({
            "name": name, "image_offset": f"{offset:05X}",
            "before": hex_bytes(expected[:len(replacement)]),
            "after": hex_bytes(replacement),
        })

    def byte(self, offset, old, new, name):
        self.patch(offset, bytes((old,)), bytes((new,)), name)


def rel16(opcode, address, target):
    return opcode + struct.pack("<h", target - address - len(opcode) - 2)


def rel8(opcode, address, target):
    return bytes((opcode,)) + struct.pack("<b", target - address - 2)


def install_hooks(image, hook_segment, exports, resize):
    def far(name):
        return b"\x9a" + u16(exports[name]) + u16(hook_segment)

    def call_patch(address, signature, endpoint, tail=b"", pad=False):
        payload = far(endpoint) + tail
        if pad:
            payload = payload.ljust(len(bytes.fromhex(signature)), b"\x90")
        image.patch(address, signature, payload, endpoint, (3,))

    def byte(address, old, new, label):
        image.byte(address, old, new, label)

    image.patch(0xB8, "BB 1B 23", b"\xbb" + u16(resize), "DOS PSP resize immediate")
    call_patch(0xEB4, "0E 07 BF AC 42", "startup")
    image.patch(0xA770, "EB 1D 57 8B 3E C1 8D 83 C7", bytes.fromhex("85 DB 75 02 D1 E1 EB 17"),
                "A75B doubles the header Y stride on the full screen")
    call_patch(0xA7BF, "8A 1C 46 0A DB 75", "render", b"\xc3")
    numeric = b"\x30\xe4\x89\xc3" + rel16(b"\xe8", 0xA7C9, 0xA95A) + b"\xcb"
    image.patch(0xA7C5, "03 E9 AD 00 79 09 83 E3", numeric, "A955 selector bridge")
    image.patch(0xAA20, "E9 9C FD", bytes.fromhex("C3 90 90"), "A955 return to owning stream")
    image.patch(0xA1F4, "BE 84 5D", b"\xbe" + u16(0x5D93), "Pause live-state-safe label pointer")
    call_patch(0xD33C, "C6 06 40 C4 11 EB 50", "mission", b"\xc3", pad=True)
    call_patch(0xD34C, "BE 35 C9 BA 54 1A BD F9 27 D3 FA D3 FD FE C1 EB 31",
               "copyright", b"\xc3", pad=True)
    image.patch(0xCEDE, "E8 3D 04", b"\x90" * 3, "Draw the mission title over the map grid")
    image.patch(0xCEFA, "E8 7B 04", rel16(b"\xe8", 0xCEFA, 0xA7F8), "Holamap title draw order")
    image.patch(0xA7F8, "13 EB C4 32 E4 AC 8B", rel16(b"\xe8", 0xA7F8, 0xD31E) +
                rel16(b"\xe9", 0xA7FB, 0xD378), "Holamap title bridge")
    call_patch(0xD378, "BE 81 C9 BA 0A D8 BD EE D7", "system_title", b"\xc3", pad=True)
    image.patch(0xD742, "08 CA", u16(0xCA06), "landing level digit")

    for address, old, new, label in (
        (0xA231, 0x48, 73, "Pause sound window start"),
        (0xCC23, 0x8E, 0x8C, "Ending first window start"),
        (0xCC28, 0x9A, 0x96, "Ending action boundary"),
        (0xCC30, 0xA5, 0xA0, "Ending second window end"),
        (0xAA32, 0x9D, 157, "Shop global exit boundary"),
        (0xAA3C, 0x4C, 84, "Shop box and label bottom edge"),
        (0xAA41, 0x26, 39, "Shop gold target left edge"),
        (0xAA46, 0x38, 59, "Shop gold target right edge"),
        (0xAA4B, 0x94, 151, "Shop item target left edge"),
        (0xAA51, 0xA8, 170, "Shop item target right edge"),
        (0xAAE5, 0x95, 147, "Shop droid repair main menu"),
        (0xAB1C, 0x95, 147, "Shop skip state main menu"),
        (0xAB67, 0x95, 147, "Shop sell main menu"),
        (0xABA5, 0x95, 147, "Shop material main menu"),
        (0xABAD, 0x83, 134, "Shop material window end"),
        (0xABB2, 0x56, 84, "Shop material window start"),
        (0xABDD, 0x95, 147, "Shop grade main menu"),
        (0xABE5, 0x7A, 124, "Shop grade window end"),
        (0xABEA, 0x56, 84, "Shop grade window start"),
        (0xAC08, 0x95, 147, "Shop quote main menu"),
        (0xACCD, 0x8A, 138, "Shop paging window start"),
        (0xB44C, 70, 69, "Shop body ends above the footer"),
        (0xB45A, 6, 7, "Shop footer height"),
        (0xAE30, 6, 7, "Shop main-menu band height"),
        (0xAFB8, 6, 7, "Shop skip band height"),
    ):
        byte(address, old, new, label)
    image.patch(0xAA35, "80 FA 56 73 78", rel16(b"\xe9", 0xAA35, 0xA7D0) + b"\x90\x90",
                "Shop state-sensitive top gate")
    image.patch(0xAA73, "83 F9 4C", b"\xc3", "Shop unlabelled area has no action")
    call_patch(0xA7D0, "60 AE EB EB 80 FB 0A 75 03 E9 9B 00",
               "shop_gate", rel16(b"\x0f\x83", 0xA7D5, 0xAAB2) +
               rel16(b"\xe9", 0xA7D9, 0xAA3A))
    call_patch(0xAABE, "80 FA 79 72 1F BB 01 00 80 FA 83 72 0D 43 80 FA 8C 72 07 43 80 FA 95 72 01 43",
               "shop_home", rel8(0x74, 0xAAC3, 0xAAE2) + rel8(0xEB, 0xAAC5, 0xAAD8), pad=True)
    call_patch(0xAB22, "83 3E 41 8D 00 74 05 80 FA 8C 73 14", "skip_row",
               rel8(0x73, 0xAB27, 0xAB42), pad=True)
    call_patch(0x818C, "80 FA 4E 72 FA 80 FA 5C 72 07 80 FA 6A 77 F0 EB 41",
               "skill_confirm", rel8(0x72, 0x8191, 0x818B) +
               rel8(0x74, 0x8193, 0x819D) + rel8(0xEB, 0x8195, 0x81DE), pad=True)
    call_patch(0x8144, "80 FA 49 72 42 80 EA 49 80 FA 1E 73 3A 33 C0 8A C2 B2 06 F6 F2 8A D0",
               "skills_row", rel8(0x72, 0x8149, 0x818B), pad=True)
    call_patch(0xABCA, "8A C2 2C 56 BB 09 00 8A E7 F6 F3 8A D8 83 F9 68 C3",
               "material_row", b"\xc3", pad=True)
    image.patch(0xABED, "E8 DA FF", rel16(b"\xe8", 0xABED, 0xA7E0), "Grade row dispatch")
    call_patch(0xA7E0, "74 DD FE CB 74 15", "grade_row", b"\xc3")
    list_prefix = bytes((0x80, 0xFA, 147)) + rel16(b"\x0f\x83", 0xAC6D, 0xAA83)
    list_prefix += bytes((0x80, 0xFA, 138)) + rel16(b"\x0f\x83", 0xAC74, 0xACCB)
    list_prefix += bytes((0x80, 0xFA, 84)) + rel16(b"\x0f\x82", 0xAC7B, 0xACBA)
    image.patch(0xAC6A,
                "80 FA 95 72 03 E9 11 FE 80 FA 88 73 54 80 FA 58 72 4F 33 DB 8A DA 80 EB 57 D1 EB D1 EB D1 EB",
                (list_prefix + far("list_row")).ljust(0xAC89 - 0xAC6A, b"\x90"), "Shop list row dispatch",
                (len(list_prefix) + 3,))
    image.patch(0xAE2D, "C0 3A", u16(92 * 160), "Shop main-menu band origin")
    image.patch(0xAFB5, "20 35", u16(83 * 160), "Shop skip band origin")
    image.patch(0xB0CF, "BF E0 29", rel16(b"\xe9", 0xB0CF, 0xB0DF), "Use translated shop home rules")
    image.patch(0xB109, "BF E0 33", rel16(b"\xe9", 0xB109, 0xB112), "Use translated shop list rules")
    image.patch(0xB27F, "BF 60 13", b"\x5b\xc3", "Use translated shop material and grade rules")
    image.patch(0xB130, "B9 A8 02", b"\xb9" + u16(29 * 20), "Shop list Y origin")
    image.patch(0xB16A, "81 C1 A0 00", b"\x81\xc1" + u16(9 * 20), "Shop list Y pitch")
    for pointer, old, columns, y, count, label in (
        (0xB826, "15 21 12 2A 0E 33 0F 3C 13 45 5A 21 5A 2A 57 33 52 3C 59 45",
         (19, 90), 29, 5, "Shop material coordinates"),
        (0xB816, "04 21 04 2A 04 33 04 3C 4C 21 4C 2A 4C 33 4C 3C",
         (4, 74), 29, 4, "Shop grade coordinates"),
    ):
        data = bytes(value for x in columns for row in range(count) for value in (x, y + 10 * row))
        image.patch(DS + pointer, old, data, label)
    image.patch(0x9E90, "E9 8B 00", rel16(b"\xe9", 0x9E90, 0xA804), "Save format button")
    call_patch(0xA804, "C7 06 5C AE FF FF EB B3", "disk_format",
               rel16(b"\xe9", 0xA809, 0x9E6C))
    image.patch(0xA80C, "C7 06 5C AE", rel16(b"\xe8", 0xA80C, 0x9FF0) + b"\xcb",
                "Original dialog near-call bridge")
    call_patch(0xA06E, "80 EA 59 78 D7 33 C0 8A C2 B2 09 F6 F2 8A D0 8B C1 2D 20 00 B1 48 F6 F1 8A C8 F6 C6 01 C3",
               "disk_click", rel16(b"\x0f\x82", 0xA073, 0xA04A) + b"\xf6\xc6\x01\xc3", pad=True)
    image.patch(0xA091, "BF E0 3D B9 09 00", b"\xbf" + u16((102 - MENU_BLIT_Y_OFFSET) * 160) + b"\xb9\x09\x00",
                "Disk status background starts below its top bevel")
    byte(0xA5F6, 0x47, 0x44, "Droid energy text X")

    # A78F receives Y in VGA units (20 per scanline). The inspect buffer
    # starts at screen Y170, with usable scanlines 171 through 196.
    byte(0x8867, 3 * 20, 0, "Item inspect heading Y")
    image.patch(DS + 0x9A99, "90 01", u16(18 * 20), "Item inspect armor and agility Y")
    for pointer, label in ((0x9AA1, "power drain"), (0x9AA9, "ammunition"), (0x9AB1, "energy")):
        image.patch(DS + pointer, "04 01", u16(10 * 20), f"Item inspect {label} Y")
    image.patch(0x60ED, "90 01", u16(18 * 20), "Item inspect jam notice Y")

    # Redirect droid inventory LIFE/POWER sprite descriptors to 9px Chinese labels
    # placed in the unused yellow region of ICONS.PL5, and shift POWER bar down 1px
    # (keeping LIFE bar at py=97 clear of the weight readout above it).
    image.patch(0x23130, "90 56 B8 3C 04 07 04 06",
                struct.pack("<HH4B", 0x6496, 91 * 160 + 24, 4, 10, 4, 6),
                "Droid inventory LIFE Chinese sprite")
    image.patch(0x23138, "FE 5B 70 40 06 07 02 06",
                struct.pack("<HH4B", 0x6DF6, 101 * 160 + 24, 4, 10, 4, 6),
                "Droid inventory POWER Chinese sprite")
    image.patch(0x0A3B2, "BF 98 40", b"\xbf" + u16(104 * 160 + 56),
                "Droid inventory POWER bar Y")


def patch_text(image, rows, records, glyphs):
    # Verify the complete catalog, including overlapping selector suffixes,
    # against the immutable image before writing any redirect.
    for row in rows:
        if row["exe"] != "CAPPO.EXE":
            continue
        offset = int(row["image_offset"], 16)
        original = bytes.fromhex(row["raw_hex"])
        if image.original[offset:offset + len(original)] != original:
            raise ValueError(f"catalog source mismatch for {row['id']}")
        if row["patch_mode"] not in {"redirect", "inplace_fixed"}:
            continue
        prefix = record_header(row) if row["has_header_3b"] else b""
        if row["patch_mode"] == "redirect":
            # Pad non-overlapping redirects with NOP 0x01 up to the original NUL
            # so NUL-delimited tables (B4B4 items, B4CF materials/grades) keep
            # exact entry boundaries and flag bytes.
            pad_len = 4 if row["id"] in {"cappo_14274", "cappo_1a213", "cappo_1a217"} else len(original) - len(prefix)
            body = redirect(records[row["id"]], pad_len)
        else:
            body = encode(row, glyphs)
        image.patch(offset, original, prefix + body, row["id"])
        if row["id"] == "cappo_14274":
            # The menu overwrites the original body byte at DS:5D87.
            # A1F4 now loads this record at the unused end of its own slot.
            image.patch(offset + 15, "4D 55 53 49 43 06 00", prefix + body,
                        "Pause SFX/music header and redirect alias")
    # Both original slots can hold distinct four-byte tokens including NUL.
    image.patch(DS + 0xBFEC, "23 BD", u16(0xBD23), "VAR:22 independent redirect")
    image.patch(DS + 0xBFEE, "27 BD", u16(0xBD27), "VAR:23 independent redirect")


def trainer_bitmaps(bdf):
    labels = ("锁血", "锁血无敌：开", "锁血无敌：关", "全员恢复+65500金币", "经验与属性已强化")
    bitmaps = []
    for index, label in enumerate(labels):
        cells = list(struct.iter_unpack(">10H", atlas(bdf, label)))
        pitch = (len(label) * 10 + 7) // 8
        rows = bytearray((pitch,))
        for y in range(10):
            row = 0
            for x in range(len(label)):
                row = (row << 10) | (cells[x][y] >> 6)
            rows.extend((row << (pitch * 8 - len(label) * 10)).to_bytes(pitch, "big"))
        bitmaps.append(f"trainer_bitmap_{index}: db " + ",".join(map(str, rows)))
    return "\n".join(bitmaps) + "\n"


def install_trainer_hooks(image, hook_segment, exports):
    sites = (
        (0x066E, "0A C0 78 29 3C 2A 74 25", "irq", b""),
        (0x4328, "33 C0 39 06 77 8D", "tick", b""),
        (0x8BDC, "8B 54 28 0B D2", "hp", b""),
        (0x8C34, "8B 5C 28 0B DB", "condition", b""),
        (0x92FF, "80 7C 03 00 74 2D FE 4C 03", "ammo", b""),
        (0x448F, "B9 00 7D F3 A5", "present", b""),
        (0xB517, "E8 4F 00 53 2E 8E 06 B6 42", "password", b"\x53"),
        (0x4387, "E8 DC 88 E8 13 CB", "transition", b""),
    )
    for address, signature, gate, tail in sites:
        name = "trainer_" + gate
        payload = b"\x9a" + u16(exports[name]) + u16(hook_segment) + tail
        image.patch(address, signature, payload.ljust(len(bytes.fromhex(signature)), b"\x90"),
                    name, (3,))


def build(output, *, trainer=False):
    subprocess.run([sys.executable, str(ROOT / "tools/validate_translation.py")], check=True)
    source = (ROOT / "build/orig_unpacked/CAPPO.EXE").read_bytes()
    mz = list(struct.unpack_from("<14H", source))
    if mz[0] != 0x5A4D or mz[3] != 172 or mz[10:12] != [0, 0]:
        raise ValueError("unexpected unpacked CAPPO MZ layout")
    header_size = mz[4] * 16
    original = source[header_size:]
    catalog = ROOT / "translation"
    rows = read_json(catalog / "strings_zh.json")
    bdf = FONT.read_text(encoding="utf-8")
    errors, characters = validate(rows, read_json(catalog / "strings_extracted.json"),
                                  read_json(catalog / "media_text_zh.json"), original, bdf)
    if any(errors.values()):
        raise ValueError("catalog validation failed")
    characters = sorted(characters)
    glyphs = {character: bytes((0x10 + index // 223, 0x20 + index % 223))
              for index, character in enumerate(characters)}
    res_rows = [row for row in rows if row["patch_mode"] in {"redirect", "vector_d31e"}]
    resource, records, glyph_offset = resource_pack(res_rows, glyphs, atlas(bdf, characters))
    output.mkdir(parents=True, exist_ok=True)
    # Keep the entire original load image and DOS minimum area ahead of the hook.
    hook_segment = (len(original) + 15) // 16 + mz[5]
    hook_start = hook_segment * 16
    hook_path = output / "cappo_zh_hook.bin"
    defines = {
        "GAME_SEGMENT": mz[11],
        "RESOURCE_SIZE": len(resource),
        "RESOURCE_STRINGS": len(records),
        "RESOURCE_GLYPHS": len(characters),
        "RESOURCE_GLYPHS_OFFSET": glyph_offset,
        "VECTOR_MISSION": records["cappo_1ae10"],
        "VECTOR_COPYRIGHT": records["cappo_1ae25"],
        "VECTOR_SYSTEM": records["cappo_1ae71"],
        "MENU_BLIT_Y_OFFSET": MENU_BLIT_Y_OFFSET,
    }
    export_names = EXPORTS
    asm_options = []
    if trainer:
        defines["TRAINER"] = 1
        export_names += TRAINER_EXPORTS
        (output / "cappo_trainer_bitmaps.inc").write_text(trainer_bitmaps(bdf), encoding="ascii")
        asm_options = ["-I", str(ROOT / "src") + "/", "-I", str(output) + "/"]
    subprocess.run([str(NASM), "-f", "bin", *asm_options, *(f"-D{k}={v}" for k, v in defines.items()),
                    "-o", str(hook_path), str(ROOT / "src/cappo_zh_hook.asm")], check=True)
    hook = hook_path.read_bytes()
    exports = dict(zip(export_names, struct.unpack_from(f"<{len(export_names)}H", hook), strict=True))
    if exports["end"] != len(hook):
        raise ValueError("unexpected hook size")
    image = Image(original)
    resize = (hook_start + len(hook) + 15) // 16 + mz[5] - 0x20
    install_hooks(image, hook_segment, exports, resize)
    if trainer:
        install_trainer_hooks(image, hook_segment, exports)
    patch_text(image, rows, records, glyphs)
    extra_relocs = [*image.relocations, hook_start + exports["numeric_segment"],
                    hook_start + exports["disk_gui_segment"]]
    for index in range(mz[3]):
        offset, segment = struct.unpack_from("<HH", source, mz[12] + index * 4)
        address = segment * 16 + offset
        if address != 0xB9 and ({address, address + 1} & image.changed):
            raise ValueError(f"patch unexpectedly overwrites relocation {address:05X}")
    original_reloc_end = mz[12] + mz[3] * 4
    reloc_bytes = b"".join(struct.pack("<HH", address % 16, address // 16)
                           for address in extra_relocs)
    if original_reloc_end + len(reloc_bytes) > header_size:
        raise ValueError("MZ header has insufficient room for new relocations")
    header = bytearray(source[:header_size])
    header[original_reloc_end:original_reloc_end + len(reloc_bytes)] = reloc_bytes
    mz[3] += len(extra_relocs)
    image.data.extend(b"\0" * (hook_start - len(image.data)))
    image.data.extend(hook)
    length = header_size + len(image.data)
    mz[1], mz[2] = length % 512, (length + 511) // 512
    struct.pack_into("<14H", header, 0, *mz)
    executable = bytes(header) + image.data
    (output / "CAPPO.EXE").write_bytes(executable)
    (output / "ZHRES.DAT").write_bytes(resource)
    resource_paras = (len(resource) + 16) // 16
    # PSP block plus the seven 0x9C4-paragraph VGA blocks, initial
    # 64,000-byte buffer, audio core, and the larger optional audio driver.
    conventional = (resize + 0x30 + resource_paras + 7 * 0x9C4 + 0xFA0 + 0x753 + 0x154) * 16
    manifest = {
        "artifacts": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                      for name, data in (("CAPPO.EXE", executable), ("ZHRES.DAT", resource),
                                         (hook_path.name, hook))},
        "resource_strings": records,
        "glyphs": "".join(characters),
        "hook_image_offset": hook_start,
        "hook_exports": exports,
        "original_relocations": (original_reloc_end - mz[12]) // 4,
        "added_relocations": len(extra_relocs),
        "cs_ip": f"{mz[11]:04X}:{mz[10]:04X}",
        "ss_sp": f"{mz[7]:04X}:{mz[8]:04X}",
        "minimum_extra_paragraphs": mz[5],
        "resource_paragraphs": resource_paras,
        "estimated_peak_game_conventional_bytes": conventional,
        "patches": sorted(image.patches, key=lambda item: item["image_offset"]),
    }
    (output / "build_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")
    print(f"CAPPO.EXE {length:,} bytes; ZHRES.DAT {len(resource):,} bytes; "
          f"hook {len(hook):,} bytes; {len(characters)} glyphs; "
          f"{conventional:,} estimated DOS game bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trainer", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    default = "build/cappo_trainer" if args.trainer else "build/cappo_zh"
    build(args.output or ROOT / default, trainer=args.trainer)


if __name__ == "__main__":
    main()


