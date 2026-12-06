"""Render Stage 4 fixture scenes directly from the built EXE and resource pack."""

import argparse
import json
from pathlib import Path
import struct
import sys

from PIL import Image

from build_cappo_zh import DS, EXPORTS, FONT, HEADER, MAGIC, NASM, ROOT, atlas, redirect
from build_cappo_zh import MENU_BLIT_Y_OFFSET, MENU_CATEGORIES
from validate_translation import PANEL_HEIGHT, PANEL_WIDTH, SLOT_ROWS, read_json

PALETTE = {
    14: (221, 91, 75), 17: (238, 211, 135), 18: (200, 188, 145),
    19: (145, 178, 185), 24: (126, 201, 137), 25: (239, 236, 197),
    26: (128, 189, 227), 29: (235, 156, 110), 31: (250, 246, 230),
}
SCENES = {
    "pause": ["14221", "14204", "14274", "1423c", "1425e", "1428a", "142d5"],
    "shop": ["190e1"],
    "save": ["18d4c", "18ecf"],
    "load": ["18cee", "18ecf"],
    "format_drive": ["18da4"],
    "format_confirm": ["18dea"],
    "skills": ["1a4f2"],
    "ending": ["1a5e3"],
    "holamap": ["1ae10", "1ae83", "1ae71", "1ae25"],
}
VECTOR_POSITIONS = {"1ae10": (40, 13, 17), "1ae25": (4, 42, 24), "1ae71": (4, 86, 24)}


class Renderer:
    def __init__(self, exe, resource, manifest):
        self.exe = exe
        self.resource = resource
        self.ids = manifest["resource_strings"]
        magic, version, self.count, self.glyphs, self.table, self.bitmaps = HEADER.unpack_from(resource)
        assert (magic, version, self.table) == (MAGIC, 1, HEADER.size)
        assert self.bitmaps + self.glyphs * 20 == len(resource)
        self.pointers = struct.unpack_from(f"<{self.count}H", resource, self.table)
        assert list(self.pointers) == sorted(set(self.pointers))
        assert self.pointers[0] == self.table + self.count * 2
        assert self.pointers[-1] < self.bitmaps
        self.reset()

    def reset(self):
        self.image = Image.new("RGB", (PANEL_WIDTH, PANEL_HEIGHT), (15, 21, 29))
        self.bold = False
        self.cjk = False
        self.shadow = True
        self.extents = []
        self.compact = False

    def pixels(self, masks, width, top):
        color = PALETTE.get(self.color & 31, (175, 175, 175))
        for row, bits in enumerate(masks, self.y + top):
            for column in range(width):
                x = self.x + column
                bit = 0x8000 >> column
                if bits & bit and 0 <= x < PANEL_WIDTH and 0 <= row < PANEL_HEIGHT:
                    self.image.putpixel((x, row), color)
                    if self.shadow and x + 1 < PANEL_WIDTH and not bits & (bit >> 1):
                        self.image.putpixel((x + 1, row), (0, 0, 0))

    def start(self, x, y, color):
        self.x0 = self.x = x
        self.y = y
        self.color = color
        self.cjk = False

    def ascii_glyph(self, code, external):
        if code == 32:
            self.x += 4
            return
        offset = DS + 0xC238 + 8 * (code if code <= 0x3F else code & 0x3F)
        width, *rows = self.exe[offset:offset + 6]
        if self.bold:
            rows = [mask | (mask >> 1) for mask in rows]
        self.pixels((mask << 8 for mask in rows), 8, 3 if self.cjk or external else 0)
        self.x += width + self.bold

    def variable(self, selector, depth):
        if selector >= 0x14:
            pointer, = struct.unpack_from("<H", self.exe, DS + 0xBFD0 + (selector - 0x14) * 2)
            self.stream(self.exe, DS + pointer, depth)
        else:
            self.x += 1
            data = b"99999/99999" if 0x10 <= selector <= 0x13 else (
                b"99999" if selector in (0x0C, 0x0E, 0x0F) else b"999")
            self.stream(b"\x99" + data + b"\0", 0, depth)

    def stream(self, buffer, cursor, depth=0):
        if depth == 8:
            return
        external = buffer is self.resource
        while op := buffer[cursor]:
            cursor += 1
            if op >= 0x80:
                self.color = op
            elif op >= 0x20:
                self.ascii_glyph(op, external)
            elif op >= 0x10:
                glyph = (op - 0x10) * 223 + buffer[cursor] - 0x20
                assert 0 <= glyph < self.glyphs
                cursor += 1
                self.cjk = True
                masks = struct.unpack_from(">10H", self.resource, self.bitmaps + glyph * 20)
                if self.compact:
                    masks = (*masks[:5], masks[5] | masks[6], *masks[7:])
                self.pixels(masks, 10, 0)
                self.x += 10
            elif op == 0x0E:
                pass  # The disk-status fixture represents a slot list.
            elif op == 0x0F:
                lo, hi = buffer[cursor:cursor + 2]
                cursor += 2
                assert lo and hi
                index = (hi - 1) * 255 + lo - 1
                self.stream(self.resource, self.pointers[index], depth + 1)
            elif op in (7, 10, 13):
                self.extents.append(self.x)
                if op == 7:
                    self.y = buffer[cursor] + self.y_offset
                    cursor += 1
                else:
                    self.y += 3 if op == 13 else (11 if self.cjk else 6)
                self.x = self.x0
                self.cjk = False
            elif op in (2, 3, 4):
                operand = buffer[cursor]
                cursor += 1
                if op == 2:
                    self.x = operand
                elif op == 4:
                    self.variable(operand, depth + 1)
                # Fixture character has all conditional skills enabled.
            elif op == 8:
                self.variable(0x1C, depth + 1)
            elif op == 9:
                for digit in (b"3" if self.fixture == "18dea" else b"0001"):
                    self.ascii_glyph(digit, external)
            elif op in (5, 6, 11, 12):
                self.bold = op in (5, 11)
            else:
                assert op == 1
        self.extents.append(self.x)

    def record(self, row):
        key = row["id"][6:]
        self.fixture = key
        self.compact = 0x190E1 <= int(key, 16) <= 0x1926B
        self.y_offset = MENU_BLIT_Y_OFFSET if row["category"] in MENU_CATEGORIES else 0
        if key in VECTOR_POSITIONS:
            x, y, color = VECTOR_POSITIONS[key]
            self.start(x, y, color)
            self.stream(self.resource, self.pointers[self.ids[row["id"]]])
        else:
            offset = int(row["image_offset"], 16)
            color, x, y = self.exe[offset:offset + 3]
            self.start(x + 1, y + self.y_offset, color)
            self.stream(self.exe, offset + 3)


def verify(output):
    manifest = json.loads((output / "build_manifest.json").read_text(encoding="utf-8"))
    exe = (output / "CAPPO.EXE").read_bytes()
    orig = (ROOT / "build/orig_unpacked/CAPPO.EXE").read_bytes()
    header = struct.unpack_from("<14H", exe)
    original_header = struct.unpack_from("<14H", orig)
    assert header[7:12] == original_header[7:12]
    assert len(exe) == (header[2] - 1) * 512 + (header[1] or 512)
    assert header[3] == 172 + manifest["added_relocations"]
    assert exe[header[12]:header[12] + 4 * 172] == orig[header[12]:header[12] + 4 * 172]
    exe = exe[header[4] * 16:]
    resource = (output / "ZHRES.DAT").read_bytes()
    rows = {row["id"][6:]: row for row in read_json(ROOT / "translation/strings_zh.json")}
    renderer = Renderer(exe, resource, manifest)
    assert resource[renderer.bitmaps:] == atlas(FONT.read_text(encoding="utf-8"), manifest["glyphs"])
    for row in rows.values():
        if row["patch_mode"] == "redirect":
            prefix = 3 * row["has_header_3b"]
            offset = int(row["image_offset"], 16) + prefix
            pad_len = 4 if row["id"] in {"cappo_14274", "cappo_1a213", "cappo_1a217"} else len(bytes.fromhex(row["raw_hex"])) - prefix
            assert exe[offset:offset + pad_len] == redirect(renderer.ids[row["id"]], pad_len)
    assert redirect(0) == b"\x0f\x01\x01\0"
    assert redirect(254) == b"\x0f\xff\x01\0"
    assert redirect(255) == b"\x0f\x01\x02\0"
    assert exe[0xD742:0xD744] == b"\x06\xca"
    for scene, records in SCENES.items():
        renderer.reset()
        for record in records:
            renderer.record(rows[record])
        assert max(renderer.extents) <= PANEL_WIDTH, (scene, renderer.extents)
        size = (PANEL_WIDTH * 4, PANEL_HEIGHT * 4)
        renderer.image.resize(size, Image.Resampling.NEAREST).save(output / f"sim_{scene}.png")
    print(f"Verified the resource atlas, redirect bytes, fixed landing operand and MZ relocations. "
          f"Rendered {len(SCENES)} fixture scenes in {output}.")


def verify_machine_code(output):
    """Execute the patched real-mode routines, including exact hitbox edges."""
    local_unicorn = NASM.parent.parent / "Unicorn"
    if local_unicorn.is_dir():
        sys.path.insert(0, str(local_unicorn))
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_16
    from unicorn import x86_const as reg

    manifest = json.loads((output / "build_manifest.json").read_text(encoding="utf-8"))
    exe = (output / "CAPPO.EXE").read_bytes()
    mz = struct.unpack_from("<14H", exe)
    image = bytearray(exe[mz[4] * 16:])
    game_cs, stack, resource_seg, full_seg = 0x900, 0x6000, 0x8000, 0x9000
    game_ds = game_cs + DS // 16
    hook = manifest["hook_image_offset"]
    hook_cs = game_cs + hook // 16
    for index in range(mz[3]):
        offset, segment = struct.unpack_from("<HH", exe, mz[12] + index * 4)
        address = segment * 16 + offset
        value, = struct.unpack_from("<H", image, address)
        struct.pack_into("<H", image, address, value + game_cs)
    # The two runtime words follow the exported entry-point directory.
    struct.pack_into("<HH", image, hook + 2 * len(EXPORTS), game_cs, resource_seg)
    struct.pack_into("<H", image, 0x88, full_seg)

    machine = Uc(UC_ARCH_X86, UC_MODE_16)
    machine.mem_map(0, 0x100000)
    machine.mem_write(game_cs * 16, bytes(image))
    resource = (output / "ZHRES.DAT").read_bytes()
    machine.mem_write(resource_seg * 16, resource)

    def call(entry, far=False, **registers):
        cs = hook_cs if far else game_cs
        ret = struct.pack("<HH", 0x7000, game_cs) if far else struct.pack("<H", 0x7000)
        sp = 0x1000 - len(ret)
        machine.mem_write(stack * 16 + sp, ret)
        state = dict(CS=cs, DS=game_ds, SS=stack, SP=sp, ES=0,
                     AX=0, BX=0, CX=0, DX=0, SI=0, DI=0, BP=0, EFLAGS=2)
        state.update(registers)
        for name, value in state.items():
            machine.reg_write(getattr(reg, f"UC_X86_REG_{name}"), value)
        machine.emu_start(cs * 16 + entry, game_cs * 16 + 0x7000, count=400_000)
        assert machine.reg_read(reg.UC_X86_REG_SP) == 0x1000
        assert machine.reg_read(reg.UC_X86_REG_IP) == 0x7000
        return tuple(machine.reg_read(getattr(reg, f"UC_X86_REG_{name}"))
                     for name in ("AX", "BX", "CX", "DX", "DI", "EFLAGS"))

    def gate(name, **registers):
        return call(manifest["hook_exports"][name], far=True, **registers)

    def write_word(offset, value):
        machine.mem_write(game_ds * 16 + offset, struct.pack("<H", value))

    def read_word(offset):
        return struct.unpack("<H", machine.mem_read(game_ds * 16 + offset, 2))[0]

    def in_grid(y, start, pitch, count, height=10):
        if y < start:
            return None
        row, within = divmod(y - start, pitch)
        return row if row < count and within < height else None

    for y in range(200):
        _, bx, _, _, _, flags = gate("shop_home", DX=y)
        row = in_grid(y, 113, 10, 4)
        assert bx == (0 if row is None else row + 1)
        assert bool(flags & 0x40) == (row is None)
        _, _, _, dx, _, flags = gate("skills_row", DX=y)
        row = in_grid(y, 64, 11, 5)
        assert bool(flags & 1) == (row is None)
        assert row is None or dx & 255 == row
        *_, flags = gate("skill_confirm", DX=y)
        assert bool(flags & 1) == (not (81 <= y < 91 or 94 <= y < 104))
        assert flags & 1 or bool(flags & 0x40) == (81 <= y < 91)
        *_, flags = gate("skip_row", DX=y)
        assert flags & 1
        if 84 <= y < 138:
            assert gate("list_row", DX=y)[1] == (y - 84) // 9
        if 84 <= y < 134:
            assert gate("material_row", DX=y, CX=104)[1] == (y - 84) // 10
        if 84 <= y < 124:
            assert gate("grade_row", DX=y, CX=104)[1] == (y - 84) // 10
    for state, start in ((0, 86), (1, 84), (5, 84), (6, 84)):
        machine.mem_write(game_ds * 16 + 0x8D05, struct.pack("<H", state))
        assert gate("shop_gate", DX=start - 1)[-1] & 1
        assert not gate("shop_gate", DX=start)[-1] & 1
    machine.mem_write(game_ds * 16 + 0x8D41, b"\x01\x00")
    for y in (137, 138, 146, 147, 148):
        assert bool(gate("skip_row", DX=y)[-1] & 1) == (not 138 <= y < 147)

    for y in range(112, 157):
        write_word(0x8D05, 0)
        call(0xAA30, CX=104, DX=0x100 | y)
        row = in_grid(y, 113, 10, 4)
        assert read_word(0x8D05) == (0 if row is None else row + 1), y
    for state in (1, 2, 3, 4, 5, 6, 7):
        for y in (147, 156):
            write_word(0x8D05, state)
            call(0xAA30, CX=104, DX=0x100 | y)
            assert read_word(0x8D05) == int(state >= 5), (state, y)

    # Enter through A75B to exercise nested selectors and remember the dialog.
    for page in (0xA7FE, 0xA85C, 0xA8B4, 0xA8FA, 0xA931, 0xA971):
        call(0xA75B, SI=page)
        for y in range(200):
            for x in (33, 34, 102, 103, 104, 105, 173, 174):
                _, _, cx, dx, _, flags = gate("disk_click", SI=1234, CX=x, DX=0x100 + y)
                if page in (0xA7FE, 0xA85C):
                    row = in_grid(y, 52 + SLOT_ROWS[0], 11, len(SLOT_ROWS))
                    if not (34 <= x <= 102 or 105 <= x <= 173):
                        row = None
                    if page == 0xA85C and 142 <= y < 152:
                        row = 5
                    if 154 <= y < 165 and 105 <= x <= 173:
                        row = 6
                elif page == 0xA8B4:
                    row = next((index for index, start in enumerate((93, 104))
                                if start <= y < start + 10), None)
                    if not (34 <= x <= 102 or 105 <= x <= 173):
                        row = None
                    if 116 <= y < 127:
                        row = 2
                else:
                    row = 0 if 93 <= y < 103 else 2 if 107 <= y < 117 else None
                assert bool(flags & 1) == (row is None), (page, y)
                if row is not None:
                    assert (dx, cx & 255) == (0x100 + row, int(x >= 104)), (page, x, y)

    # Exercise A78F with color zero and both default line pitches.
    test_stream = b"\x10\x20\x0a\x10\x20\x00"
    machine.mem_write(game_ds * 16, test_stream)
    full = full_seg * 16
    machine.mem_write(full, b"\x02" * 64000)
    call(0xA78F, SI=0, AX=2, BX=0, CX=0)
    glyph_offset = HEADER.unpack_from(resource)[-1]
    glyph = struct.unpack_from(">10H", resource, glyph_offset)
    for row in range(22):
        actual = bytes(machine.mem_read(full + row * 320 + 3, 10))
        bits = glyph[row % 11] if row % 11 < 10 else 0
        assert actual == bytes(2 | bool(bits & (0x8000 >> bit)) for bit in range(10))
    machine.mem_write(game_ds * 16, bytes((0, 2, 3)) + test_stream)
    machine.mem_write(full, b"\x02" * 64000)
    call(0xA75B, SI=0)
    for row, bits in enumerate(glyph, 3):
        assert bytes(machine.mem_read(full + row * 320 + 3, 10)) == bytes(
            2 | bool(bits & (0x8000 >> bit)) for bit in range(10))

    # Use the same coordinates and entry points as the inspect dispatcher.
    panel = (game_cs + 0x1BBA) * 16
    for entry, table_y, expected in ((0xA762, 0x9AB1, range(11, 19)),
                                     (0xA7B7, 0x9AA1, range(11, 19)),
                                     (0xA774, 0x9AA9, range(11, 19)),
                                     (0xA74D, 0x9A99, range(19, 27))):
        y, = struct.unpack_from("<H", image, DS + table_y)
        machine.mem_write(panel, b"\x04" * (160 * 28))
        call(0xA78F, SI=entry, AX=29, BX=1, CX=y)
        left = 30 if entry != 0xA774 else 45
        ink = [row for row in range(28) if 0x13 in machine.mem_read(panel + row * 160 + left, 25)]
        assert ink == list(expected), (entry, ink)
    machine.mem_write(panel, b"\x04" * (160 * 28))
    jam_y, = struct.unpack_from("<H", image, 0x60ED)
    call(0xA78F, SI=0xA793, AX=29, BX=0x8E, CX=jam_y)
    assert [row for row in range(28) if 0x18 in machine.mem_read(panel + row * 160 + 30, 30)] == list(range(19, 27))

    def draw_label(entry, x, top, bottom, ink):
        call(0xA75B, SI=entry)
        return {(col, row) for row in range(top, bottom) for col in x
                if machine.mem_read(panel + row * 160 + col, 1)[0] == ink}

    machine.mem_write(game_ds * 16 + 0x8D03, b"\x01\x00")
    machine.mem_write(panel, b"\x04" * (160 * 115))
    labels = draw_label(0xAC90, range(144), 0, 115, 0x13)
    assert {y for _, y in labels} == set(range(21, 29))
    left = {(x, y) for x, y in labels if x < 40}
    right = labels - left
    assert left and right
    assert all(7 <= x < 27 for x, _ in left)
    assert all(119 <= x < 139 for x, _ in right)
    machine.mem_write(game_ds * 16 + 0x8D0B, struct.pack("<H", 65500))
    machine.mem_write(panel, b"\x04" * (160 * 115))
    assert draw_label(0xAC90, range(144), 0, 115, 0x13) == right
    main_menu = draw_label(0xAD51, range(144), 90, 112, 0x13)
    farewell = draw_label(0xAC7A, range(144), 90, 115, 0x11)
    assert {y for _, y in main_menu} == set(range(93, 101))
    assert {y for _, y in farewell} == set(range(103, 111))
    print("Executed the patched real-mode renderer, nested selectors and menu hitbox boundaries.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/cappo_zh")
    parser.add_argument("--machine-code", action="store_true", help="also run the patch under Unicorn")
    args = parser.parse_args()
    verify(args.output)
    if args.machine_code:
        verify_machine_code(args.output)


if __name__ == "__main__":
    main()
