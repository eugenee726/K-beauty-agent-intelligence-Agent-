"""
대시보드가 숨길 주차(HIDDEN_THROUGH 까지)와 분석 전 주차를 빼는지 확인한다.

실행: python -m unittest discover tests
"""
import sqlite3
import unittest

from tools.report.dashboard_builder import DashboardBuilder


class HiddenWeeksTest(unittest.TestCase):

    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.execute("CREATE TABLE fact_trend_insights (week TEXT)")
        self.conn.execute("CREATE TABLE fact_sns_signals (week TEXT, platform_id TEXT, engagement_score REAL)")
        self.conn.executemany("INSERT INTO fact_trend_insights VALUES (?)", [("2026-W41",), ("2026-W51",), ("2026-W52",)])
        self.conn.executemany("INSERT INTO fact_sns_signals VALUES (?, 'youtube', 10)",
                              [("2026-W16",), ("2026-W41",), ("2026-W45",), ("2026-W52",)])
        self.builder = DashboardBuilder(":memory:")
        # W53 은 일간 수집만 쌓이고 아직 분석 전인 주
        self.builder._dict_counts = {"2026-W16": {"youtube": 1}, "2026-W52": {"youtube": 5}, "2026-W53": {"youtube": 3}}

    def test_weeks_hides_early_weeks(self):
        self.assertEqual(self.builder._weeks(self.conn), ["2026-W51", "2026-W52"])

    def test_timeline_keeps_only_visible_and_analyzed_weeks(self):
        tl = self.builder._timeline(self.conn, "2026-W52")
        self.assertEqual([t["week"] for t in tl], ["2026-W45", "2026-W52"])

    def test_next_year_is_not_hidden(self):
        self.conn.execute("INSERT INTO fact_trend_insights VALUES ('2027-W01')")
        self.assertEqual(self.builder._weeks(self.conn)[-1], "2027-W01")

    def test_no_visible_weeks(self):
        self.assertEqual(self.builder._timeline(self.conn, None), [])


if __name__ == "__main__":
    unittest.main()
