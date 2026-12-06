"""Build a copyright-clean binary delta patch archive for Captive (PC-DOS v1.09).

No original copyrighted game code or artwork is distributed in the patch archive:
  - ZHRES.DAT and INTRO.EXE are 100% original works authored for this project.
  - CAPPO.EXE, GAMESCRN.PL5, ICONS.PL5, and 7 intro ANM files are distributed as
    compact COPY/INSERT delta patches applied locally to the user's own original
    Captive DOS files (with SHA-256 verification before and after patching).
"""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import struct
import zipfile
from pathlib import Path

from build_all import CONFIG, LAUNCHER, README
from unlzexe import ROOT, SOURCE, unpack

MAGIC = b"CPATCH1\0"
PATCH_TARGETS = (
    ("CAPPO.EXE", "unlzexe_patch", "cappo.cpatch"),
    ("CAPICS/GAMESCRN.PL5", "patch", "gamescrn.cpatch"),
    ("CAPICS/ICONS.PL5", "patch", "icons.cpatch"),
    ("ANIMS/TEST0.ANM", "patch", "test0.cpatch"),
    ("ANIMS/TEST2.ANM", "patch", "test2.cpatch"),
    ("ANIMS/TEST4.ANM", "patch", "test4.cpatch"),
    ("ANIMS/TEST7.ANM", "patch", "test7.cpatch"),
    ("ANIMS/TEST11.ANM", "patch", "test11.cpatch"),
    ("ANIMS/TEST12.ANM", "patch", "test12.cpatch"),
    ("ANIMS/TEST15.ANM", "patch", "test15.cpatch"),
)
ORIGINAL_NEW_FILES = (
    ("ZHRES.DAT", "files/ZHRES.DAT"),
    ("INTRO.EXE", "files/INTRO.EXE"),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_delta(src: bytes, dst: bytes, k: int = 8) -> bytes:
    """Create a gzip-compressed CPATCH1 COPY/INSERT delta from src to dst."""
    index: dict[bytes, list[int]] = {}
    for pos in range(len(src) - k + 1):
        key = src[pos:pos + k]
        bucket = index.get(key)
        if bucket is None:
            index[key] = [pos]
        elif len(bucket) < 16:
            bucket.append(pos)

    out = bytearray(MAGIC)
    pending = bytearray()
    j = 0
    n = len(dst)
    m = len(src)

    def flush_insert() -> None:
        if pending:
            out.append(0)
            out.extend(struct.pack("<I", len(pending)))
            out.extend(pending)
            pending.clear()

    while j < n:
        best_len = 0
        best_pos = -1
        if j + k <= n:
            cands = index.get(dst[j:j + k])
            if cands:
                for p in cands:
                    length = k
                    while p + length < m and j + length < n and src[p + length] == dst[j + length]:
                        length += 1
                    if length > best_len:
                        best_len = length
                        best_pos = p
        if best_len >= k:
            flush_insert()
            out.append(1)
            out.extend(struct.pack("<II", best_pos, best_len))
            j += best_len
        else:
            pending.append(dst[j])
            j += 1

    flush_insert()
    return gzip.compress(bytes(out), compresslevel=9, mtime=0)


def apply_delta(src: bytes, patch_gz: bytes) -> bytes:
    raw = gzip.decompress(patch_gz)
    if raw[:8] != MAGIC:
        raise ValueError("Invalid CPATCH1 header")
    out = bytearray()
    pos = 8
    end = len(raw)
    while pos < end:
        op = raw[pos]
        pos += 1
        if op == 0:
            (length,) = struct.unpack_from("<I", raw, pos)
            pos += 4
            out.extend(raw[pos:pos + length])
            pos += length
        elif op == 1:
            src_off, length = struct.unpack_from("<II", raw, pos)
            pos += 8
            out.extend(src[src_off:src_off + length])
        else:
            raise ValueError(f"Unknown CPATCH1 op: {op}")
    return bytes(out)


APPLY_PATCH_PY = r'''#!/usr/bin/env python3
"""Cross-platform zero-dependency patcher for Captive (PC-DOS v1.09) Chinese localization."""

import gzip
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path

MZ = struct.Struct("<14H")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PackedStream:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.bits = self.word()
        self.rem = 16

    def byte(self) -> int:
        v = self.data[self.pos]
        self.pos += 1
        return v

    def word(self) -> int:
        lo = self.byte()
        return lo | (self.byte() << 8)

    def bit(self) -> int:
        v = self.bits & 1
        self.bits >>= 1
        self.rem -= 1
        if self.rem == 0:
            self.bits = self.word()
            self.rem = 16
        return v


def unlzexe91(raw: bytes) -> bytes:
    fields = list(MZ.unpack_from(raw, 0))
    if fields[0] != 0x5A4D or raw[28:32] != b"LZ91":
        raise ValueError("CAPPO.EXE is not an LZEXE 0.91 packed executable")
    stub = (fields[4] + fields[11]) * 16
    ip, cs, sp, ss, compressed, extra, stub_size = struct.unpack_from("<7H", raw, stub)
    stream = PackedStream(raw[stub - compressed * 16:stub])
    image = bytearray()
    while True:
        if stream.bit():
            image.append(stream.byte())
            continue
        if stream.bit():
            lo, hi = stream.byte(), stream.byte()
            disp = (lo | ((hi & 0xF8) << 5)) - 0x2000
            length = (hi & 7) + 2
            if length == 2:
                ext = stream.byte()
                if ext == 0:
                    break
                if ext == 1:
                    continue
                length = ext + 1
        else:
            length = ((stream.bit() << 1) | stream.bit()) + 2
            disp = stream.byte() - 0x100
        for _ in range(length):
            image.append(image[disp])

    # Expand relocations (LZ91 table starts at stub + 0x158)
    rstream = raw[stub + 0x158:stub + stub_size]
    rpos = 0
    seg = off = 0
    relocs = []
    while True:
        delta = rstream[rpos]
        rpos += 1
        if delta == 0:
            delta = rstream[rpos] | (rstream[rpos + 1] << 8)
            rpos += 2
            if delta == 0:
                seg += 0xFFF
                continue
            if delta == 1:
                break
        off += delta
        seg += off >> 4
        off &= 0xF
        relocs.append((off, seg))

    reloc_bytes = b"".join(struct.pack("<HH", o, s) for o, s in relocs)
    out_hdr_size = (0x1C + len(reloc_bytes) + 511) & ~511
    total = out_hdr_size + len(image)
    allocation = extra + (stub_size + 15) // 16
    minalloc = fields[5] - allocation
    maxalloc = fields[6] if fields[6] == 0xFFFF else fields[6] - allocation
    out_fields = (
        0x5A4D, total % 512, (total + 511) // 512, len(relocs),
        out_hdr_size // 16, minalloc, maxalloc, ss, sp, 0, ip, cs, 0x1C, 0,
    )
    return (MZ.pack(*out_fields) + reloc_bytes).ljust(out_hdr_size, b"\0") + bytes(image)


def apply_delta(src: bytes, patch_gz: bytes) -> bytes:
    raw = gzip.decompress(patch_gz)
    if raw[:8] != b"CPATCH1\0":
        raise ValueError("Invalid CPATCH1 patch file")
    out = bytearray()
    pos = 8
    end = len(raw)
    while pos < end:
        op = raw[pos]
        pos += 1
        if op == 0:
            (length,) = struct.unpack_from("<I", raw, pos)
            pos += 4
            out.extend(raw[pos:pos + length])
            pos += length
        elif op == 1:
            src_off, length = struct.unpack_from("<II", raw, pos)
            pos += 8
            out.extend(src[src_off:src_off + length])
        else:
            raise ValueError(f"Unknown patch op: {op}")
    return bytes(out)


def resolve_game_dir(arg: Path) -> Path:
    if (arg / "CAPPO.EXE").is_file():
        return arg
    if (arg / "CAPTIVE" / "CAPPO.EXE").is_file():
        return arg / "CAPTIVE"
    raise FileNotFoundError(f"CAPPO.EXE not found in {arg} or {arg / 'CAPTIVE'}")


def main() -> int:
    patch_root = Path(__file__).resolve().parent
    manifest = json.loads((patch_root / "manifest.json").read_text(encoding="utf-8"))
    if len(sys.argv) < 2:
        candidate = patch_root / "CAPTIVE"
        if not (candidate / "CAPPO.EXE").is_file():
            print("Usage: python3 apply_patch.py <path-to-original-CAPTIVE-dir>")
            return 1
        target_arg = candidate
    else:
        target_arg = Path(sys.argv[1])

    game_dir = resolve_game_dir(target_arg.resolve())
    backup_dir = game_dir / "_orig_backup"
    print(f"Target Captive directory: {game_dir}")

    # Phase 1: verify all original inputs first (using backup if already patched once)
    staged_outputs: list[tuple[Path, bytes, str]] = []
    backups_to_save: list[tuple[Path, Path]] = []

    for entry in manifest["entries"]:
        rel = Path(entry["path"])
        dest = game_dir / rel
        mode = entry["mode"]
        if mode == "copy_new":
            data = (patch_root / entry["source_file"]).read_bytes()
            if sha256_bytes(data) != entry["target_sha256"]:
                raise ValueError(f"Corrupted patch payload: {entry['source_file']}")
            if dest.is_file() and not (backup_dir / rel).is_file():
                backups_to_save.append((dest, backup_dir / rel))
            staged_outputs.append((dest, data, entry["target_sha256"]))
            continue

        backup_path = backup_dir / rel
        src_path = backup_path if backup_path.is_file() else dest
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing original file: {src_path}")
        orig_bytes = src_path.read_bytes()
        if sha256_bytes(orig_bytes) != entry["orig_sha256"]:
            raise ValueError(
                f"SHA-256 mismatch for {rel}!\n"
                f"  Expected original Captive DOS v1.09: {entry['orig_sha256']}\n"
                f"  Actual:                              {sha256_bytes(orig_bytes)}"
            )
        if not backup_path.is_file():
            backups_to_save.append((dest, backup_path))

        base_bytes = orig_bytes
        if mode == "unlzexe_patch":
            base_bytes = unlzexe91(orig_bytes)
            if sha256_bytes(base_bytes) != entry["unpacked_sha256"]:
                raise ValueError("Unpacked CAPPO.EXE SHA-256 mismatch")

        patch_gz = (patch_root / entry["patch_file"]).read_bytes()
        patched = apply_delta(base_bytes, patch_gz)
        if sha256_bytes(patched) != entry["target_sha256"]:
            raise ValueError(f"Post-patch verification failed for {rel}")
        staged_outputs.append((dest, patched, entry["target_sha256"]))

    # Phase 2: backup originals and write verified outputs
    for src, bkp in backups_to_save:
        bkp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, bkp)

    for dest, data, digest in staged_outputs:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"  [OK] {dest.relative_to(game_dir)} ({len(data):,} bytes, sha256:{digest[:12]})")

    # Copy DOSBox-X helper files to parent directory if target folder is named CAPTIVE
    parent = game_dir.parent
    if game_dir.name.upper() == "CAPTIVE" and parent != patch_root:
        for helper in ("dosbox-x.conf", "开始游戏.bat", "README_中文.txt"):
            src_helper = patch_root / helper
            if src_helper.is_file():
                shutil.copy2(src_helper, parent / helper)
        print(f"Copied DOSBox-X launcher & config to: {parent}")

    print("\nSuccess! All 12 files patched and SHA-256 verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

APPLY_PATCH_PS1 = r'''<#
.SYNOPSIS
    Captive (PC-DOS v1.09) Simplified Chinese zero-dependency binary patch installer.
#>
param(
    [string]$GamePath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-BytesSha256([byte[]]$Data) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = $sha.ComputeHash($Data)
        return ([System.BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
}

function Expand-Lzexe91([byte[]]$Raw) {
    $mz = [System.BitConverter]::ToUInt16($Raw, 0)
    $sig = [System.Text.Encoding]::ASCII.GetString($Raw, 28, 4)
    if ($mz -ne 0x5A4D -or $sig -ne "LZ91") {
        throw "CAPPO.EXE is not an LZEXE 0.91 packed executable."
    }

    $fields = New-Object uint16[] 14
    for ($i = 0; $i -lt 14; $i++) {
        $fields[$i] = [System.BitConverter]::ToUInt16($Raw, $i * 2)
    }
    $stub = ([int]$fields[4] + [int]$fields[11]) * 16

    $ip = [System.BitConverter]::ToUInt16($Raw, $stub + 0)
    $cs = [System.BitConverter]::ToUInt16($Raw, $stub + 2)
    $sp = [System.BitConverter]::ToUInt16($Raw, $stub + 4)
    $ss = [System.BitConverter]::ToUInt16($Raw, $stub + 6)
    $compressed = [int][System.BitConverter]::ToUInt16($Raw, $stub + 8)
    $extra = [int][System.BitConverter]::ToUInt16($Raw, $stub + 10)
    $stubSize = [int][System.BitConverter]::ToUInt16($Raw, $stub + 12)

    $pos = $stub - ($compressed * 16)
    $bits = ([int]$Raw[$pos]) -bor (([int]$Raw[$pos + 1]) -shl 8)
    $pos += 2
    $rem = 16

    $image = New-Object System.Collections.Generic.List[byte](163840)

    while ($true) {
        $b0 = $bits -band 1; $bits = $bits -shr 1; $rem--
        if ($rem -eq 0) { $bits = ([int]$Raw[$pos]) -bor (([int]$Raw[$pos + 1]) -shl 8); $pos += 2; $rem = 16 }

        if ($b0 -eq 1) {
            $image.Add($Raw[$pos]); $pos++
            continue
        }

        $b1 = $bits -band 1; $bits = $bits -shr 1; $rem--
        if ($rem -eq 0) { $bits = ([int]$Raw[$pos]) -bor (([int]$Raw[$pos + 1]) -shl 8); $pos += 2; $rem = 16 }

        if ($b1 -eq 1) {
            $lo = [int]$Raw[$pos]; $hi = [int]$Raw[$pos + 1]; $pos += 2
            $disp = ($lo -bor (($hi -band 0xF8) -shl 5)) - 0x2000
            $len = ($hi -band 7) + 2
            if ($len -eq 2) {
                $ext = [int]$Raw[$pos]; $pos++
                if ($ext -eq 0) { break }
                if ($ext -eq 1) { continue }
                $len = $ext + 1
            }
        } else {
            $l1 = $bits -band 1; $bits = $bits -shr 1; $rem--
            if ($rem -eq 0) { $bits = ([int]$Raw[$pos]) -bor (([int]$Raw[$pos + 1]) -shl 8); $pos += 2; $rem = 16 }
            $l0 = $bits -band 1; $bits = $bits -shr 1; $rem--
            if ($rem -eq 0) { $bits = ([int]$Raw[$pos]) -bor (([int]$Raw[$pos + 1]) -shl 8); $pos += 2; $rem = 16 }
            $len = (($l1 -shl 1) -bor $l0) + 2
            $disp = [int]$Raw[$pos] - 0x100; $pos++
        }

        for ($k = 0; $k -lt $len; $k++) {
            $image.Add($image[$image.Count + $disp])
        }
    }

    # Expand relocation table (LZ91 table starts at stub + 0x158)
    $rpos = $stub + 0x158
    $seg = 0; $off = 0
    $relocs = New-Object System.Collections.Generic.List[byte](1024)
    $relocCount = 0
    while ($true) {
        $delta = [int]$Raw[$rpos]; $rpos++
        if ($delta -eq 0) {
            $delta = ([int]$Raw[$rpos]) -bor (([int]$Raw[$rpos + 1]) -shl 8)
            $rpos += 2
            if ($delta -eq 0) { $seg += 0xFFF; continue }
            if ($delta -eq 1) { break }
        }
        $off += $delta
        $seg += ($off -shr 4)
        $off = $off -band 0xF
        $relocs.Add([byte]($off -band 0xFF))
        $relocs.Add([byte](($off -shr 8) -band 0xFF))
        $relocs.Add([byte]($seg -band 0xFF))
        $relocs.Add([byte](($seg -shr 8) -band 0xFF))
        $relocCount++
    }

    $outHdrSize = (0x1C + $relocs.Count + 511) -band (-bnot 511)
    $total = $outHdrSize + $image.Count
    $allocation = $extra + [math]::Floor(($stubSize + 15) / 16)
    $minAlloc = [int]$fields[5] - $allocation
    $maxAlloc = if ([int]$fields[6] -eq 0xFFFF) { 0xFFFF } else { [int]$fields[6] - $allocation }
    $outFields = [uint16[]]@(
        0x5A4D, [uint16]($total % 512), [uint16]([math]::Floor(($total + 511) / 512)),
        [uint16]$relocCount, [uint16]($outHdrSize / 16), [uint16]$minAlloc, [uint16]$maxAlloc,
        $ss, $sp, [uint16]0, $ip, $cs, [uint16]0x1C, [uint16]0
    )

    $result = New-Object byte[] $total
    for ($i = 0; $i -lt 14; $i++) {
        $result[$i * 2] = [byte]($outFields[$i] -band 0xFF)
        $result[$i * 2 + 1] = [byte](($outFields[$i] -shr 8) -band 0xFF)
    }
    if ($relocs.Count -gt 0) {
        [System.Array]::Copy($relocs.ToArray(), 0, $result, 0x1C, $relocs.Count)
    }
    [System.Array]::Copy($image.ToArray(), 0, $result, $outHdrSize, $image.Count)
    return ,$result
}

function Invoke-CPatch1([byte[]]$Src, [byte[]]$PatchGz) {
    $inMs = New-Object System.IO.MemoryStream(, $PatchGz)
    $gz = New-Object System.IO.Compression.GZipStream($inMs, [System.IO.Compression.CompressionMode]::Decompress)
    $rawMs = New-Object System.IO.MemoryStream
    try {
        $gz.CopyTo($rawMs)
        $raw = $rawMs.ToArray()
    } finally {
        $gz.Dispose(); $inMs.Dispose(); $rawMs.Dispose()
    }

    $magic = [System.Text.Encoding]::ASCII.GetString($raw, 0, 8)
    if ($magic -ne "CPATCH1`0") {
        throw "Invalid CPATCH1 patch file."
    }

    $outMs = New-Object System.IO.MemoryStream
    try {
        $pos = 8
        $end = $raw.Length
        while ($pos -lt $end) {
            $op = $raw[$pos]; $pos++
            if ($op -eq 0) {
                $len = [System.BitConverter]::ToInt32($raw, $pos); $pos += 4
                $outMs.Write($raw, $pos, $len)
                $pos += $len
            } elseif ($op -eq 1) {
                $srcOff = [System.BitConverter]::ToInt32($raw, $pos); $pos += 4
                $len = [System.BitConverter]::ToInt32($raw, $pos); $pos += 4
                $outMs.Write($Src, $srcOff, $len)
            } else {
                throw "Unknown CPATCH1 opcode: $op"
            }
        }
        return ,$outMs.ToArray()
    } finally {
        $outMs.Dispose()
    }
}

function Resolve-CaptiveDir([string]$InputPath) {
    if ([string]::IsNullOrWhiteSpace($InputPath)) {
        $local = Join-Path $PSScriptRoot "CAPTIVE"
        if (Test-Path (Join-Path $local "CAPPO.EXE")) { return (Resolve-Path $local).Path }
        if (Test-Path (Join-Path $PSScriptRoot "CAPPO.EXE")) { return $PSScriptRoot }
        Write-Host ""
        Write-Host "Please enter or drag-and-drop your original Captive DOS folder (containing CAPPO.EXE or CAPTIVE\):" -ForegroundColor Cyan
        $InputPath = (Read-Host "Folder path").Trim('"').Trim()
    } else {
        $InputPath = $InputPath.Trim('"').Trim()
    }
    if (-not (Test-Path $InputPath)) {
        throw "Path does not exist: $InputPath"
    }
    $resolved = (Resolve-Path $InputPath).Path
    if (Test-Path (Join-Path $resolved "CAPPO.EXE")) { return $resolved }
    $sub = Join-Path $resolved "CAPTIVE"
    if (Test-Path (Join-Path $sub "CAPPO.EXE")) { return $sub }
    throw "CAPPO.EXE was not found in '$resolved' or '$sub'."
}

Write-Host "============================================================" -ForegroundColor Green
Write-Host "  Captive (PC-DOS v1.09) Simplified Chinese Patch Installer" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green

$manifestPath = Join-Path $PSScriptRoot "manifest.json"
$manifest = Get-Content -Path $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$gameDir = Resolve-CaptiveDir $GamePath
$backupDir = Join-Path $gameDir "_orig_backup"

Write-Host "Target directory: $gameDir" -ForegroundColor Yellow
Write-Host "Verifying original files and computing patches..."

$staged = @()
$toBackup = @()

foreach ($entry in $manifest.entries) {
    $rel = $entry.path -replace '/', '\'
    $dest = Join-Path $gameDir $rel
    $bkp = Join-Path $backupDir $rel

    if ($entry.mode -eq "copy_new") {
        $payloadPath = Join-Path $PSScriptRoot ($entry.source_file -replace '/', '\')
        $data = [System.IO.File]::ReadAllBytes($payloadPath)
        $digest = Get-BytesSha256 $data
        if ($digest -ne $entry.target_sha256) {
            throw "Corrupted patch payload: $($entry.source_file)"
        }
        if ((Test-Path $dest) -and -not (Test-Path $bkp)) {
            $toBackup += ,@($dest, $bkp)
        }
        $staged += ,@($dest, $data, $rel, $digest)
        continue
    }

    $srcFile = if (Test-Path $bkp) { $bkp } else { $dest }
    if (-not (Test-Path $srcFile)) {
        throw "Missing original game file: $srcFile"
    }
    $origBytes = [System.IO.File]::ReadAllBytes($srcFile)
    $origSha = Get-BytesSha256 $origBytes
    if ($origSha -ne $entry.orig_sha256) {
        throw "SHA-256 mismatch for '$rel'!`n  Expected original Captive DOS v1.09: $($entry.orig_sha256)`n  Actual:                              $origSha"
    }
    if (-not (Test-Path $bkp)) {
        $toBackup += ,@($dest, $bkp)
    }

    $baseBytes = $origBytes
    if ($entry.mode -eq "unlzexe_patch") {
        Write-Host "  Unpacking original LZ91 CAPPO.EXE locally..."
        $baseBytes = Expand-Lzexe91 $origBytes
        $unpSha = Get-BytesSha256 $baseBytes
        if ($unpSha -ne $entry.unpacked_sha256) {
            throw "Unpacked CAPPO.EXE SHA-256 mismatch ($unpSha)."
        }
    }

    $patchPath = Join-Path $PSScriptRoot ($entry.patch_file -replace '/', '\')
    $patchBytes = [System.IO.File]::ReadAllBytes($patchPath)
    $patched = Invoke-CPatch1 $baseBytes $patchBytes
    $newSha = Get-BytesSha256 $patched
    if ($newSha -ne $entry.target_sha256) {
        throw "Post-patch SHA-256 verification failed for '$rel'."
    }
    $staged += ,@($dest, $patched, $rel, $newSha)
}

Write-Host "Backing up original files to $backupDir ..."
foreach ($pair in $toBackup) {
    $src = $pair[0]; $bkp = $pair[1]
    $parent = Split-Path -Parent $bkp
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    Copy-Item -Path $src -Destination $bkp -Force
}

Write-Host "Applying verified Chinese patch files..."
foreach ($item in $staged) {
    $dest = $item[0]; $bytes = $item[1]; $rel = $item[2]; $digest = $item[3]
    $parent = Split-Path -Parent $dest
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    [System.IO.File]::WriteAllBytes($dest, $bytes)
    Write-Host ("  [OK] {0,-22} {1,8} bytes  sha256:{2}" -f $rel, $bytes.Length, $digest.Substring(0, 12)) -ForegroundColor Green
}

$parentDir = Split-Path -Parent $gameDir
$folderName = Split-Path -Leaf $gameDir
if ($folderName -ieq "CAPTIVE" -and ($parentDir -ine $PSScriptRoot)) {
    foreach ($helper in @("dosbox-x.conf", "README_中文.txt")) {
        $srcHelper = Join-Path $PSScriptRoot $helper
        if (Test-Path $srcHelper) {
            Copy-Item -Path $srcHelper -Destination (Join-Path $parentDir $helper) -Force
        }
    }
    $batSrc = Get-ChildItem -Path $PSScriptRoot -Filter "*.bat" | Where-Object { $_.Name -like "*开始游戏*" } | Select-Object -First 1
    if ($batSrc) {
        Copy-Item -Path $batSrc.FullName -Destination (Join-Path $parentDir $batSrc.Name) -Force
    }
    Write-Host "DOSBox-X launcher & config copied to: $parentDir" -ForegroundColor Cyan
}

Write-Host ""
Write-Host "Done! All 12 files patched and SHA-256 verified." -ForegroundColor Green
Write-Host "Original files were backed up to: $backupDir" -ForegroundColor Gray
'''

INSTALL_BAT = r"""@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0apply_patch.ps1" "%~1"
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
    echo Patch installation failed (exit code %RC%).
) else (
    echo Patch installation completed successfully!
)
pause
exit /b %RC%
"""


def build_release_zip(orig_dir: Path, zh_dir: Path, out_zip: Path, version: str) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    stage = out_zip.parent / "_patch_stage"
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "patches").mkdir(parents=True)
    (stage / "files").mkdir(parents=True)

    manifest = {
        "name": "Captive (PC-DOS v1.09) Simplified Chinese Localization Patch",
        "version": version,
        "format": "CPATCH1",
        "entries": [],
    }

    try:
        for rel, mode, patch_name in PATCH_TARGETS:
            orig_path = orig_dir / rel
            zh_path = zh_dir / rel
            orig_bytes = orig_path.read_bytes()
            zh_bytes = zh_path.read_bytes()

            entry = {
                "path": rel,
                "mode": mode,
                "orig_sha256": sha256_bytes(orig_bytes),
                "target_sha256": sha256_bytes(zh_bytes),
                "patch_file": f"patches/{patch_name}",
            }
            if mode == "unlzexe_patch":
                base_bytes = unpack(orig_bytes)
                count = struct.unpack_from("<H", base_bytes, 6)[0]
                if count != 172:
                    raise ValueError(f"Unexpected CAPPO.EXE relocation count: {count}")
                entry["unpacked_sha256"] = sha256_bytes(base_bytes)
            else:
                base_bytes = orig_bytes

            patch_gz = create_delta(base_bytes, zh_bytes)
            # Immediate round-trip verification
            if apply_delta(base_bytes, patch_gz) != zh_bytes:
                raise AssertionError(f"Delta round-trip mismatch on {rel}")
            (stage / "patches" / patch_name).write_bytes(patch_gz)
            manifest["entries"].append(entry)
            print(f"  delta {rel:22s}: {len(patch_gz):6,d} B (target {len(zh_bytes):7,d} B)")

        for rel, payload_rel in ORIGINAL_NEW_FILES:
            zh_bytes = (zh_dir / rel).read_bytes()
            (stage / payload_rel).write_bytes(zh_bytes)
            manifest["entries"].append({
                "path": rel,
                "mode": "copy_new",
                "source_file": payload_rel,
                "target_sha256": sha256_bytes(zh_bytes),
            })
            print(f"  new   {rel:22s}: {len(zh_bytes):6,d} B (100% original)")

        (stage / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        (stage / "apply_patch.py").write_text(APPLY_PATCH_PY, encoding="utf-8", newline="\n")
        (stage / "apply_patch.ps1").write_text(APPLY_PATCH_PS1, encoding="utf-8-sig", newline="\r\n")
        (stage / "安装汉化补丁.bat").write_text(INSTALL_BAT, encoding="ascii", newline="\r\n")
        (stage / "dosbox-x.conf").write_text(CONFIG, encoding="ascii", newline="\n")
        (stage / "开始游戏.bat").write_text(LAUNCHER, encoding="ascii", newline="\r\n")
        (stage / "README_中文.txt").write_text(README, encoding="utf-8-sig", newline="\r\n")
        ofl = ROOT / "OFL-Fusion-Pixel.txt"
        if not ofl.is_file():
            ofl = ROOT / "assets/fonts/OFL.txt"
        if ofl.is_file():
            shutil.copy2(ofl, stage / "OFL-Fusion-Pixel.txt")

        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for item in sorted(stage.rglob("*")):
                if item.is_file():
                    zf.write(item, item.relative_to(stage).as_posix())

        zip_bytes = out_zip.read_bytes()
        print(f"\nCreated {out_zip.name}: {len(zip_bytes):,} bytes")
        print(f"SHA-256: {sha256_bytes(zip_bytes)}")
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Captive DOS ZH delta patch release zip.")
    parser.add_argument("--orig", type=Path, default=SOURCE, help="Original CAPTIVE directory")
    parser.add_argument("--zh", type=Path, default=ROOT / "dist/CAPTIVE", help="Built Chinese CAPTIVE directory")
    parser.add_argument("--version", default="v1.0.1", help="Release version tag")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "releases/Captive-DOS-ZH-Patch-v1.0.1.zip",
        help="Output zip path",
    )
    args = parser.parse_args()
    build_release_zip(args.orig.resolve(), args.zh.resolve(), args.output.resolve(), args.version)


if __name__ == "__main__":
    main()
