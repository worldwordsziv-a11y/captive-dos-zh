# Third-Party Licenses & Attributions

## 1. Fusion Pixel Font (10px)
- Repository: https://github.com/TakWolf/fusion-pixel-font
- Version used: `v2026.11.10` (`fusion-pixel-10px-monospaced-zh_hans.bdf` & `fusion-pixel-10px-proportional-latin.bdf`)
- License: SIL Open Font License 1.1 (full text in [OFL-Fusion-Pixel.txt](OFL-Fusion-Pixel.txt))
- Used to generate the 10×10 Chinese bitmap atlas (`ZHRES.DAT`), standalone VGA setup font (`INTRO.EXE`), title credits (`GAMESCRN.PL5`), orbital action icons (`ICONS.PL5`), and intro cutscene subtitles (`ANIMS/TEST*.ANM`).

## 2. Build, Verification & Runtime Toolchain
- **NASM** (Netwide Assembler, 2-clause BSD): https://www.nasm.us/
- **DOSBox-X** (GPLv2): https://dosbox-x.com/
- **Pillow** (MIT-CMU), **Capstone** (BSD), **Unicorn Engine** (GPLv2): used strictly as offline Python development/verification tools.

## 3. Original Game Copyright Disclaimer
- *Captive* (PC-DOS, 1992) is © Antony Crowther / Mindscape / TAG / Pete James.
- No copyrighted retail game code, graphics, animations, music, or data files (`CAPPO.EXE`, `*.PL5`, `*.ANM`, etc.) are distributed in this repository or its GitHub Releases.
- The official release archive distributes only 100% original authored files (`ZHRES.DAT`, `INTRO.EXE`, installer scripts) and compact `CPATCH1` binary delta patches applied locally to the user's own legally obtained copy of *Captive* (PC-DOS v1.09).
