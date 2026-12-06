"""Execute the relocated trainer and native CAPPO routines under Unicorn."""

import argparse
import json
from pathlib import Path
import struct
import sys

from build_cappo_zh import EXPORTS, NASM, ROOT, TRAINER_EXPORTS

local_unicorn = NASM.parent.parent / "Unicorn"
if local_unicorn.is_dir():
    sys.path.insert(0, str(local_unicorn))

from unicorn import Uc, UC_ARCH_X86, UC_HOOK_CODE, UC_HOOK_INSN, UC_MODE_16
from unicorn import x86_const as x86

GAME = 0x2000
DATA = GAME + 0xE4F
STACK = 0x6000
STAGING = 0x7000
VGA = 0xA000
DROIDS = tuple(0x8DC7 + index * 0x10E for index in range(4))
ATTRS = range(12)
GOLD = 0xFFDC1900
REGS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "ds", "es", "sp", "eflags")


class Game:
    def __init__(self, exe, trainer=False):
        self.uc = Uc(UC_ARCH_X86, UC_MODE_16)
        self.uc.mem_map(0, 0x110000)
        mz = struct.unpack_from("<14H", exe)
        image = bytearray(exe[mz[4] * 16:])
        for index in range(mz[3]):
            offset, segment = struct.unpack_from("<HH", exe, mz[12] + 4 * index)
            address = segment * 16 + offset
            relative, = struct.unpack_from("<H", image, address)
            struct.pack_into("<H", image, address, relative + GAME)
        self.uc.mem_write(GAME * 16, bytes(image))
        self.write(GAME, 0x13, 0)
        self.uc.hook_add(UC_HOOK_CODE, self.stop)
        self.uc.hook_add(UC_HOOK_INSN, self.input, None, 1, 0, x86.UC_X86_INS_IN)
        self.uc.hook_add(UC_HOOK_INSN, self.output, None, 1, 0, x86.UC_X86_INS_OUT)
        if trainer:
            # First hook data word after the export directory, set by startup.
            self.write(GAME + 0x2346, 2 * (len(EXPORTS) + len(TRAINER_EXPORTS)), GAME, 2)

    def get(self, name):
        return self.uc.reg_read(getattr(x86, f"UC_X86_REG_{name.upper()}"))

    def set(self, name, value):
        self.uc.reg_write(getattr(x86, f"UC_X86_REG_{name.upper()}"), value)

    def write(self, segment, offset, value, size=1):
        self.uc.mem_write(segment * 16 + offset, value.to_bytes(size, "little"))

    def read(self, segment, offset, size):
        return bytes(self.uc.mem_read(segment * 16 + offset, size))

    def data(self, offset, size=1):
        return int.from_bytes(self.read(DATA, offset, size), "little")

    def put(self, offset, value, size=1):
        self.write(DATA, offset, value, size)

    def stop(self, uc, address, size, _):
        if address in self.stops:
            self.hit = address - GAME * 16
            uc.emu_stop()

    def run(self, ip, stops, *, stack=(), **registers):
        sp = 0x8000 - 2 * len(stack)
        if stack:
            self.uc.mem_write(STACK * 16 + sp, struct.pack(f"<{len(stack)}H", *stack))
        defaults = dict.fromkeys(REGS, 0)
        defaults.update(cs=GAME, ss=STACK, ds=DATA, es=DATA, sp=sp, eflags=0x203)
        for name, value in (defaults | registers).items():
            self.set(name, value)
        return self.execute(ip, stops)

    def execute(self, ip, stops):
        self.stops = {GAME * 16 + offset for offset in stops}
        self.hit = None
        self.uc.emu_start(GAME * 16 + ip, 0, count=200_000)
        assert self.hit is not None, (hex(ip), hex(self.get("cs")), hex(self.get("ip")))
        return self.hit

    def input(self, uc, port, size, _):
        assert size == 1 and port in (0x60, 0x61)
        return self.scan if port == 0x60 else 0x25

    def output(self, uc, port, size, value, _):
        self.ports.append((port, size, value))

    def irq(self, scan):
        self.scan = scan
        self.ports = []
        self.run(0x066B, (0x0176,), stack=(0x0176, GAME, 0xAD7),
                 eax=0x12345678, ebx=0x23456789, ecx=0x3456789A, edx=0x456789AB,
                 esi=0x56789ABC, edi=0x6789ABCD, ebp=0x789ABCDE, eflags=0x02, es=VGA)
        assert self.ports == [(0x61, 1, 0xA5), (0x61, 1, 0x25), (0x20, 1, 0x20)]
        return tuple(self.get(reg) for reg in REGS)

    def key(self, scan):
        self.irq(scan)
        self.irq(scan | 0x80)

    def tick(self, **registers):
        self.run(0x4328, (0x432E,), **registers)
        return tuple(self.get(reg) for reg in REGS)

    def party(self):
        for index, base in enumerate(DROIDS):
            self.uc.mem_write(DATA * 16 + base, bytes(0x10E))
            self.put(base + 0x2E, 0x00140000 + index * 0x10011, 4)
            self.put(base + 0x2A, 234 + index, 4)
            for part in range(10):
                item = base + 0x96 + part * 4
                kind = 0x0B + index if part == 1 else 1 + part
                self.uc.mem_write(DATA * 16 + item, bytes((0, kind, index * 0x20, 0x81)))
                self.put(item + 0x28, 2, 2)
                self.put(item + 0x2A, 1)


def irq_tests(clean_exe, trainer_exe):
    clean, trainer = Game(clean_exe), Game(trainer_exe, True)
    for scan in range(256):
        if scan & 0x7F in (0x42, 0x43, 0x44):
            continue
        for game in (clean, trainer):
            game.write(GAME, 0x34, 0)
            game.write(GAME, 0x56, 0x0700, 2)
        assert clean.irq(scan) == trainer.irq(scan), hex(scan)
        assert clean.read(GAME, 0x14, 1) == trainer.read(GAME, 0x14, 1)
        assert clean.read(GAME, 0x56, 10) == trainer.read(GAME, 0x56, 10)

    for scan in range(0x42, 0x45):
        trainer = Game(trainer_exe, True)
        trainer.party()
        before = trainer.read(DATA, DROIDS[0], 0x10E * 4)
        fifo = trainer.read(GAME, 0x56, 10)
        trainer.irq(scan)
        assert trainer.read(DATA, DROIDS[0], len(before)) == before
        trainer.tick()
        first = trainer.read(DATA, DROIDS[0], len(before))
        assert first != before
        for _ in range(3):
            trainer.irq(scan)
            trainer.tick()
        assert trainer.read(DATA, DROIDS[0], len(before)) == first
        assert trainer.read(GAME, 0x56, 10) == fifo
        trainer.irq(scan | 0x80)
        if scan == 0x43:
            trainer.put(0x92D0, 1, 2)
        trainer.irq(scan)
        trainer.tick()
        if scan == 0x42:
            trainer.put(DROIDS[0] + 0x2A, 1, 4)
            trainer.tick()
            assert trainer.data(DROIDS[0] + 0x2A, 4) == 1
        elif scan == 0x43:
            assert trainer.data(0x92CE, 4) == GOLD
        else:
            assert trainer.data(DROIDS[0] + 0x22, 4) == 20000 << 10

    trainer = Game(trainer_exe, True)
    trainer.party()
    trainer.put(0x92F6, 1, 2)
    trainer.key(0x44)
    trainer.tick()
    trainer.put(0x92F6, 0, 2)
    trainer.tick()
    assert trainer.data(DROIDS[0] + 0x22, 4) == 0
    trainer.key(0x44)             # queued just before entering the modal
    trainer.write(GAME, 0x42B6, VGA, 2)
    trainer.run(0xB517, (0xB569,), bx=0xCAFE)
    modal_context = trainer.uc.context_save()
    modal_stack = trainer.read(STACK, trainer.get("sp"), 0x8000 - trainer.get("sp"))
    trainer.key(0x44)             # pressed while the editor owns input
    trainer.irq(0x1E)             # A still reaches the stock FIFO
    assert trainer.read(GAME, 0x56, 1) == b"\x01"
    trainer.tick()
    assert trainer.data(DROIDS[0] + 0x22, 4) == 0
    # Simulate the native editor's near return, then execute the bridge.
    trainer.uc.context_restore(modal_context)
    trainer.uc.mem_write(STACK * 16 + trainer.get("sp"), modal_stack)
    trainer.set("sp", trainer.get("sp") + 2)
    trainer.execute(0xA80F, (0xB520,))
    assert trainer.get("es") == VGA
    assert trainer.read(STACK, trainer.get("sp"), 2) == b"\xfe\xca"
    trainer.tick()
    assert trainer.data(DROIDS[0] + 0x22, 4) == 0
    trainer.key(0x44)
    trainer.tick()
    assert trainer.data(DROIDS[0] + 0x22, 4) == 10000 << 10
    print("IRQ1: all 250 non-trainer bytes matched stock; all six make/break bytes, "
          "repeat suppression, transition and password input verified.")


def repair_tests(clean_exe, trainer_exe):
    clean, trainer = Game(clean_exe), Game(trainer_exe, True)
    clean.party()
    trainer.party()
    trainer.key(0x43)
    trainer.tick()
    for index, base in enumerate(DROIDS):
        assert trainer.data(base + 0x2E, 4) == 0x00140000 + index * 0x10011
        assert trainer.data(base + 0x2A, 4) == trainer.data(base + 0x2E, 4)
        for part in range(10):
            item = base + 0x96 + part * 4
            packed = part == 1
            clean.put(item + 3, 0xBF if packed else 0xFF)
            clean.run(0x5DE3, (0x0176,), stack=(0x0176,), si=item, di=base)
            assert trainer.data(item + 3) == clean.data(item + 3)
            assert trainer.data(item + 0x2A) == (252 if packed else 255)
            assert trainer.data(item + 0x28, 2) == clean.data(item + 0x28, 2) > 0
            assert trainer.data(item + 0x50, 4) == clean.data(item + 0x50, 4)
    assert trainer.data(0x92CE, 4) == GOLD and trainer.data(0x8D09, 4) == 0
    backpack = DROIDS[0] + 0x3A
    trainer.run(0x854E, (0x0176,), stack=(0x0176,), di=backpack)
    assert trainer.data(backpack, 4) == GOLD and trainer.data(0x92CE, 4) == 0

    trainer.party()
    dead = DROIDS[1]
    missing = DROIDS[2] + 0x96 + 9 * 4
    trainer.put(dead + 0x32, 2, 2)
    trainer.put(missing + 1, 0)
    before = trainer.read(DATA, dead, 0x10E)
    for hand, shop, shop_id, selected, expected in (
        (0x01020000, 0, 1, 0, (0x01020000, GOLD)),
        (0x00230000, 0x00031900, 0, 1, (0x00230000, GOLD)),
        (0x00021900, 0, 1, 2, (GOLD, 0)),
        (1, 0, 0, 0, (1, 0)),
    ):
        trainer.put(0x92CE, hand, 4)
        trainer.put(0x8D09, shop, 4)
        trainer.put(0x8D03, shop_id, 2)
        trainer.put(0x8DB7, selected, 2)
        trainer.key(0x43)
        trainer.tick()
        assert (trainer.data(0x92CE, 4), trainer.data(0x8D09, 4)) == expected
        assert trainer.read(DATA, dead, 0x10E) == before
        assert trainer.data(missing + 3) == 0x81
    print("F9: all 40 installed parts matched native HP/condition/mitigation, "
          "four power caps verified, missing/dead guards and exact hand/shop gold verified.")


def god_tests(clean_exe, trainer_exe):
    clean, trainer = Game(clean_exe), Game(trainer_exe, True)
    base = DROIDS[0]
    item = base + 0x9A
    for game in (clean, trainer):
        game.party()
    trainer.key(0x42)
    trainer.tick()
    assert all(trainer.data(droid + 0xC4) == 252 for droid in DROIDS)
    assert all(trainer.data(droid + 0x2A, 4) == trainer.data(droid + 0x2E, 4)
               for droid in DROIDS)
    dead, no_core, no_cap = DROIDS[1:]
    trainer.put(dead + 0x32, 2, 2)
    trainer.put(no_core + 0xC4, 0)
    trainer.put(no_cap + 0x2E, 0, 4)
    for droid in DROIDS:
        trainer.put(droid + 0x2A, 123, 4)
    trainer.tick()
    assert trainer.data(base + 0x2A, 4) == trainer.data(base + 0x2E, 4)
    assert all(trainer.data(droid + 0x2A, 4) == 123 for droid in DROIDS[1:])

    for entry, epilogue, stock_store in ((0x8BDC, 0x8C12, 0x8BE5),
                                         (0x8C34, 0x8C7A, 0x8C4A)):
        for game in (clean, trainer):
            game.put(item + 0x28, 64, 2)
            game.put(item + 0x2A, 4)
        assert clean.run(entry, (stock_store,), si=item, di=base, cx=0xFFFF) == stock_store
        assert trainer.run(entry, (epilogue, stock_store, 0x8E0A),
                           si=item, di=base, cx=0xFFFF) == epilogue
        assert trainer.data(item + 0x28, 2) == 64 and trainer.data(item + 0x2A) == 4
        assert trainer.data(base + 0x32, 2) == 0
    # The native condition damage store can reach lethal teardown in one call.
    clean.put(item + 3, 0x81)
    clean.run(0x8C34, (0x8E28,), si=item, di=base, cx=127)
    assert clean.data(item + 0x2A) == 0
    clean.put(item + 0x28, 64, 2)
    clean.put(item + 0x2A, 4)
    clean.run(0x8BDC, (0x8E28,), si=item, di=base, cx=0xFFFF)
    assert clean.data(item + 0x28, 2) == clean.data(item + 0x2A) == 0

    # Native inventory/core removal clears power and still reaches teardown.
    core_type = trainer.data(item + 1)
    trainer.put(0x92CE, 0, 4)
    trainer.run(0x834D, (0x0176,), stack=(0x0176,), si=item, di=base)
    assert trainer.data(item + 1) == 0 and trainer.data(0x92CF) == core_type
    assert trainer.data(base + 0x2A, 4) == 0
    assert trainer.run(0x8E0A, (0x8E28, 0x8E32), di=base) == 0x8E28

    for loaded in (0, 1, 2, 255):
        for game, decrement in ((clean, 1), (trainer, 0)):
            weapon = base + 0x86
            game.put(weapon + 3, loaded)
            assert game.run(0x92FF, (0x9308, 0x9332), si=weapon) == (0x9308 if loaded else 0x9332)
            assert game.data(weapon + 3) == (loaded - decrement if loaded else 0)
    trainer.key(0x42)
    trainer.tick()
    trainer.put(weapon + 3, 2)
    trainer.run(0x92FF, (0x9308,), si=weapon)
    assert trainer.data(weapon + 3) == 1
    print("F8: native HP and condition damage/teardown bypassed, manual core removal "
          "preserved, power guards and loaded/empty ammo paths verified.")


def boost_tests(trainer_exe):
    trainer = Game(trainer_exe, True)
    trainer.party()
    start_xp = (12345, (64000 << 10) | 1, 0xFFFFFFFF, 9999)
    initial = (0, 241, 240, 249, 255, 0, 1, 2, 3, 230, 231, 255)
    for droid, xp in zip(DROIDS, start_xp, strict=True):
        trainer.put(droid + 0x22, xp, 4)
        for field, value in zip(ATTRS, initial, strict=True):
            trainer.put(droid + field, value)
    trainer.put(DROIDS[-1] + 0x32, 1, 2)
    trainer.key(0x44)
    trainer.tick()
    expected_xp = (12345 + (10000 << 10), (65000 << 10) | 1, (65000 << 10) | 1, 9999)
    expected = tuple(min(250, v + (10 if i < 9 else 20)) for i, v in enumerate(initial))
    for droid, xp in zip(DROIDS, expected_xp, strict=True):
        assert trainer.data(droid + 0x22, 4) == xp
        assert tuple(trainer.data(droid + i) for i in ATTRS) == (
            expected if droid != DROIDS[-1] else initial)
    print("F10: raw XP arithmetic, overflow/cap and bookkeeping bit, 12 stat caps "
          "and inactive droid exclusion verified.")


def present_tests(clean_exe, trainer_exe):
    clean, trainer = Game(clean_exe), Game(trainer_exe, True)
    trainer.party()
    trainer.key(0x42)
    registers = dict(eax=0xAABBCCDD, ebx=0x12345678, ecx=0x456789AB, edx=0x7890ABCD,
                     esi=0x01230000, edi=0x04560000, ebp=0x11223344, es=VGA)
    assert clean.tick(**registers) == trainer.tick(**registers)
    frame = b"\xaa" * 64000
    for game in (clean, trainer):
        game.uc.mem_write(STAGING * 16, frame)

    def present(game, caller):
        game.run(0x448F, (0x4494,), stack=(DATA, caller), ds=STAGING, **registers)
        assert game.read(STAGING, 0, 64000) == frame
        return tuple(game.get(reg) for reg in REGS)

    assert present(clean, 0x4370) == present(trainer, 0x4370)
    expected = {y * 320 + x for y in range(185, 197) for x in range(293, 319)}
    expected |= {y * 320 + x for y in range(57, 69) for x in range(34, 100)}
    assert {i for i, value in enumerate(trainer.read(VGA, 0, 64000)) if value != 0xAA} == expected
    assert present(clean, 0x442E) == present(trainer, 0x442E)
    assert trainer.read(VGA, 0, 64000) == frame
    for _ in range(44):
        present(trainer, 0x4370)
        assert trainer.read(VGA, 57 * 320 + 34, 1) == b"\x06"
    present(trainer, 0x4370)
    assert trainer.read(VGA, 57 * 320 + 34, 1) == b"\xaa"
    assert trainer.read(VGA, 185 * 320 + 293, 1) == b"\x06"
    print("VGA: exact copy/register and FLAGS preservation, bounded overlay, "
          "45 gameplay frames, and unmodified staging/dialog copy verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", type=Path, default=ROOT / "build/cappo_zh")
    parser.add_argument("--trainer", type=Path, default=ROOT / "build/cappo_trainer")
    args = parser.parse_args()
    clean_exe = (args.clean / "CAPPO.EXE").read_bytes()
    trainer_exe = (args.trainer / "CAPPO.EXE").read_bytes()
    assert len(trainer_exe) - len(clean_exe) <= 2048
    assert (args.clean / "ZHRES.DAT").read_bytes() == (args.trainer / "ZHRES.DAT").read_bytes()
    manifest = json.loads((args.trainer / "build_manifest.json").read_text(encoding="utf-8"))
    assert manifest["hook_image_offset"] == 0x23460
    irq_tests(clean_exe, trainer_exe)
    repair_tests(clean_exe, trainer_exe)
    god_tests(clean_exe, trainer_exe)
    boost_tests(trainer_exe)
    present_tests(clean_exe, trainer_exe)


if __name__ == "__main__":
    main()
