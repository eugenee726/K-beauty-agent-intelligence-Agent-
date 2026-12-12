"""
지속 상승(모멘텀) 판정이 게시물 비중 기준인지 확인한다.

실행: python -m unittest discover tests
"""
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from tools.analyze.momentum_tool import MomentumTool, is_sustained

WEEKS = ["2026-W47", "2026-W48", "2026-W49"]


def _db(dir_path, rows):
    """rows: (week, platform, keyword, post_count, engagement)"""
    path = os.path.join(dir_path, "test.db")
    c = sqlite3.connect(path)
    with c:
        c.execute("""CREATE TABLE fact_sns_signals
                     (week TEXT, platform_id TEXT, keyword TEXT,
                      post_count INTEGER, engagement_score REAL, is_new_keyword INTEGER DEFAULT 0)""")
        c.executemany("INSERT INTO fact_sns_signals (week, platform_id, keyword, post_count, engagement_score) "
                      "VALUES (?,?,?,?,?)", rows)
    c.close()
    return path


class MomentumShareTest(unittest.TestCase):

    def _momentum(self, rows):
        # Windows 에서는 열린 SQLite 파일을 지울 수 없어 정리 오류는 무시한다
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        path = _db(tmp.name, rows)
        with mock.patch("tools.quality.data_quality.sns_failed_weeks", return_value=set()):
            df = MomentumTool(path).compute_momentum(WEEKS[-1])
        return df.set_index("keyword")

    def test_platform_mix_shift_is_not_sustained(self):
        """게시물 비중은 그대로인데 조회가 큰 플랫폼 몫만 커진 키워드 → 지속 상승 아님 (W49 serum 사례)."""
        rows = []
        for i, w in enumerate(WEEKS):
            yt_eng = [100, 1_000, 10_000][i]          # YouTube 반응량만 급증 (일간 수집 시작)
            rows += [
                (w, "youtube", "serum", 10, yt_eng),
                (w, "youtube", "other", 90, yt_eng),
                (w, "tiktok",  "other", 50, 50_000),  # TikTok 반응량은 그대로, serum 없음
            ]
        m = self._momentum(rows).loc["serum"]
        self.assertFalse(bool(is_sustained(m["weeks_rising"], m["momentum_score"])))

    def test_rising_post_share_is_sustained(self):
        """게시물 비중이 3주 연속 오르고 1.5배 이상 → 지속 상승 (W49 pdrn 사례)."""
        rows = []
        for i, w in enumerate(WEEKS):
            rows += [
                (w, "youtube", "pdrn",  [5, 10, 20][i], 1_000),
                (w, "tiktok",  "pdrn",  1, 1_000),
                (w, "youtube", "other", 100, 1_000),
            ]
        m = self._momentum(rows).loc["pdrn"]
        self.assertEqual(m["weeks_rising"], 2)
        self.assertGreaterEqual(m["momentum_score"], 1.5)
        self.assertTrue(bool(is_sustained(m["weeks_rising"], m["momentum_score"])))

    def test_total_volume_growth_alone_is_not_sustained(self):
        """수집량만 4배가 되고 비중은 그대로 → 지속 상승 아님."""
        rows = []
        for i, w in enumerate(WEEKS):
            k = [1, 2, 4][i]
            rows += [(w, "youtube", "toner", 10 * k, 500 * k),
                     (w, "youtube", "other", 90 * k, 500 * k)]
        m = self._momentum(rows).loc["toner"]
        self.assertAlmostEqual(m["momentum_score"], 1.0)
        self.assertFalse(bool(is_sustained(m["weeks_rising"], m["momentum_score"])))

    def test_tiny_window_start_is_not_sustained(self):
        """비교 기준 주가 하한(5건) 미만 → 배수를 내지 않음 (W50 bakuchiol 1→13→14건 사례)."""
        rows = []
        for i, w in enumerate(WEEKS):
            rows += [(w, "youtube", "bakuchiol", [1, 13, 14][i], 500),
                     (w, "youtube", "other", [3000, 8000, 8000][i], 500)]
        m = self._momentum(rows).loc["bakuchiol"]
        self.assertEqual(m["weeks_rising"], 2)              # 비중은 계속 올랐지만
        self.assertEqual(m["momentum_score"], 0.0)          # 기준 주 1건이라 배수 없음
        self.assertFalse(bool(is_sustained(m["weeks_rising"], m["momentum_score"])))

    def test_window_start_at_floor_keeps_momentum(self):
        """기준 주가 정확히 하한(5건)이면 배수를 그대로 계산 → 지속 상승."""
        rows = []
        for i, w in enumerate(WEEKS):
            rows += [(w, "youtube", "wrinkle", [5, 10, 20][i], 500),
                     (w, "youtube", "other", 1000, 500)]
        m = self._momentum(rows).loc["wrinkle"]
        self.assertGreaterEqual(m["momentum_score"], 1.5)
        self.assertTrue(bool(is_sustained(m["weeks_rising"], m["momentum_score"])))


if __name__ == "__main__":
    unittest.main()
