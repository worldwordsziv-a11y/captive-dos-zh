"""Validate the Stage 3 catalogs against the unpacked DOS executable and BDF."""

import argparse
from collections import Counter
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import re
import sys

from unlzexe import load_image


ROOT = Path(__file__).resolve().parents[1]
DS = 0xE4F0
PANEL_WIDTH = 144
PANEL_HEIGHT = 114
PANEL_TEXT_RIGHT = PANEL_WIDTH - 2  # Exclusive edge before the right frame.
SLOT_ROWS = (35, 46, 57, 68, 79)
TOKEN = re.compile(r"\{(?:(/?B|H?NL)|(C|X|Y|COND|VAR|NOP|BYTE):([0-9A-F]{2}))\}|[^{}\x00-\x1F\x7F]")
BYTES = {"B": 5, "/B": 6, "NL": 10, "HNL": 13, "X": 2, "COND": 3, "VAR": 4}
SELECTOR_START = 0xBFD0
FIXED = {
    "18c3d": ((0xA753, 0xA753, b"999", 0x60C4), (0xA75E, 0xA75E, b"999", 0x60D1)),
    "18c52": ((0xA769, 0xA769, b"99999", 0x60AA), (0xA770, 0xA770, b"99", 0x60B5)),
    "18c64": ((0xA776, 0xA776, b"999", 0x6101),),
    "18c72": ((0xA784, 0xA784, b"99999", 0x610C),),
    "18ca7": ((0xA7C5, 0xA7C5, b"999", 0x60DE),),
    "1a5e3": ((0xC1DA, 0xC1DA, b"0000000000", 0xCC35),),
    "1ae83": ((0xC99C, 0xC99C, b"150N", 0xD69D), (0xC9A1, 0xC9A1, b"150W", 0xD6A8)),
    "1aeab": ((0xC9BB, 0xC9BB, b"\x91", 0xD6B4),),
    "1aeef": ((0xCA08, 0xCA06, b"0", 0xD742),),
    "1aefa": (),
    "1af40": (),
}
FIXED_BYTES = {
    "18c3d": ((0, 1), (5, 6), (9, 12), (16, 17)),
    "18c52": ((0, 1), (12, 14), (16, 17)),
    "18c64": ((0, 6),),
    "18c72": ((0, 8),),
    "18ca7": ((0, 1), (13, 14)),
    "1ae83": ((13, 14), (18, 20)),
}
VERBATIM = {"1a172", "1a176", "1a17b", "1a17f", "1a182", "1a186", "1a275"}
PANEL_CALL_X = {"18c3d": 0x1D, "18c52": 0x1D, "18c64": 0x1D, "18c72": 0x1D,
                "18ca7": 0x1D, "18c83": 0x1D, "18c95": 0x44}
# Screen Y intervals for interactive text, indexed by rendered line.
# The Stage 4 dispatcher will use the same intervals described in the glossary.
HITS = {
    "14204": {0: (73, 84)}, "14212": {0: (73, 84)},
    "14274": {0: (84, 97)}, "1423c": {0: (104, 116)}, "14254": {0: (104, 116)},
    "1425e": {0: (104, 116)}, "1426a": {0: (104, 116)},
    "1428a": {0: (121, 136)}, "142d5": {0: (156, 167)},
    "190b1": {1: (92, 107)}, "190d2": {0: (78, 92), 1: (92, 107)},
    "190e1": {i: (y, y + 10) for i, y in enumerate((113, 123, 133, 143), 2)},
    "19159": {0: (138, 147)}, "19237": {0: (138, 147)}, "19241": {0: (147, 157)},
    "1916a": {0: (157, 166)},
    "18cee": {i: (52 + y, 52 + y + (11 if y == 102 else 10))
              for i, y in enumerate((*SLOT_ROWS, 102), 1)},
    "18d4c": {i: (52 + y, 52 + y + (11 if y == 102 else 10))
              for i, y in enumerate((*SLOT_ROWS, 90, 102), 1)},
    "18da4": {2: (93, 103), 3: (104, 114), 4: (116, 127)},
    "18dea": {2: (93, 103), 3: (107, 117)}, "18e21": {2: (93, 103), 3: (107, 117)},
    "18e61": {2: (93, 103), 3: (107, 117)},
    "1a4f2": {i: (y, y + 10) for i, y in enumerate((64, 75, 86, 97, 108), 1)},
    "1a5e3": {8: (140, 150), 9: (150, 160)},
}
ANM_CUES = {
    "TEST0.ANM": [0], "TEST2.ANM": [3], "TEST4.ANM": [0], "TEST7.ANM": [0],
    "TEST11.ANM": [0], "TEST12.ANM": [0, 1], "TEST15.ANM": [0, 0, 0, 0, 0],
}
PL5_LABELS = {
    "GAMESCRN.PL5": {"title_edition", "subtitle_design", "pc_conversion_qa",
                     "intro_art", "copyright"},
    "ICONS.PL5": {"save", "orbit", "land", "life", "power"},
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def tokens(value):
    cursor = 0
    while cursor < len(value):
        match = TOKEN.match(value, cursor)
        if match is None:
            raise ValueError(f"invalid text or tag at {value[cursor:cursor + 20]!r}")
        literal, family, operand = match.groups()
        if family:
            yield family, int(operand, 16)
        elif literal:
            yield literal, None
        else:
            yield "text", match[0]
        cursor = match.end()


def parse(value, mode):
    result = list(tokens(value))
    bold = conditional = False
    for kind, operand in result:
        if mode == "intro_vga" and kind not in {"X", "Y", "NL", "text"}:
            raise ValueError(f"{kind} is not an INTRO control")
        if mode == "media" and kind not in {"NL", "text"}:
            raise ValueError(f"{kind} is not a media control")
        if (kind == "BYTE" and mode != "skip") or (kind == "Y" and mode != "intro_vga"):
            raise ValueError(f"{kind} is not valid on this render path")
        if (kind == "NOP" and operand != 1) or (kind == "C" and operand < 0x80):
            raise ValueError(f"invalid {kind} operand {operand:02X}")
        if (kind == "VAR" and operand > 0x2C) or (kind == "COND" and operand > 8 and operand != 0xFF):
            raise ValueError(f"invalid {kind} selector {operand:02X}")
        if kind == "B":
            if bold:
                raise ValueError("nested bold onset")
            bold = True
        elif kind == "/B":
            if not bold:
                raise ValueError("bold end without onset")
            bold = False
        elif kind == "COND":
            if conditional or bold:
                raise ValueError("nested condition or condition crossing bold")
            conditional = True
        elif kind == "C" and operand == 0x9F:
            if conditional and bold:
                raise ValueError("conditional leaves bold on one branch")
            conditional = False
        elif conditional and kind in {"NL", "HNL"}:
            raise ValueError("conditional crosses line break")
    if bold or conditional:
        raise ValueError("unterminated bold or condition")
    return result


def selectors(parts, kind):
    return Counter(operand for name, operand in parts if name == kind)


def check_conditional_bytes(parts, glyphs):
    clause = None
    for part in parts:
        if part[0] == "COND":
            clause = []
        elif clause is not None:
            if part == ("C", 0x9F):
                if 0x9F in packed(clause, b"", glyphs):
                    raise ValueError("conditional skip encounters a byte of 9F before the color boundary")
                clause = None
            else:
                clause.append(part)


def packed(parts, header, glyphs):
    result = bytearray(header)
    for kind, value in parts:
        if kind == "text":
            result.extend(glyphs[value] if ord(value) > 127 else value.encode("ascii"))
        elif kind in {"C", "NOP", "BYTE"}:
            result.append(value)
        else:
            result.append(BYTES[kind])
            if value is not None:
                result.append(value)
    return bytes(result) + b"\0"


def validate_fixed(key, row, parts, image, glyphs):
    offset = int(row["image_offset"], 16)
    ds_offset = offset - DS
    raw = bytes.fromhex(row["raw_hex"])
    output = packed(parts, raw[:3] if row["has_header_3b"] else b"", glyphs)
    if image[offset:offset + len(raw)] != raw:
        raise ValueError("fixed template source does not match CAPPO")
    if len(output) > len(raw):
        raise ValueError(f"encoded template is {len(output)} bytes in a {len(raw)}-byte slot")
    for source, target, field, operand in FIXED[key]:
        size = len(field)
        source_index, target_index = source - ds_offset, target - ds_offset
        if (int.from_bytes(image[operand:operand + 2], "little") != source
                or raw[source_index:source_index + size] != field
                or output[target_index:target_index + size] != field):
            raise ValueError(f"field {field!r} has moved or changed at DS:{target:04X}")
    for start, end in FIXED_BYTES.get(key, ()):
        if output[start:end] != raw[start:end]:
            raise ValueError(f"fixed controls changed at record bytes {start}:{end}")
    if key in {"1ae83", "1aeab", "1aeef", "1aefa", "1af40"} and len(output) != len(raw):
        raise ValueError("Holamap copy or adjacent suffix requires the original byte length")
    if key == "1af40" and image[0xD7EE:0xD7F4] != bytes.fromhex("BE 50 CA B8 07 00"):
        raise ValueError("station name pointer or seven-byte count changed")


def ascii_width(image, ch, bold):
    if ch == " ":
        return 4
    index = ord(ch) if ord(ch) <= 0x3F else ord(ch) & 0x3F
    return image[0x1A728 + 8 * index] + bold


def expand(parts, fragments, enabled, skill=None, stack=()):
    hidden = False
    for kind, value in parts:
        if kind == "COND":
            hidden = value not in enabled
        elif kind == "C" and value == 0x9F:
            hidden = False
            yield kind, value
        elif not hidden:
            if kind == "VAR" and value >= 0x14:
                selector = skill if skill is not None and value == 0x14 else value
                if selector in stack:
                    raise ValueError(f"recursive VAR:{selector:02X}")
                yield from expand(fragments[selector], fragments, enabled, stack=(*stack, selector))
            else:
                yield kind, value


@dataclass
class Line:
    y: int
    right: int = 0
    height: int = 0


def measure(parts, image, x, y, mode, line_y=None, *, compact=False):
    intro = mode == "intro_vga"
    start = x + (mode in {"redirect", "inplace_fixed", "skip"})
    pen = start
    lines = [Line(line_y[0] if line_y else y)]
    bold = False
    for kind, value in parts:
        line = lines[-1]
        if kind == "X":
            pen = value * 8 if intro else value
        elif kind == "Y":
            line.y = value * 12
        elif kind in {"NL", "HNL"}:
            if line_y is not None:
                if len(lines) >= len(line_y):
                    raise ValueError("line_y is shorter than the expanded text")
                next_y = line_y[len(lines)]
            elif kind == "HNL":
                next_y = line.y + 3
            else:
                next_y = line.y + (11 if line.height >= 9 else 6)
            lines.append(Line(next_y))
            pen = start
        elif kind in {"B", "/B"}:
            bold = kind == "B"
        elif kind == "VAR":
            number = "888" if value < 0x0C or value == 0x0D else "88888"
            if value >= 0x10:
                number += "/88888"
            pen += 1 + sum(ascii_width(image, ch, bold) for ch in number)
            line.height = max(line.height, 5)
            line.right = max(line.right, pen)
        elif kind == "text":
            cjk = ord(value) > 127
            width = 10 if cjk else (6 if intro else ascii_width(image, value, bold))
            pen += width
            line.right = max(line.right, pen)
            if value != " ":
                line.height = max(line.height, (9 if compact else 10) if cjk or intro else 5)
    if line_y is not None and len(lines) != len(line_y):
        raise ValueError("line_y is longer than the expanded text")
    return lines


def check_lines(lines, width, height, errors, label):
    for line in lines:
        if line.right > width:
            errors["pixel width"].add(f"{label} y={line.y}: right edge {line.right} > {width}")
        if line.height and (line.y < 0 or line.y + line.height > height):
            errors["layout"].add(f"{label} y={line.y}: glyph cell outside height {height}")
    occupied = [line for line in lines if line.height]
    if any(a.y + a.height > b.y for a, b in zip(occupied, occupied[1:])):
        errors["layout"].add(f"{label}: overlapping lines")


def check_hits(key, lines, errors):
    for index, (top, bottom) in HITS.get(key, {}).items():
        line = lines[index]
        if key == "1a4f2" and not line.height:
            continue  # Conditional skill entries can both be absent.
        panel_top = 55 if 0x190E1 <= int(key, 16) <= 0x19241 else 52
        if not line.height or not top <= line.y + panel_top <= bottom - line.height:
            errors["layout"].add(f"cappo_{key}: button {index + 1} falls outside screen Y {top}–{bottom}")


def check_composed(parsed, fragments, image, errors):
    def parts(key):
        return list(expand(parsed[f"cappo_{key}"], fragments, set()))

    # D6E2–D763 appends the generated name to the planet/moon prefix.
    # The original scratch area stores at most eight ASCII letters.
    coord = parts("1ae83")
    worst_name = [("text", "W")] * 8
    for prefix in ("1aecc", "1aed6", "1aede"):
        name = [] if prefix == "1aede" else [("B", None), *worst_name, ("/B", None)]
        for lander in ("1aeab", "1aeef", "1aefa"):
            composed = [*coord, *parts(prefix), *name, ("NL", None), *parts(lander)]
            check_lines(measure(composed, image, 0x22, 5, "inplace_fixed"),
                        PANEL_TEXT_RIGHT, PANEL_HEIGHT, errors, f"Holamap {prefix}/{lander}")

    # B20C and B3CE draw a prompt and then use the returned X for the
    # selected item. B3DA inserts the material first for body parts.
    items = [label for label in parsed if label.startswith("cappo_")
             and 0x19DA0 <= int(label[6:], 16) <= 0x1A101]
    for label in items:
        item = list(expand(parsed[label], fragments, set()))
        title = [*parts("1918c"), ("B", None), *item]
        check_lines(measure(title, image, 0x0F, 80, "redirect"),
                    PANEL_TEXT_RIGHT, PANEL_HEIGHT, errors, f"shop model prompt with {label}")
        title = [*parts("191c5"), ("B", None), *item]
        check_lines(measure(title, image, 0x0F, 71, "redirect", [71, 82]),
                    PANEL_TEXT_RIGHT, PANEL_HEIGHT, errors, f"shop grade prompt with {label}")
    for weapon in ("19da0", "19da9", "19db3", "19dbb", "19dc3", "19dcc"):
        title = [*parts("191c5"), ("B", None), *parts("1a153"), *parts(weapon)]
        check_lines(measure(title, image, 0x0F, 71, "redirect", [71, 82]),
                    PANEL_TEXT_RIGHT, PANEL_HEIGHT, errors, f"shop grade prompt with material and {weapon}")


def expected_mode(key, row):
    if key in FIXED:
        return "inplace_fixed"
    if row["render_path"] == "VECTOR_D31E":
        return "vector_d31e"
    if row["exe"] == "INTRO.EXE":
        return "intro_vga"
    if row["do_not_translate"] or key in VERBATIM:
        return "skip"
    return "redirect"


def validate(rows, source, media, image, font):
    errors = {kind: set() for kind in ("catalog", "control", "pixel width", "layout", "fixed field", "glyph")}
    seen = {row["id"]: row for row in rows}
    source_ids = [row["id"] for row in source]
    if len(source_ids) != 316 or [row["id"] for row in rows] != source_ids or len(seen) != len(rows):
        errors["catalog"].add("expected all 316 source IDs in source order, without duplicates")

    required = set()
    parsed = {}
    for original in source:
        label = original["id"]
        row = seen.get(label)
        if row is None:
            continue
        key = label.removeprefix("cappo_")
        mode = row.get("patch_mode")
        if any(row.get(k) != v for k, v in original.items()) or mode != expected_mode(key, original):
            errors["catalog"].add(f"{label}: changed source metadata or incorrect patch mode")
        value = row.get("zh_annotated")
        if not isinstance(value, str) or not value or mode == "skip" and value != original["en_annotated"]:
            errors["catalog"].add(f"{label}: missing translation or modified skip record")
            continue
        required.update(c for c in value if ord(c) > 127)
        try:
            parts = parse(value, mode)
            en = list(tokens(original["en_annotated"]))
            original_vars = [p[1] for p in en if p[0] == "VAR"]
            if key == "1906f":
                original_vars = [0x14, 0x0E, 0x1D]  # Skill, then cost and its unit.
            elif key == "18cc0":
                original_vars = []  # Body-scan percentage view uses distinct label from Skills HEALTH.
            if [p[1] for p in parts if p[0] == "VAR"] != original_vars:
                raise ValueError("VAR order or multiplicities differ from the expected expansion")
            expected_conditions = selectors(en, "COND")
            if key == "19180":
                expected_conditions[0xFF] = 1
            if selectors(parts, "COND") != expected_conditions:
                raise ValueError("COND selectors differ from the source")
            if mode == "intro_vga":
                if [p for p in parts if p[0] in {"Y", "X"}] != [p for p in en if p[0] in {"Y", "X"}]:
                    raise ValueError("INTRO cursor coordinates changed")
                hotkeys = lambda s: re.findall(r"(?:^|\{Y:[0-9A-F]{2}\})([1-4])\.", s)
                if hotkeys(value) != hotkeys(original["en_annotated"]):
                    raise ValueError("INTRO hotkeys changed")
            parsed[label] = parts
        except ValueError as exc:
            errors["control"].add(f"{label}: {exc}")

    fragments = {}
    for selector in range(0x14, 0x2D):
        pointer_at = DS + SELECTOR_START + 2 * (selector - 0x14)
        address = DS + int.from_bytes(image[pointer_at:pointer_at + 2], "little")
        label = f"cappo_{address:05x}"
        if label in parsed:
            fragments[selector] = parsed[label]
        else:
            errors["catalog"].add(f"missing target for {{VAR:{selector:02X}}}")

    if image[0xD2FF:0xD305] != bytes.fromhex("BE 30 C9 BF 2A C8") or "0001" not in seen.get("cappo_1ae10", {}).get("zh_annotated", ""):
        errors["fixed field"].add("vector mission numbering requires original DS:C930 and four-digit display field")

    for label, parts in parsed.items():
        row = seen[label]
        mode = row["patch_mode"]
        key = label.removeprefix("cappo_")
        if key == "1ae10":
            parts = list(tokens(row["zh_annotated"].replace("0001", "8888")))
        if mode == "skip" and row["category"] in {"technical_filenames", "keyboard_layout",
                                                 "procedural_password", "procedural_names"}:
            continue
        raw = bytes.fromhex(row["raw_hex"])
        if mode == "redirect" and len(raw) - 3 * row["has_header_3b"] < 4:
            errors["fixed field"].add(f"{label}: redirect plus NUL cannot fit after header")
        x, y = raw[1:3] if row["has_header_3b"] else (PANEL_CALL_X.get(key, 0), 0)
        x = row.get("layout_x", x)
        line_y = row.get("line_y")
        if not isinstance(x, int) or not 0 <= x < (158 if mode == "intro_vga" else PANEL_WIDTH) or line_y is not None and (
                not isinstance(line_y, list) or not line_y or not all(isinstance(v, int) for v in line_y)):
            errors["layout"].add(f"{label}: invalid layout coordinates")
            continue
        conditions = list(selectors(parts, "COND"))
        skills = range(0x14, 0x1D) if key == "1906f" else [None]
        for flags, skill in product(product((False, True), repeat=len(conditions)), skills):
            try:
                enabled = {n for n, drawn in zip(conditions, flags) if drawn}
                expanded = expand(parts, fragments, enabled, skill)
                compact = label.startswith("cappo_") and 0x190E1 <= int(key, 16) <= 0x1926B
                lines = measure(expanded, image, x, y, mode, line_y, compact=compact)
                check_lines(lines, 158 if mode == "intro_vga" else PANEL_TEXT_RIGHT,
                            300 if mode == "intro_vga" else PANEL_HEIGHT, errors, label)
                check_hits(key, lines, errors)
            except (IndexError, KeyError, ValueError) as exc:
                errors["layout"].add(f"{label}: {exc}")

    if not errors["catalog"] and not errors["control"]:
        check_composed(parsed, fragments, image, errors)

    for kind, coverage, items in (("anm", ANM_CUES, "cues"), ("pl5", PL5_LABELS, "labels")):
        assets = media[kind]
        names = [entry["asset"] for entry in assets]
        if Counter(names) != Counter(coverage.keys()):
            errors["catalog"].add(f"{kind}: missing, unexpected, or duplicate assets")
        for entry in assets:
            asset = entry["asset"]
            records = entry[items]
            actual = [r["first_frame"] for r in records] if kind == "anm" else {r["id"] for r in records}
            if actual != coverage.get(asset) or len(records) != len(actual):
                errors["catalog"].add(f"{asset}: incomplete or duplicated text cues")
            for record in records:
                value = record["zh_annotated"]
                required.update(c for c in value if ord(c) > 127)
                try:
                    if not record["en"] or not value.strip():
                        raise ValueError("empty media text")
                    lines = measure(parse(value, "media"), image, 0, 0, "media")
                    width = 20 if asset == "ICONS.PL5" else 158
                    height = 10 if width == 20 else 108
                    check_lines(lines, width, height, errors, f"{asset}/{record.get('id', value)}")
                except ValueError as exc:
                    errors["control"].add(f"{asset}: {exc}")

    encodings = {int(line.split()[1]) for line in font.splitlines() if line.startswith("ENCODING ")}
    errors["glyph"].update(f"U+{ord(c):04X} {c}" for c in required if ord(c) not in encodings)
    ordered = sorted(required)
    if len(ordered) > 16 * 223:
        errors["glyph"].add("atlas exceeds the two-byte encoding range")
        return errors, required
    glyphs = {c: bytes((0x10 + index // 223, 0x20 + index % 223)) for index, c in enumerate(ordered)}
    for label, parts in parsed.items():
        if selectors(parts, "COND"):
            try:
                check_conditional_bytes(parts, glyphs)
            except ValueError as exc:
                errors["control"].add(f"{label}: {exc}")
    for key in FIXED:
        label = f"cappo_{key}"
        if label in parsed:
            try:
                validate_fixed(key, seen[label], parsed[label], image, glyphs)
            except ValueError as exc:
                errors["fixed field"].add(f"{label}: {exc}")
    return errors, required


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Stage 3 workspace")
    root = parser.parse_args().root
    translation = root / "translation"
    rows = read_json(translation / "strings_zh.json")
    errors, glyphs = validate(
        rows, read_json(translation / "strings_extracted.json"),
        read_json(translation / "media_text_zh.json"),
        load_image(root / "build/orig_unpacked/CAPPO.EXE"),
        (root / "assets/fonts/fusion-pixel-10px-monospaced-zh_hans.bdf").read_text(encoding="utf-8"),
    )
    for kind, issues in errors.items():
        print(f"{kind}: {len(issues)}")
        for issue in sorted(issues):
            print(f"  {issue}")
    modes = Counter(row.get("patch_mode") for row in rows)
    print(f"Records ({len(rows)}): " + ", ".join(f"{mode}={modes[mode]}" for mode in sorted(modes)))
    han = sum(0x3400 <= ord(c) <= 0x9FFF or 0x20000 <= ord(c) <= 0x323AF for c in glyphs)
    print(f"Unique atlas glyphs: {len(glyphs)} ({han} Han characters)")
    return int(any(errors.values()))


if __name__ == "__main__":
    sys.exit(main())
