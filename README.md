# 《囚徒》（Captive DOS）简体中文汉化补丁

[![Release](https://img.shields.io/github/v/release/worldwordsziv-a11y/captive-dos-zh?style=flat-square)](https://github.com/worldwordsziv-a11y/captive-dos-zh/releases)
[![Target](https://img.shields.io/badge/Target-Captive%20PC--DOS%20v1.09-8A2BE2?style=flat-square)](#安装与使用普通玩家)
[![Engine](https://img.shields.io/badge/Engine-16--bit%20Real--Mode%20x86%20ASM-0078D6?style=flat-square)](#技术架构)
[![Translation](https://img.shields.io/badge/Translation-100%25%20%E9%9B%B6%E6%9C%BA%E7%BF%BB%E7%B2%BE%E8%AF%91-2EA44F?style=flat-square)](#汉化特色)
[![Font](https://img.shields.io/badge/Font-Fusion%20Pixel%2010px%20(OFL%201.1)-orange?style=flat-square)](OFL-Fusion-Pixel.txt)
[![License](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](LICENSE)
[![MadeBy](https://img.shields.io/badge/Made%20By-Gemini%20%E2%86%92%20GPT-74AA9C?style=flat-square)](#致谢与许可)

> 经典科幻第一人称地牢探索 RPG **《囚徒》（*Captive*, 1992 PC-DOS v1.09）** 的完整简体中文汉化补丁与开源逆向工程项目（*Complete Simplified Chinese Localization & 16-bit Real-Mode VGA Font Hook for Captive PC-DOS*）。
>
> **制作说明**：本项目由 **Gemini** 指挥 **GPT** 制作。



本项目采用 **纯 16-bit 实模式 x86 汇编原生中文渲染钩子 + 外置紧凑点阵字库（`ZHRES.DAT`）+ 无损图像/动画重编码 + 零依赖二进制差分补丁（`CPATCH1`）** 方案，在保持原版 DOS 16 位程序、存档格式、终端密码机制与 32 色 VGA 视觉风格原汁原味的前提下，实现全流程高质量简体中文体验。

> **⚠️ 版权声明（请先阅读）**：本仓库及 GitHub Releases 补丁包**不包含任何原版受版权保护的商业游戏代码、图像、动画或音频文件**（`CAPPO.EXE`、`*.PL5`、`*.ANM` 等）。官方 Release 仅分发 100% 原创自编文件（`ZHRES.DAT`、`INTRO.EXE`、补丁安装脚本与 DOSBox-X 配置）及面向原版的紧凑二进制差分补丁（总计约 34 KB）。使用前请自备合法拥有的原版 *Captive*（PC-DOS v1.09）。

---

## 📸 实机预览

| 中文 VGA 硬件配置（`INTRO.EXE`） | 开场法庭过场动画中文字幕（`.ANM`） |
| :---: | :---: |
| ![硬件配置界面](docs/screenshots/01_intro_setup.png) | ![开场过场动画](docs/screenshots/02_intro_cutscene.png) |

| 标题画面（保留原版标志 + 10px 制作表） | 全息星图与高清 `入轨`/`着陆`/`存档` 按钮 |
| :---: | :---: |
| ![标题画面](docs/screenshots/03_title_screen.png) | ![全息星图](docs/screenshots/04_holamap.png) |

| 机兵装备蓝图（`生命`/`能量`）与底栏属性 | 机兵技能与属性面板 |
| :---: | :---: |
| ![机兵装备蓝图](docs/screenshots/05_dungeon_hud.png) | ![机兵技能面板](docs/screenshots/06_droid_skills.png) |

| 暂停与声音设置菜单（144×114 对齐） | 存档槽管理界面 |
| :---: | :---: |
| ![暂停菜单](docs/screenshots/07_pause_menu.png) | ![存档界面](docs/screenshots/08_save_menu.png) |

| 基地商店与交易界面（v1.0.1 对齐修复） |
| :---: |
| ![商店界面](docs/screenshots/09_shop.png) |

---

## ✨ 汉化特色

- **100% 全量零机翻精译**：
  - 完整覆盖主程序 `CAPPO.EXE` 全部 **316 条文本记录**（含 204 条重定向文本、11 条定长 HUD 字段、3 条全息星图矢量标题、5 页配置菜单），以及标题制作表、轨道图标和 **7 段开场过场动画**（`TEST0/2/4/7/11/12/15.ANM`）。
  - 全作严格统一[术语表](translation/glossary.md)（如 `Droid` 译「机兵」、`Holamap` 译「全息星图」、`Trill` 译「特里尔」等），并在机兵蓝图中精准区分绿色 `完好度`（`HEALTH`，部件状态百分比）、红色 `生命值`（`HIT-POINTS`，耐久点数）与黄色 `能量流失`（`DRAINAGE`）。
  - 保留游戏内终端与密码门原有的英文字符/数字输入逻辑，完全兼容原版存档与攻略密码。
- **原生 16-bit 实模式 10×10 像素中文渲染引擎**：
  - 原版 `CAPPO.EXE` 为 LZEXE 0.91 压缩的 16 位 DOS 实模式程序，内置字模仅支持 `5×7` / `6×6` ASCII。
  - 本项目在无损解包后的 MZ 镜像尾部注入仅 **2,431 字节** 的纯 NASM 16 位实模式汇编模块（`src/cappo_zh_hook.asm`），峰值常规内存仍保留充足裕量。
  - 外置 `ZHRES.DAT`（12,296 字节）收录开源像素字体 **[Fusion Pixel 10px](https://github.com/TakWolf/fusion-pixel-font)** 全量 **446 个 10×10 汉字与标点字形（0 缺字）**，原生支持原版 32 色 VGA 调色板、阴影、粗体、条件分支与 `{VAR:00..2C}` 动态变量展开。
- **像素级 UI 对齐与小字可读性平衡**：
  - 精确按真实 `144×114` 内视口坐标重新排版所有菜单、确认框、商店列表、底栏物品检视、分割线与鼠标点击热区，并通过全自动像素重叠检测与实机截图验证。
  - 遵循低分辨率像素可读性原则：标题制作表与 `入轨`/`着陆`/`存档` 按钮以 9–10px 像素字体（加 1px 暗色描边）重绘；在 `ICONS.PL5` 空白区新增 9px 透明底 `生命`（绿字黑影）与 `能量`（黄字黑影）精灵并重定位描述符；仅对 5px 极窄顶框 `CAMERA` 保留原版锐利英文字素，避免缩字糊成色块。
- **从零重写的全中文 VGA 配置程序**：
  - 原版文本模式 `INTRO.EXE` 无法在纯 DOS 英文环境下显示中文；本项目用 16 位实模式汇编从零编写 `src/intro_zh.asm`（1,883 字节，内嵌 57 字形），在 VGA Mode 13h 下渲染全中文配置菜单，并经 **36/36 组 BDA `0000:04F0..04F4` 硬件配置组合矩阵** 验证与原版完全等价。

---

## 🚀 安装与使用（普通玩家）

### 适用版本校验
本补丁面向 **Captive（PC-DOS v1.09）** 原版（未修改的 LZ91 压缩 `CAPPO.EXE`，大小 `73,575` 字节，SHA-256：`7ec6e4e7759907eadaceac058666595ad869d62d877f1a8345f17a6815b7413d`）。安装器会自动完成全部 10 个原版文件的 SHA-256 校验，版本不符时不会破坏您的文件。

### Windows 一键安装（零依赖，无需 Python）
1. 准备好您的原版 `CAPTIVE` 游戏文件夹（内含 `CAPPO.EXE`、`CAPICS\`、`ANIMS\` 等）。
2. 前往右侧 **[Releases 页面](https://github.com/worldwordsziv-a11y/captive-dos-zh/releases)** 下载最新补丁包 `Captive-DOS-ZH-Patch-v1.0.1.zip`（约 35 KB）并解压。
3. **应用补丁**（任选其一）：
   - 将原版 `CAPTIVE` 文件夹直接**拖放到 `安装汉化补丁.bat` 图标上**；
   - 或把补丁文件放到 `CAPTIVE` 文件夹同级目录后直接双击 `安装汉化补丁.bat`。
4. 补丁程序会自动：
   - 将待修改的原版文件备份至 `CAPTIVE\_orig_backup\`（支持重复运行且不覆盖首次备份）；
   - 在本地无损解压原版 `CAPPO.EXE` 并应用二进制差分补丁，同步写入 `ZHRES.DAT` 与 `INTRO.EXE`；
   - 严格校验全部 12 个产出文件的 SHA-256，并在同级目录放置优化好的 `dosbox-x.conf` 与 `开始游戏.bat`。
5. 安装 [DOSBox-X](https://dosbox-x.com/) 后，双击 **`开始游戏.bat`** 即可游玩！

### Linux / macOS 安装
补丁包内附带零第三方依赖的跨平台脚本 `apply_patch.py`（仅需 Python 3 标准库）：
```bash
python3 apply_patch.py /path/to/CAPTIVE
```

### 游玩与 DOSBox-X 快捷键提示
- **首次硬件配置**：在中文 `《囚徒》系统配置` 界面依次按 **`1 → 1 → 1`**（选择 VGA、Sound Blaster 音效与音乐）。
- **鼠标控制**：左键点击游戏画面自动锁定并操控手形光标；按 **鼠标中键** 或 **`Ctrl+F10`** 释放鼠标回到桌面。
- **窗口与全屏**：默认 `surface + normal3x forced` 清晰等比 3× 窗口（规避 Windows 高分屏 OpenGL 抖动），按 **`Alt+Enter`** 一键切换全屏。
- **终端与密码输入**：在游戏内输入密码或终端字符时，请切换至英文键盘并关闭中文输入法。

---

## 🔧 技术架构

| 模块 | 实现文件 | 技术细节 |
| :--- | :--- | :--- |
| LZ91 解包器 | [`tools/unlzexe.py`](tools/unlzexe.py) | 纯 Python 实现 LZEXE 0.91 位流与重定位表还原（`CAPPO.EXE` 73,575 B → 145,330 B / 172 relocs） |
| 16-bit 汉化内核 | [`src/cappo_zh_hook.asm`](src/cappo_zh_hook.asm) | 追加 2,431 B 实模式代码段；启动加载 `ZHRES.DAT`；挂钩 `A75B`/`A78F`/`A955` 文本解释器与 `D31E`/`D343`/`D378` 星图矢量文字 |
| 无碰撞双字节编码 | [`tools/build_cappo_zh.py`](tools/build_cappo_zh.py) | 汉字编码 `0x10..0x1F` + `0x20..0xFE`；3 字节非零重定向令牌 `0x0F lo hi` 兼容原版 NUL 扫描表；6 项自动化校验器 [`tools/validate_translation.py`](tools/validate_translation.py) |
| 图像与过场重编码 | [`tools/pl5_codec.py`](tools/pl5_codec.py)、[`tools/build_pl5_zh.py`](tools/build_pl5_zh.py)、[`tools/build_anm_zh.py`](tools/build_anm_zh.py) | 23/23 `.PL5` 5-bitplan 字节级无损往返；7 组 `.ANM` 差分帧无损字幕重绘并完整保留原版脚本与调色板 |
| 独立中文配置程序 | [`src/intro_zh.asm`](src/intro_zh.asm)、[`tools/build_intro_zh.py`](tools/build_intro_zh.py) | 1,883 B 独立 VGA Mode 13h MZ 可执行文件，写入原版 BDA `0000:04F0..04F4` 硬件配置字节 |
| 零依赖差分补丁器 | [`tools/pack_patch_release.py`](tools/pack_patch_release.py) | `CPATCH1`（gzip 压缩 COPY/INSERT 指令流）+ PowerShell/Python 双端本地 LZ91 解包与双向 SHA-256 校验 |

---

## 📁 仓库目录结构

```text
captive-dos-zh/
├── README.md                    # 项目说明
├── CHANGELOG.md                 # 更新日志
├── LICENSE                      # 本项目原创代码与译文许可（MIT）
├── THIRD_PARTY_LICENSES.md      # 第三方字体、工具及原版版权声明
├── OFL-Fusion-Pixel.txt         # Fusion Pixel 10px 字体 SIL OFL 1.1 许可证
├── docs/
│   └── screenshots/             # 实机验证 2× 锐利截图
├── src/
│   ├── cappo_zh_hook.asm        # CAPPO.EXE 16-bit 实模式中文渲染与热区钩子（NASM）
│   ├── intro_zh.asm             # 独立中文 VGA 配置程序 INTRO.EXE 源码（NASM）
│   ├── stage4_vga_probe.asm     # 自动化实机渲染截图探针（Stage 4）
│   └── stage5_vga_probe.asm     # 自动化过场/配置矩阵测试探针（Stage 5）
├── translation/
│   ├── glossary.md              # 全作统一科幻/RPG 术语表
│   ├── format_codes_notes.md    # CAPPO 文本控制码与 {VAR:00..2C} 逆向文档
│   ├── strings_extracted.json   # 原始英文 316 条文本提取目录
│   ├── strings_zh.json          # 全量简体中文精译表（含布局注解与定长约束）
│   └── media_text_zh.json       # 标题画面、按钮图标与 7 段开场动画字幕译文
├── tools/
│   ├── unlzexe.py               # LZEXE 0.91 解包工具
│   ├── extract_cappo_text.py    # CAPPO.EXE 文本提取与段内定位脚本
│   ├── validate_translation.py  # 6 项译文/控制码/宽度/布局/字库自动化校验器
│   ├── build_cappo_zh.py        # 汇编注入与 ZHRES.DAT 编译器
│   ├── pl5_codec.py             # .PL5 位平面图像无损编解码器
│   ├── build_pl5_zh.py          # GAMESCRN.PL5 与 ICONS.PL5 局部重绘构建器
│   ├── anm_inspect.py           # .ANM 动画帧解析器
│   ├── build_anm_zh.py          # 7 组开场动画字幕无损重编码器
│   ├── build_intro_zh.py        # INTRO.EXE 字模嵌入与编译器
│   ├── build_all.py             # 一键全量构建完整可运行中文版目录
│   ├── pack_patch_release.py    # 版权纯净二进制差分补丁包生成器
│   ├── test_zh_render.py        # Unicorn 16-bit 机器码渲染与热区单元测试
│   ├── capture_cappo_zh.py      # DOSBox-X 实机界面自动化抓图验证
│   └── verify_stage5.py         # INTRO 36 组矩阵与开场实机自动化验证
└── releases/
    └── RELEASE_NOTES_v1.0.md    # Release 说明文档（zip 附件通过 GitHub Releases 分发）
```

---

## 🛠️ 从源码自行构建（开发者）

### 1. 准备依赖
- Python 3.10+，安装 `Pillow`（运行机器码单元测试还需 `unicorn`、`capstone`）：
  ```bash
  pip install pillow unicorn capstone
  ```
- [NASM](https://www.nasm.us/)（加入系统 `PATH`，或设置环境变量 `NASM=/path/to/nasm`）
- [Fusion Pixel 10px BDF](https://github.com/TakWolf/fusion-pixel-font/releases)（`v2026.11.10`）：将 `fusion-pixel-10px-monospaced-zh_hans.bdf` 与 `fusion-pixel-10px-proportional-latin.bdf` 放入 `assets/fonts/`
- 您自己合法拥有的原版 *Captive*（PC-DOS v1.09）`CAPTIVE/` 目录，通过环境变量指定：
  ```powershell
  $env:CAPTIVE_ORIG_DIR = "D:\path\to\original\CAPTIVE"
  ```

### 2. 一键全量编译、测试与打包补丁
```powershell
# 1) 全量解包、校验、编译 CAPPO.EXE / ZHRES.DAT / INTRO.EXE / PL5 / ANM 并输出至 dist/
python -B tools/build_all.py

# 2) 运行 Unicorn 16-bit 机器码渲染与点击热区自测
python -B tools/test_zh_render.py --machine-code

# 3) 生成零版权资产的 CPATCH1 二进制差分补丁包（releases/Captive-DOS-ZH-Patch-v1.0.1.zip）
python -B tools/pack_patch_release.py
```

---

## 🙏 致谢与许可

- **原版游戏**：*Captive*（1990 / 1992 PC-DOS）© Antony Crowther / Mindscape / TAG / Pete James。
- **像素中文字库**：[TakWolf/fusion-pixel-font](https://github.com/TakWolf/fusion-pixel-font)（Fusion Pixel 10px，SIL Open Font License 1.1）。
- **开源工具链**：[NASM](https://www.nasm.us/)、[DOSBox-X](https://dosbox-x.com/)、[Unicorn Engine](https://www.unicorn-engine.org/)、[Pillow](https://python-pillow.org/)。
- **汉化制作**：[@worldwordsziv-a11y](https://github.com/worldwordsziv-a11y)（由 **Gemini** 指挥 **GPT** 制作）

详细第三方许可与版权说明请参见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。
