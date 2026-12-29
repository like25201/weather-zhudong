"""瓜瓜 2026-12-29 21:11 裁決第 1 點：不另加「低溫提醒」小卡，但九種狀態每一種，
持續低溫／輻射冷卻只要成立，圖卡（主標或依據行）與文字版都至少要出現一次，不得被主標佔走而擠掉。
資料全是假的（evening_states.py）。"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(__file__))
from evening_states import NINE, state
import verdict

LASTING = "竹東自 12月28日 21 時起已約 9 小時在 13° 以下、預計到 12月30日 9 時、整段約 36 小時"
RADIATIVE = "清晨有輻射冷卻：晴、風速 1 m/s、露點 8°"


def shown(v):
    return v["head"] + "｜" + v["basis"]


class ColdNotesEveryState(unittest.TestCase):
    def check(self, extra, must):
        for n, (_, title, kw) in NINE.items():
            card = {**state(**kw)[0], **extra}
            v = verdict.judge(card)
            text = shown(v)
            for word in must:
                with self.subTest(n=n, title=title, extra=sorted(extra), word=word):
                    self.assertIn(word, text)

    def test_lasting_shown_in_every_state(self):
        # 持續低溫成立：主標升「低溫持續…」，依據行寫時數與預計回溫
        self.check({"lasting": LASTING}, ["已約 9 小時", "整段約 36 小時"])

    def test_radiative_shown_in_every_state(self):
        # 輻射冷卻成立：不論主標被降雨、轉冷、炎熱等佔走，依據行都寫輻射冷卻與三項依據
        self.check({"radiative": RADIATIVE}, ["輻射冷卻", "風速 1 m/s", "露點 8°"])

    def test_both_shown_in_every_state(self):
        self.check({"lasting": LASTING, "radiative": RADIATIVE},
                   ["已約 9 小時", "整段約 36 小時", "輻射冷卻", "露點 8°"])

    def test_with_active_alert_and_cold_level(self):
        # 特報生效、台北達寒流時主標給特報／寒流，持續低溫與輻射冷卻仍在依據行
        extra = {"lasting": LASTING, "radiative": RADIATIVE,
                 "alert": {"state": "active", "color": "橙色", "home": "竹東在內", "until": "12/30 10 時"},
                 "taipei_low": 9}
        self.check(extra, ["整段約 36 小時", "輻射冷卻", "露點 8°"])

    def test_text_version_keeps_lasting(self):
        # 文字版（圖卡失敗時傳的）：持續低溫有自己一行，不受主標影響
        temps = [(f"2026-12-{d}T{h:02d}:00:00+08:00", 12 if (d, h) < (30, 12) else 16)
                 for d in (28, 29, 30) for h in range(0, 24, 3) if (d, h) >= (28, 21)]
        card, text, _ = state(**{**NINE[2][2], "lasting_temps": temps})
        self.assertTrue(card.get("lasting"))
        if card.get("lasting"):
            self.assertIn("低溫持續：", text)
            self.assertIn(card["lasting"].split("、")[0], shown(card["verdict"]))


if __name__ == "__main__":
    unittest.main()
