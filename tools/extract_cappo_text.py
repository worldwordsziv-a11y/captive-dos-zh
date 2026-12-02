"""Extract this DOS release's text records and document the text interpreter."""

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from struct import unpack_from

from unlzexe import OUTPUT, ROOT, load_image

CAPPO_DS, INTRO_DS = 0xE4F0, 0x120
A75B, A78F, CONCAT, VECTOR = "A75B", "A78F", "BUFFER_CONCAT", "VECTOR_D31E"

# Half-open image ranges resolved from the renderer's direct references,
# pointer tables and concatenation paths. Each range ends on a record boundary.
CAPPO_RANGES = (
    (0x0F8E8, 0x0F93E, "disk_prompt", A75B),
    (0x14204, 0x1424E, "pause_menu", A75B),
    (0x14254, 0x142E6, "pause_menu", A75B),
    (0x18C1D, 0x18C38, "status_hud", A75B),
    (0x18C38, 0x18CE1, "status_hud", A78F),
    (0x18CE1, 0x18CEE, "status_hud", A75B),
    (0x18CEE, 0x18E9D, "save_load_format", A75B),
    (0x18ECF, 0x18FB5, "disk_status", A75B),
    (0x18FB5, 0x1904F, "implants", A78F),
    (0x1906F, 0x1928D, "shop", A75B),
    (0x1928D, 0x192A9, "mission", A75B),
    (0x192AF, 0x1932A, "mission", A78F),
    (0x1940E, 0x19523, "mission", A75B),
    (0x19BB7, 0x19BE8, "status_hud", A78F),
    (0x1A10A, 0x1A169, "materials", CONCAT),
    (0x1A16B, 0x1A192, "grades", CONCAT),
    (0x1A194, 0x1A1E0, "skills", CONCAT),
    (0x1A1E0, 0x1A24A, "shop_fragments", CONCAT),
    (0x1A24A, 0x1A27B, "save_load_format", CONCAT),
    (0x1A287, 0x1A37B, "locks_and_naming", A75B),
    (0x1A3E5, 0x1A3EA, "locks_and_naming", A75B),
    (0x1A4F2, 0x1A700, "stats_and_ending", A75B),
    (0x1AD36, 0x1AE10, "holamap", A75B),
    (0x1AE10, 0x1AE83, "holamap", VECTOR),
    (0x1AE83, 0x1AE97, "holamap", A75B),
    (0x1AEAB, 0x1AEB6, "holamap", CONCAT),
    (0x1AECC, 0x1AF05, "holamap", CONCAT),
    (0x1AF05, 0x1AF36, "holamap", A75B),
    (0x1AF40, 0x1AF48, "holamap", CONCAT),
)

FORMAT_NOTES = {
    0x18C38: "Percentage template. The two digits are overwritten.",
    0x18C3D: "ARM and AGL templates. Preserve both three-digit write slots.",
    0x18C52: "Power template. Preserve the five-digit and two-digit write slots.",
    0x18C64: "Shot count. Preserve its three-digit write slot.",
    0x18C72: "Piece count. Preserve its five-digit write slot.",
    0x18C8C: "Single fixed-point HUD value. Runtime overwrites its digits.",
    0x18C93: "Standalone HUD marker drawn through A5FE/A606.",
    0x18C95: "Paired fixed-point HUD values. Runtime overwrites both fields.",
    0x18CA7: "Power drain. Preserve the five-digit write slot.",
    0x18CB9: "Five-digit HUD work buffer.",
    0x1906F: "A424 rewrites the skill selector operand at image 0x190AD.",
    0x191E1: "Repair prompt composed entirely from dynamic fragments.",
    0x192AF: "Clipboard message table at image 0x192A9, index 0.",
    0x192DD: "Clipboard message table at image 0x192A9, index 1.",
    0x1930D: "Clipboard message table at image 0x192A9, index 2.",
    0x1A362: "A75B input buffer with 21 character positions, seeded with digits.",
    0x1A3E5: "B772/B776 generate the displayed password into the buffer after its header.",
    0x1A4F2: "Statistics template. Conditional clauses end at the next 9F color byte.",
    0x1A5E3: "Ending template. CC34 overwrites the ten digits of the score at DS:C1DA.",
    0x1AE10: "D31E zoom-dependent heading. Preserve the four mission-number positions.",
    0x1AE25: "D343 calls the vector renderer with this credits line.",
    0x1AE71: "D378 calls the vector renderer with the system title.",
    0x1AE83: "D685 queues via D6C6. D6A4/D6AF overwrite the coordinate fields.",
    0x1AEAB: "Writable lander label. D712/D744 can replace it with LAND or LAND-LEVn.",
    0x1AECC: "D6E2 copies this planet prefix and appends a generated name.",
    0x1AED6: "Moon prefix in the same lander/planet label block.",
    0x1AEDE: "D763 copies this station label into the Holamap text buffer.",
    0x1AEEF: "D740 writes the level digit before the label is copied.",
    0x1AEFA: "D70F supplies the blank-padded lander label.",
    0x1AF40: "D7EE returns exactly seven letters as the station name.",
}

CONTROL_TAGS = {1: "{NOP:01}", 5: "{B}", 6: "{/B}", 10: "{NL}", 13: "{HNL}"}
ARGUMENT_TAGS = {2: "X", 3: "COND", 4: "VAR"}


def read_rendered(data, start, has_header):
    cursor = start + 3 * has_header
    parts = []
    while data[cursor]:
        value = data[cursor]
        cursor += 1
        if value in ARGUMENT_TAGS:
            parts.append(f"{{{ARGUMENT_TAGS[value]}:{data[cursor]:02X}}}")
            cursor += 1
        elif value in CONTROL_TAGS:
            parts.append(CONTROL_TAGS[value])
        elif value >= 0x80:
            parts.append(f"{{C:{value:02X}}}")
        elif 0x20 <= value <= 0x7E:
            parts.append(chr(value))
        else:
            parts.append(f"{{BYTE:{value:02X}}}")
    return cursor + 1, "".join(parts)


def row(exe, offset, raw, annotated, category, path, header=False, notes=(),
        reason=None, terminator="00"):
    ds = CAPPO_DS if exe == "CAPPO.EXE" else INTRO_DS
    return {
        "id": f"{Path(exe).stem.lower()}_{offset:05x}",
        "exe": exe,
        "image_offset": f"0x{offset:05X}",
        "ds_offset": f"0x{offset - ds:04X}",
        "raw_hex": raw.hex(" ").upper(),
        "byte_len": len(raw),
        "terminator": terminator,
        "has_header_3b": header,
        "render_path": path,
        "category": category,
        "en_annotated": annotated,
        "do_not_translate": reason is not None,
        "do_not_translate_reason": reason,
        "notes": " ".join(notes),
    }


def pointer_notes(data):
    notes = defaultdict(list)
    tables = (
        (0x1424E, 3, "mouse speed at A217"),
        (0x17F7B, 6, "HUD field descriptors at 899C", 8),
        (0x18E9D, 25, "disk status at A0AC"),
        (0x1904F, 16, "implant labels at 89B9"),
        (0x192A9, 3, "clipboard messages at 89D1"),
        (0x19400, 7, "mission outcomes at CDC1"),
        (0x1A27B, 6, "lock and naming outcomes"),
        (0x1A4C0, 25, "A955 string expansion", 2, 0x14),
    )
    for start, count, label, *layout in tables:
        stride = layout[0] if layout else 2
        first_index = layout[1] if len(layout) == 2 else 0
        for index in range(count):
            address = start + index * stride
            target = CAPPO_DS + unpack_from("<H", data, address)[0]
            notes[target].append(f"{label} index 0x{first_index + index:02X}, pointer at 0x{address:05X}.")
    return notes


def direct_references(data, entries):
    """Add immediate SI loads adjacent to a verified near call or tail jump."""
    targets = {0xA75B, 0xA78F, 0xA79B, 0xD31E, 0xD6C6, 0xB4CF, 0xA955}
    for match in re.finditer(rb"\xBE(..)[\xE8\xE9](..)", data[:CAPPO_DS], re.DOTALL):
        target = (match.end() + int.from_bytes(match[2], "little", signed=True)) & 0xFFFF
        offset = CAPPO_DS + int.from_bytes(match[1], "little")
        if target in targets and offset in entries:
            entries[offset]["notes"] += f" SI loaded at 0x{match.start():04X} for 0x{target:04X}."


def extract_cappo(data):
    entries = {}
    refs = pointer_notes(data)

    def add(offset, end, annotated, category, path, header=False, reason=None,
            extra="", terminator="00"):
        if offset in entries:
            raise ValueError(f"Duplicate CAPPO text record at {offset:#x}")
        notes = [*refs[offset]]
        if offset in FORMAT_NOTES:
            notes.append(FORMAT_NOTES[offset])
        if extra:
            notes.append(extra)
        if header:
            color, x, y = data[offset:offset + 3]
            notes.append(f"A75B header [color, x, y] = [{color:02X}, {x:02X}, {y:02X}].")
        entries[offset] = row("CAPPO.EXE", offset, data[offset:end], annotated,
                              category, path, header, notes, reason, terminator)

    for start, stop, category, path in CAPPO_RANGES:
        offset = start
        index = 0
        while offset < stop:
            end, annotated = read_rendered(data, offset, path == A75B)
            reason = None
            extra = ""
            if 0x19BB7 <= offset < 0x19BE1 or offset in {
                0x18C38, 0x18C3D, 0x18C52, 0x18C64, 0x18C72, 0x18C8C,
                0x18C95, 0x18CA7, 0x18CB9, 0x1A362, 0x1A3E5, 0x1A5E3,
                0x1AE10, 0x1AE83, 0x1AEAB, 0x1AEEF, 0x1AEFA, 0x1AF40,
            }:
                reason = "Runtime format template with overwritten fixed positions."
            if offset == 0x18C93:
                reason = "Single HUD glyph used as a marker."
            if offset == 0x19BE1:
                extra = "C178 displays the AG-SCAN label in the implants interface."
            if category in {"materials", "grades"}:
                extra = f"B4CF index {index} in DS:{start - CAPPO_DS:04X}."
            add(offset, end, annotated, category, path, path == A75B, reason, extra)
            offset = end
            index += 1
        if offset != stop:
            raise ValueError(f"{category}: record ends at {offset:#x}, expected {stop:#x}")

    # A955 code 23 deliberately points four bytes into the code 22 fragment.
    end, annotated = read_rendered(data, 0x1A217, False)
    add(0x1A217, end, annotated, "shop_fragments", CONCAT,
        extra="Shares storage with AND ACCEPT OFFER at 0x1A213. Update both pointers if moved.")

    offset = 0x19DA0
    for index in range(256):
        if not data[offset]:
            break
        end, annotated = read_rendered(data, offset, False)
        if offset < 0x19E12:
            category = "body_and_items"
        elif offset < 0x19F22:
            category = "weapons"
        elif offset < 0x19FD5:
            category = "weapon_models"
        else:
            category = "ammo_and_misc"
        reason = None
        if category == "weapon_models":
            reason = "Model designator built from the slot fragment and a fixed model identifier."
        elif annotated == "{NOP:01}":
            reason = "Empty item slot represented by the renderer's no-op byte."
        extra = (f"B4B4 item index {index}. Flag {data[offset - 1]:02X} at "
                 f"0x{offset - 1:05X}. The renderer receives the label after the flag.")
        add(offset, end, annotated, category, CONCAT, reason=reason, extra=extra)
        offset = end + 1
    if offset != 0x1A108:
        raise ValueError("Unexpected end of B4B4 item labels")

    fixed = (
        (0x1A37C, 0x1A3B0, "keyboard_layout", "Fixed keyboard rows and key-control bytes.",
         "B762/B7E3 index this layout by position."),
        (0x1A3FF, 0x1A4BF, "procedural_password", "Password-generation syllables.",
         "B772/B776 choose four-byte cells. Preserve padding and offsets."),
        (0x1AF48, 0x1AFC8, "procedural_names", "Procedural planet and moon name fragments.",
         "D781/D7F6 choose two-byte cells in four 32-byte tables."),
    )
    for start, end, category, reason, extra in fixed:
        annotated = "".join(chr(b) if 32 <= b <= 126 else f"{{BYTE:{b:02X}}}"
                            for b in data[start:end])
        add(start, end, annotated, category, CONCAT, reason=reason, extra=extra,
            terminator=None)

    name_pattern = rb"(?:CAPICS\\|SOUND\\)?[A-Z0-9_]+\.(?:EXE|CTV|DAT|MID|BIN|PL5|SAV)\x00"
    for match in re.finditer(name_pattern, data[CAPPO_DS:]):
        offset = CAPPO_DS + match.start()
        end = CAPPO_DS + match.end()
        name = match[0][:-1].decode("ascii")
        add(offset, end, name, "technical_filenames", CONCAT,
            reason="DOS file name used by game I/O.")

    direct_references(data, entries)
    return [entries[offset] for offset in sorted(entries)]


def extract_intro(data):
    entries = []
    for ds_offset, call in zip((0x02, 0x43, 0xB2, 0x114, 0x16D),
                               (0x36, 0x56, 0x76, 0xA5, 0xD2)):
        offset = INTRO_DS + ds_offset
        end = data.index(0xFF, offset)
        cursor = offset
        parts = []
        while cursor < end:
            value = data[cursor]
            if value == 0xFC:
                x, y = data[cursor + 1:cursor + 3]
                if parts:
                    parts.append("{NL}")
                parts.append(f"{{X:{x:02X}}}{{Y:{y:02X}}}")
                cursor += 3
            else:
                parts.append(chr(value))
                cursor += 1
        entries.append(row("INTRO.EXE", offset, data[offset:end + 1], "".join(parts),
                           "intro_setup", "INTRO_TEXT", terminator="FF",
                           notes=(f"Call 0x{call:04X} to INTRO:00DA. FC x y sets the BIOS cursor.",
                                  "Keep the original digit hotkeys and FF page terminator.")))
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executables", type=Path, default=OUTPUT)
    parser.add_argument("--output", type=Path, default=ROOT / "translation" / "strings_extracted.json")
    args = parser.parse_args()
    cappo = load_image(args.executables / "CAPPO.EXE")
    intro = load_image(args.executables / "INTRO.EXE")
    entries = extract_cappo(cappo) + extract_intro(intro)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Text: {len(entries)} records")
    for category, count in sorted(Counter(entry["category"] for entry in entries).items()):
        print(f"  {category}: {count}")
    for entry in entries:
        if entry["byte_len"] < 4:
            print(f"  Short: {entry['id']} ({entry['byte_len']} bytes) {entry['en_annotated']!r}")
    protected = Counter(entry["do_not_translate_reason"] for entry in entries
                        if entry["do_not_translate"])
    print(f"  Protected: {sum(protected.values())} records")
    for reason, count in sorted(protected.items()):
        print(f"    {count:2d}  {reason}")


if __name__ == "__main__":
    main()
