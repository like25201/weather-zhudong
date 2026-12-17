"""CI 韌性：apt 裝字型再慢，也不能拖垮整輪更新。

2026-12-11 19:50 事件（run 48776868397）：「安裝測試依賴」一步同時
pip 裝 Pillow＋apt 裝字型，apt 逾時 5 分鐘（平常約 19 秒），
環境裝一半（Pillow 有、字型沒有），unittest 硬失敗，該輪部署跳過。

保證：(1) Pillow 與字型拆成兩步、各自 continue-on-error＋逾時上限；
(2) 畫圖測試缺 Pillow 或缺任一用到的字重就跳過，不硬失敗。
本檔只做靜態檢查，不依賴 Pillow／字型，在任何環境都跑得過。
"""
import os, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class WorkflowInstallSplit(unittest.TestCase):
    def setUp(self):
        self.wf = read(".github/workflows/update.yml")
        self.test_at = self.wf.find("python -m unittest discover -s tests")
        self.assertGreater(self.test_at, -1)

    def test_pip_and_apt_are_separate_steps_before_unittest(self):
        # 沒有任何一行同時 pip 裝 Pillow 又 apt 裝字型（舊寫法就是這樣綁在一起）。
        for line in self.wf[:self.test_at].splitlines():
            if "pip install" in line and "fonts-noto-cjk" in line:
                self.fail(f"pip 與 apt 仍綁在同一步：{line.strip()}")
        pip_at = self.wf.find("pip install -q pillow")
        apt_at = self.wf.find("fonts-noto-cjk")
        self.assertGreater(pip_at, -1)
        self.assertGreater(apt_at, -1)
        self.assertLess(pip_at, self.test_at, "Pillow 必須在測試步驟之前")
        self.assertLess(apt_at, self.test_at, "字型必須在測試步驟之前")

    def test_apt_step_is_bounded_and_non_blocking(self):
        # 字型步驟：--no-install-recommends 減少下載量、timeout 上限、
        # continue-on-error——裝不到就跳過畫圖測試，不能擋部署。
        self.assertIn("--no-install-recommends fonts-noto-cjk", self.wf)
        apt_block = self.wf[self.wf.find("安裝測試依賴字型"):self.test_at]
        self.assertIn("continue-on-error: true", apt_block)
        self.assertIn("timeout", apt_block)


class DrawingTestGuards(unittest.TestCase):
    def test_morning_annotate_checks_font_not_just_pillow(self):
        # 事件當下硬失敗的型態：annotate_surface 會用到 Bold 字型，
        # 守衛必須同時檢查字型，不能只檢查 Pillow。
        src = read("tests/test_morning.py")
        at = src.find("def test_annotate_surface_counts")
        self.assertGreater(at, -1)
        guard = src[max(0, at - 200):at]
        self.assertIn('has_fonts("Bold")', guard)

    def test_render_tests_check_all_weights_used(self):
        morning = read("tests/test_morning.py")
        self.assertIn('has_fonts("Regular", "Bold")', morning)
        cooldown = read("tests/test_cooldown.py")
        for weight in ("Regular", "Bold"):
            self.assertIn(f'"{weight}"', cooldown)

    def test_only_installed_font_weights_in_scripts(self):
        # 正式環境只裝 fonts-noto-cjk（只有 Regular、Bold），沒有 Black／Medium
        d = os.path.join(os.path.dirname(__file__), "..", "scripts")
        for f in os.listdir(d):
            if f.endswith(".py"):
                for weight in ("Black", "Medium", "Light", "DemiLight", "Thin"):
                    self.assertNotIn(f'"{weight}"', read(f"scripts/{f}"), f"{f} {weight}")


if __name__ == "__main__":
    unittest.main()
