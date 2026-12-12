"""
momentum_tool.py
─────────────────
크로스플랫폼 모멘텀 추적 툴.

목적:
  "어떤 플랫폼에서 트렌드가 먼저 시작됐고, 어디서 퍼지고 있나?"
  → 선행 플랫폼 탐지 → 후속 플랫폼 예측 → 마케팅 타이밍 최적화

분석 로직:
  A) 첫 등장 플랫폼 기록 (fact_trend_first_seen, lead 판단용)
  B) 모멘텀 스코어 = 현재 주 / 3주 전 게시물 비중 (최근 3주 성장 배수)
  C) weeks_rising = 최근 3주 연속 상승 단계 수 (추세 지속성, 빈 주를 건너뛴 단계는 세지 않음)
  D) 교차 플랫폼 동시 상승 = 강한 기회 신호

출력:
  DataFrame: keyword, lead_platform, momentum_score, weeks_rising,
             is_cross_platform, opportunity_hint
"""

import sqlite3
import logging
from datetime import date, datetime, timezone

import pandas as pd

logger = logging.getLogger(__name__)

# 지속 상승 기준: 끊김 없는 3주 연속 상승(weeks_rising == 2) + 3주 전 대비 모멘텀 ≥ 1.5
# (analysis_agent 후보 선정과 decision_agent trend_shape 가 같은 함수를 쓴다)
SUSTAINED_WEEKS_RISING = 2
SUSTAINED_MOMENTUM     = 1.5

# 모멘텀 비교 기준 주의 게시물 하한 — 새 기준이 아니라 후보 하한(StatsTool.MIN_POST_COUNT)을 그대로 쓴다
from tools.analyze.stats_tool import StatsTool
MIN_POST_COUNT = StatsTool.MIN_POST_COUNT


def is_sustained(weeks_rising, momentum_score):
    """스칼라와 pandas Series 모두 받는다 (그래서 and 대신 &)."""
    return (weeks_rising >= SUSTAINED_WEEKS_RISING) & (momentum_score >= SUSTAINED_MOMENTUM)


def _week_gap(a: str, b: str) -> int:
    """ISO 주차 a → b 사이 주 수 ('2026-W47' → '2026-W48' = 1)."""
    da = date.fromisocalendar(*map(int, a.split("-W")), 1)
    db = date.fromisocalendar(*map(int, b.split("-W")), 1)
    return (db - da).days // 7


class MomentumTool:

    def __init__(self, db_path: str):
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _current_week(self) -> str:
        return datetime.now(tz=timezone.utc).strftime("%G-W%V")

    # ──────────────────────────────────────────
    # A. 첫 등장 플랫폼 기록 업데이트
    # ──────────────────────────────────────────
    def update_first_seen(self, current_week: str = None):
        """
        fact_sns_signals에서 is_new_keyword=1인 키워드를 fact_trend_first_seen에 기록.
        """
        week = current_week or self._current_week()

        with self._conn() as conn:
            new_sns = conn.execute("""
                SELECT platform_id, keyword, engagement_score as score
                FROM fact_sns_signals
                WHERE week=? AND is_new_keyword=1
            """, (week,)).fetchall()

            for row in new_sns:
                conn.execute("""
                    INSERT OR IGNORE INTO fact_trend_first_seen
                        (keyword, platform_id, first_seen_week, initial_score)
                    VALUES (?, ?, ?, ?)
                """, (row["keyword"], row["platform_id"], week, row["score"]))

    # ──────────────────────────────────────────
    # B. 최근 3주 추세 기반 모멘텀 스코어
    # ──────────────────────────────────────────
    def compute_momentum(self, current_week: str = None) -> pd.DataFrame:
        """
        현재 주(current_week)를 포함한, 데이터가 존재하는 최근 3개 주차를 기준으로
        키워드별 상승 추세를 계산한다.

        momentum_score = 현재 주 게시물 비중 / 3주 전 게시물 비중 (최근 3주 성장 배수)
        weeks_rising   = 최근 3주 연속 상승 단계 수 (0~2, 2면 계속 상승)

        반환 컬럼: week, keyword, lead_platform, momentum_score, weeks_rising,
                  current_score, window_start_score, is_cross_platform,
                  platforms_active, opportunity_hint
        """
        week = current_week or self._current_week()

        with self._conn() as conn:
            # 현재 주 이하 모든 주차의 키워드별 플랫폼 합산 engagement
            sns_all = pd.read_sql("""
                SELECT week, keyword,
                       SUM(post_count) AS posts,
                       COUNT(DISTINCT platform_id) AS n_platforms
                FROM fact_sns_signals
                WHERE week <= ?
                GROUP BY week, keyword
            """, conn, params=(week,))

            # 현재 주 키워드별 최상위 플랫폼
            lead_rows = pd.read_sql("""
                SELECT keyword, platform_id, engagement_score
                FROM fact_sns_signals
                WHERE week=?
                ORDER BY keyword, engagement_score DESC
            """, conn, params=(week,))

        if sns_all.empty:
            return pd.DataFrame()

        # 품질 검사 하한 미달 주차는 비교 주차에서 뺀다 (stats_tool z 기준선과 같은 기준)
        from tools.quality.data_quality import sns_failed_weeks
        sns_all = sns_all[~sns_all["week"].isin(sns_failed_weeks(self.db_path) - {week})]

        # 수집량 변화(검색어 추가·일간 수집·해시태그 수량 조정)에 흔들리지 않도록
        # 게시물 수를 그 주 전체 키워드 게시물 수 대비 비중으로 바꿔 추세를 본다 (stats_tool z 와 같은 기준).
        # engagement(조회·좋아요) 비중은 쓰지 않는다: 플랫폼마다 게시물당 조회 규모가 달라서,
        # 플랫폼 구성이 바뀌면(W47 TikTok 72% → W49 YouTube 65%) 관심이 늘지 않은 키워드도 비중이 오른다.
        week_total = sns_all.groupby("week")["posts"].transform("sum")
        sns_all["share"] = sns_all["posts"] / week_total.where(week_total > 0, 1)

        # 키워드별 최상위 플랫폼 / 활성 플랫폼
        lead_map: dict[str, str] = {}
        active_map: dict[str, set] = {}
        for _, r in lead_rows.iterrows():
            lead_map.setdefault(r["keyword"], r["platform_id"])
            active_map.setdefault(r["keyword"], set()).add(r["platform_id"])

        results = []
        for keyword, grp in sns_all.groupby("keyword"):
            grp = grp.sort_values("week")
            # 현재 주 데이터 없으면 추세 판단 불가
            if week not in set(grp["week"]):
                continue

            # 데이터가 있는 최근 3개 주차 (현재 주 포함)
            recent = grp.tail(3)
            eng = recent["share"].tolist()

            window_start = float(eng[0])
            current_eng  = float(eng[-1])
            # 비교 기준 주 게시물이 하한(이번 주 후보 하한과 같은 MIN_POST_COUNT) 미만이면 배수를 내지 않는다:
            # 1건 → 14건처럼 수집이 적던 주의 1~4건이 기준이 되면 배수가 크게 부풀어
            # 평소보다 덜 언급된 키워드(W50 bakuchiol z -0.48, 1→13→14건, 6.49배)도 지속 상승이 됐다.
            # 기준 주가 0건일 때처럼 0.0 으로 둔다. (2026-W50부터 적용, W21·W27 은 이전 기준 결과 유지)
            start_posts = int(recent["posts"].iloc[0])
            momentum = (round(current_eng / window_start, 2)
                        if window_start > 0 and start_posts >= MIN_POST_COUNT else 0.0)

            # 연속 상승 단계 수 (상승 끊기면 리셋)
            # 바로 다음 ISO 주차로 이어진 단계만 센다. 수집이 빈 주를 건너뛰면(W41→W45) 연속이 아니다.
            wks = recent["week"].tolist()
            weeks_rising = 0
            for i in range(1, len(eng)):
                if _week_gap(wks[i - 1], wks[i]) == 1 and eng[i] > eng[i - 1]:
                    weeks_rising += 1
                else:
                    weeks_rising = 0

            platforms_active = active_map.get(keyword, set())
            is_cross = 1 if len(platforms_active) >= 2 else 0
            lead_platform = lead_map.get(keyword)

            # 기회 힌트 (최근 3주 추세 기반)
            if is_cross and weeks_rising >= 2 and momentum >= 1.5:
                hint = "cross_platform_breakout"
            elif lead_platform == "tiktok" and weeks_rising >= 2:
                hint = "tiktok_leading"
            elif weeks_rising >= 1:
                hint = "rising"
            else:
                hint = "monitoring"

            results.append({
                "week":               week,
                "keyword":            keyword,
                "lead_platform":      lead_platform,
                "momentum_score":     momentum,
                "weeks_rising":       weeks_rising,
                "current_score":      round(current_eng, 1),
                "window_start_score": round(window_start, 1),
                "is_cross_platform":  is_cross,
                "platforms_active":   list(platforms_active),
                "opportunity_hint":   hint,
            })

        out = pd.DataFrame(results)
        if out.empty or "momentum_score" not in out.columns:
            return out
        return out.sort_values("momentum_score", ascending=False)

    # ──────────────────────────────────────────
    # C. 아모레퍼시픽 브랜드 키워드 집중 분석
    # ──────────────────────────────────────────
    def compute_brand_momentum(self, current_week: str = None) -> pd.DataFrame:
        """
        아모레퍼시픽 브랜드 SNS 키워드 모멘텀.
        dim_brand의 sns_keywords 기반으로 필터링.
        """
        week = current_week or self._current_week()

        with self._conn() as conn:
            brands = conn.execute(
                "SELECT brand_id, brand_name_en, sns_keywords FROM dim_brand"
            ).fetchall()

            sns_all = pd.read_sql("""
                SELECT week, platform_id, keyword, engagement_score, growth_rate
                FROM fact_sns_signals
                ORDER BY keyword, week
            """, conn)

        if sns_all.empty:
            return pd.DataFrame()

        import json
        results = []
        for brand in brands:
            try:
                brand_kws = json.loads(brand["sns_keywords"] or "[]")
            except Exception:
                brand_kws = []

            for kw in brand_kws:
                matches = sns_all[sns_all["keyword"].str.contains(
                    kw.lower().replace(" ", "_"), case=False, na=False
                )]
                if matches.empty:
                    continue

                cur = matches[matches["week"] == week]
                if cur.empty:
                    continue

                for _, row in cur.iterrows():
                    results.append({
                        "week":            week,
                        "brand_id":        brand["brand_id"],
                        "brand_name":      brand["brand_name_en"],
                        "keyword":         row["keyword"],
                        "platform_id":     row["platform_id"],
                        "engagement_score": row["engagement_score"],
                        "growth_rate":     row["growth_rate"],
                    })

        return pd.DataFrame(results)
