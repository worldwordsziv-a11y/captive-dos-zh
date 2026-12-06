"""Package the standalone Chinese trainer edition from the localized release."""

import shutil

from build_all import LAUNCHER
from build_cappo_zh import ROOT, build

ARTIFACTS = ROOT / "build/cappo_trainer"
DIST = ROOT / "dist_trainer"

GUIDE = """《囚徒》（Captive DOS 1.09）简体中文修改器测试版

双击「开始游戏_修改器版.bat」。首次设置依次按 1、1、1，选择 VGA 和 Sound Blaster。

F8　开启或关闭无敌。开启时修复有核心的存活机兵并充满电。
　　无敌期间抵挡生命和状态伤害，持续补电，射击时保留已装填的弹药。
　　画面右下角显示「锁血」。空弹匣仍要装填，部件可照常拆装。
F9　修复存活机兵并充满电。手中空着或拿着金币时，拿到一叠 65,500 金币。
　　可把金币放进背包，或存入商店。商店界面或已有商店存款时，存款也补至 65,500。
F10　存活机兵各增加 10,000 经验、20 点灵巧／活力／智慧及 10 点各项技能。
　　 经验上限为 65,000，各项属性和技能上限为 250。

请在游戏主界面操作，每次松开按键后可再次触发。输入密码或名称、切换场景时按下的修改键会被忽略。
F8 开关只在本次游戏运行期间有效。使用 F6、F7 可照常读档、存档。
按 Ctrl+F10 或鼠标中键释放鼠标。密码和终端输入仍使用英文键盘。
"""


def main():
    clean = ROOT / "dist"
    build(ARTIFACTS, trainer=True)
    game = DIST / "CAPTIVE"
    shutil.copytree(clean / "CAPTIVE", game, dirs_exist_ok=True)
    for name in ("CAPPO.EXE", "ZHRES.DAT"):
        shutil.copyfile(ARTIFACTS / name, game / name)
    shutil.copyfile(clean / "dosbox-x.conf", DIST / "dosbox-x.conf")
    (DIST / "开始游戏_修改器版.bat").write_text(LAUNCHER, encoding="ascii", newline="\r\n")
    (DIST / "修改器说明.txt").write_text(GUIDE, encoding="utf-8-sig", newline="\r\n")
    print(f"Standalone trainer: {DIST}")


if __name__ == "__main__":
    main()
