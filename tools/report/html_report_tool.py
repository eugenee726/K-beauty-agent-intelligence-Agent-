"""
html_report_tool.py
────────────────────
K-beauty Intelligence HTML 리포트 생성 툴.

3-Tab 구조:
  Tab 1. 트렌드 인사이트  — fact_trend_insights (키워드 × 브랜드·제품 × 경쟁 구도)
  Tab 2. 제품 전략        — fact_product_insights (전략 사분면 × VOC × 리테일)
  Tab 3. 방한 추천        — fact_inbound_picks (방한 관광객 추천 Top 15)

생성 결과: exports/kbeauty_report_{week}.html
"""

import html as _html
import json
import re
import sqlite3
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


def _action_html(text: str | None) -> str:
    """트렌드 제안('라벨: 내용' 줄들)을 줄마다 굵은 라벨로. 예전 한 줄 문장은 그대로."""
    lines = [l for l in (text or "").split("\n") if l.strip()]
    if len(lines) < 2:
        return " · " + _html.escape(text or "")
    out = []
    for l in lines:
        k, sep, v = l.partition(": ")
        out.append(f"<b>{_html.escape(k)}</b> {_html.escape(v)}" if sep else _html.escape(l))
    return "<br>" + "<br>".join(out)

# ── 기회 유형 / 전략 사분면 한국어 + 색상 매핑 ──
OPP_META = {
    # 현재 유형 (대화 점유 구도)
    "leader":      {"label": "우세", "color": "#d6336c", "bg": "#fbe9f0"},
    "contested":   {"label": "각축", "color": "#495057", "bg": "#f1f3f5"},
    "white_space": {"label": "공백", "color": "#868e96", "bg": "#f8f9fa"},
    # 과거 주차(AP 관점) 데이터 표시용
    "amplify":   {"label": "즉시 강화", "color": "#d6336c", "bg": "#fbe9f0"},
    "position":  {"label": "차별화",    "color": "#495057", "bg": "#f1f3f5"},
    "counter":   {"label": "대응 필요", "color": "#495057", "bg": "#f1f3f5"},
    "new_entry": {"label": "신규 진입", "color": "#868e96", "bg": "#f8f9fa"},
}
# 기회 유형 짧은 설명 (요약 카드용)
OPP_DESC = {
    "leader":      "한 브랜드가 언급 과반(3건↑) → 벤치마크·차별화",
    "contested":   "주인 없는 경쟁 → 먼저 각인시키는 쪽이 유리",
    "white_space": "K-뷰티 브랜드 언급 없음 → 소통 공백 / 제품 공백",
    "amplify":   "(과거 기준) 자사 제품 보유 + 지속 상승",
    "position":  "(과거 기준) 자사 제품 보유 + 경쟁 동반",
    "counter":   "(과거 기준) 자사 미보유 + 경쟁 선점",
    "new_entry": "(과거 기준) 자사 미보유 + 화이트스페이스",
}
CURRENT_OPP_TYPES = ("leader", "contested", "white_space")
QUAD_META = {
    "PUSH_NOW":    {"label": "PUSH NOW",   "color": "#d6336c", "bg": "#fbe9f0"},
    "FIX_AND_PUSH":{"label": "FIX & PUSH", "color": "#495057", "bg": "#f1f3f5"},
    "HOLD":        {"label": "HOLD",       "color": "#868e96", "bg": "#f8f9fa"},
    "MONITOR":     {"label": "MONITOR",    "color": "#adb5bd", "bg": "#f8f9fa"},
}
# 전략 사분면 짧은 설명 (요약 카드용)
QUAD_DESC = {
    "PUSH_NOW":     "긍정 + 별점 상승 → 즉시 집행",
    "FIX_AND_PUSH": "불만 신호(별점↓·부정↑) → 개선 후 강화",
    "HOLD":         "긍정이나 정체 → 유지·관찰",
    "MONITOR":      "그 외 → 관망",
}
# 브랜드 티어 배지 (영어 라벨)
TIER_META = {
    "international_luxury": {"label": "Intl Luxury",    "color": "#6a1b9a", "bg": "#f3e5f5"},
    "korean_luxury":       {"label": "Korean Luxury",  "color": "#8e24aa", "bg": "#f5e9fa"},
    "korean_premium":      {"label": "Korean Premium", "color": "#1565c0", "bg": "#e3f2fd"},
    "clinical_daily":      {"label": "Clinical Daily", "color": "#00838f", "bg": "#e0f7fa"},
    "korean_daily":        {"label": "Korean Daily",   "color": "#2e7d32", "bg": "#e8f5e9"},
    "korean_makeup":       {"label": "Korean Makeup",  "color": "#c2185b", "bg": "#fce4ec"},
}
# 트렌드 모양 (opportunity_type과 독립된 축)
SHAPE_META = {
    "sustained": {"label": "지속 상승", "color": "#d6336c", "bg": "#fbe9f0"},
    "spike":     {"label": "순간 급등", "color": "#495057", "bg": "#f1f3f5"},
    "emerging":  {"label": "신규 등장", "color": "#868e96", "bg": "#f8f9fa"},
    "steady":    {"label": "완만·정체", "color": "#adb5bd", "bg": "#f8f9fa"},
}

# 차트에서 제외할 광의어 (브랜드·성분·제품유형은 유지)
EXCLUDE_KEYWORDS = {
    "kbeauty", "k_beauty", "koreanbeauty", "korean_beauty",
    "koreanskincare", "korean_skincare", "kbeautyskincare",
    "skincare", "skincare_routine", "skincareroutine",
    "morning_routine", "night_routine", "routine",
    "beauty", "oliveyoung", "olive_young",
}

# 라인 차트용 색상 팔레트
LINE_COLORS = ["#d6336c"]  # 미니 차트는 강조색 하나로 통일


class HTMLReportTool:

    def __init__(self, db_path: str, export_dir: str):
        self.db_path    = db_path
        self.export_dir = Path(export_dir)
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # ──────────────────────────────────────────────────────
    # Tab 1: 트렌드 인사이트
    # ──────────────────────────────────────────────────────
    def _trend_tab(self, week: str) -> tuple[str, dict]:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT t.keyword, t.opportunity_type, t.z_score, t.momentum_score,
                       t.trend_shape, t.lead_platform, t.is_cross_platform,
                       t.ap_brand_ids, t.consumer_need, t.competitor_mentions,
                       t.insight_summary, t.action_rec,
                       s.post_count, s.engagement_score
                FROM fact_trend_insights t
                LEFT JOIN (
                    SELECT keyword, SUM(post_count) as post_count,
                           SUM(engagement_score) as engagement_score
                    FROM fact_sns_signals
                    WHERE week=? AND platform_id IN ('tiktok','youtube')
                    GROUP BY keyword
                ) s ON t.keyword = s.keyword
                WHERE t.week=?
                ORDER BY t.z_score DESC, s.post_count DESC
            """, (week, week)).fetchall()

            sns_rows = conn.execute("""
                SELECT keyword, platform_id, engagement_score
                FROM fact_sns_signals
                WHERE week=? AND platform_id IN ('tiktok','youtube')
                ORDER BY engagement_score DESC
            """, (week,)).fetchall()

            # 키워드 × 주차 합산 engagement (현재 주 이하 전체 — 미니차트용)
            trend_rows = conn.execute("""
                SELECT week, keyword, SUM(engagement_score) AS eng
                FROM fact_sns_signals
                WHERE week <= ? AND platform_id IN ('tiktok','youtube')
                GROUP BY week, keyword
            """, (week,)).fetchall()

            # SNS 근거 인용 (direct 만 — indirect 의 evidence 는 캡션 인용이 아니라 LLM 이 쓴 연결 이유)
            ev_rows = conn.execute("""
                SELECT keyword, match_type, evidence
                FROM fact_llm_insight_products
                WHERE week=? AND match_type='direct' AND evidence IS NOT NULL AND evidence != ''
                ORDER BY id
            """, (week,)).fetchall()

        # ── 막대 차트: 광의어 제외 후 top 12 ──
        filtered = [r for r in sns_rows if r["keyword"].lower() not in EXCLUDE_KEYWORDS]
        top_kws = list(dict.fromkeys(r["keyword"] for r in filtered))[:12]
        tiktok_scores  = [next((r["engagement_score"] for r in filtered if r["keyword"]==kw and r["platform_id"]=="tiktok"), 0) for kw in top_kws]
        youtube_scores = [next((r["engagement_score"] for r in filtered if r["keyword"]==kw and r["platform_id"]=="youtube"), 0) for kw in top_kws]
        bar_data = {"labels": top_kws, "tiktok": [round(v,0) for v in tiktok_scores], "youtube": [round(v,0) for v in youtube_scores]}

        # ── SNS 근거 인용 맵 (키워드별 direct 인용 최대 2건) ──
        ev_map: dict = {}
        for e in ev_rows:
            kw = e["keyword"]
            ev_map.setdefault(kw, [])
            if len(ev_map[kw]) < 2 and e["evidence"] not in ev_map[kw]:
                ev_map[kw].append(e["evidence"])

        # ── 키워드별 미니 차트: 발굴 시점부터 최대 5주(데이터 있는 주차 기준) ──
        MAX_MINI_WEEKS = 5
        eng_map: dict = {}  # {keyword: {week: eng}}
        for tr in trend_rows:
            eng_map.setdefault(tr["keyword"], {})[tr["week"]] = tr["eng"]
        # {canvas_id: {weeks, data, color}}  (카드 렌더 시 동일 id 사용)
        mini_charts: dict = {}
        for i, r in enumerate(rows):
            kw = r["keyword"]
            cid = f"mini_{i}"
            kw_weeks = sorted(eng_map.get(kw, {}).keys())     # 발굴 시점부터 오름차순
            kw_weeks = kw_weeks[-MAX_MINI_WEEKS:]             # 최근 최대 5개 주차
            series = [round(eng_map[kw][w], 0) for w in kw_weeks]
            mini_charts[cid] = {"weeks": kw_weeks, "data": series,
                                "color": LINE_COLORS[i % len(LINE_COLORS)]}

        # 트렌드 레이더: x = 모멘텀(로그), y = z-score(10 이상은 상단 고정), 크기 = 게시물 수
        radar = []
        for i, r in enumerate(rows):
            z = r["z_score"] or 0.0
            shp = SHAPE_META.get(r["trend_shape"] or "steady", SHAPE_META["steady"])
            radar.append({
                "kw": r["keyword"], "idx": i,
                "x": max(float(r["momentum_score"] or 0.0), 0.5),
                "y": min(z, 10.0), "z": round(z, 2),
                "posts": int(r["post_count"] or 0),
                "r": round(6 + min(int(r["post_count"] or 0), 60) ** 0.5 * 2.2, 1),
                "color": shp["color"], "shape": shp["label"],
                "opp": OPP_META.get(r["opportunity_type"] or "white_space", OPP_META["white_space"])["label"],
            })
        chart_data = {"radar": radar, "mini": mini_charts}

        # 기회 유형 / 트렌드 모양 카운트
        opp_counts = {}
        shape_counts = {}
        for r in rows:
            ot = r["opportunity_type"] or "unknown"
            opp_counts[ot] = opp_counts.get(ot, 0) + 1
            sh = r["trend_shape"] or "steady"
            shape_counts[sh] = shape_counts.get(sh, 0) + 1

        # 요약 카드 (클릭 = 해당 기회유형 필터, 같은 카드 재클릭 = 전체)
        # 현재 3개 유형은 항상, 과거(AP 관점) 유형은 해당 주차에 데이터가 있을 때만 표시
        shown = [ot for ot in OPP_META if ot in CURRENT_OPP_TYPES or opp_counts.get(ot)]
        summary_html = (f'<div style="display:grid;grid-template-columns:repeat({len(shown)},1fr);'
                        'gap:1rem;margin-bottom:1.2rem">')
        for ot in shown:
            meta = OPP_META[ot]
            cnt  = opp_counts.get(ot, 0)
            desc = OPP_DESC.get(ot, "")
            summary_html += f'''
            <div class="card oppcard" data-o="{ot}" onclick="filterOpp('{ot}')"
                 style="text-align:center;border-left:4px solid {meta["color"]};cursor:pointer;transition:box-shadow .15s">
              <div style="font-size:1.8rem;font-weight:700;color:{meta["color"]}">{cnt}</div>
              <div style="font-size:0.86rem;font-weight:600;color:#333;margin-top:2px">{meta["label"]}</div>
              <div style="font-size:0.72rem;color:#888;margin-top:5px;line-height:1.35">{desc}</div>
            </div>'''
        summary_html += '</div>'

        # 트렌드 모양 + 정렬: select 드롭다운
        shape_opts = '<option value="ALL">전체</option>'
        for sh, meta in SHAPE_META.items():
            cnt = shape_counts.get(sh, 0)
            if cnt == 0:
                continue
            shape_opts += f'<option value="{sh}">{meta["label"]} ({cnt})</option>'

        filter_html = f'''
        <div style="margin-bottom:1rem;display:flex;gap:1.2rem;flex-wrap:wrap;align-items:center">
          <label style="font-size:0.82rem;color:#555">트렌드 모양
            <select onchange="filterShape(this.value)" class="ctl-select">{shape_opts}</select>
          </label>
          <label style="font-size:0.82rem;color:#555">정렬
            <select onchange="sortCards(this.value)" class="ctl-select">
              <option value="z">Z-score 높은 순</option>
              <option value="mom">모멘텀 높은 순</option>
              <option value="eng">Engagement 높은 순</option>
            </select>
          </label>
          <span id="oppFilterTag" style="font-size:0.78rem;color:#d6336c;display:none">
            · 필터: <b id="oppFilterName"></b>
            <a onclick="filterOpp('ALL')" style="cursor:pointer;color:#999;text-decoration:underline;margin-left:4px">해제</a>
          </span>
        </div>'''
        summary_html += filter_html

        # 트렌드 레이더
        legend = " · ".join(
            f'<span style="color:{m["color"]}">●</span> {m["label"]}' for m in SHAPE_META.values())
        chart_html = f'''
        <div class="card">
          <h3 class="blk">트렌드 레이더</h3>
          <div class="muted" style="font-size:0.75rem;margin-bottom:0.6rem">
            가로 = 모멘텀(최근 3개 주차 성장 배수, 로그) · 세로 = z-score(평소 대비 급등, 10 이상은 맨 위) ·
            크기 = 게시물 수 · 색 = 트렌드 모양 ({legend}). 점을 누르면 아래 카드로 이동합니다.
          </div>
          <div style="position:relative;height:340px"><canvas id="radarChart"></canvas></div>
        </div>'''

        # 키워드 카드 목록
        cards_html = ""
        for i, r in enumerate(rows):
            ot   = r["opportunity_type"] or "white_space"
            meta = OPP_META.get(ot, OPP_META["white_space"])
            try:
                brands = json.loads(r["ap_brand_ids"] or "[]")
            except Exception:
                brands = []
            try:
                comps = json.loads(r["competitor_mentions"] or "{}")
            except Exception:
                comps = {}

            brand_badges = "".join(
                f'<span style="background:#f1f3f5;color:#495057;border-radius:12px;padding:2px 10px;font-size:0.78rem;margin:2px;display:inline-block" title="이 니즈에 맞는 제품 보유">{b.upper()}</span>'
                for b in brands
            )
            comp_badges = "".join(
                f'<span style="background:#fff;border:1px solid #dee2e6;color:#495057;border-radius:12px;padding:2px 10px;font-size:0.78rem;margin:2px;display:inline-block" title="캡션 언급">언급 {c}</span>'
                for c in list(comps.keys())[:3]
            )
            lead_icon  = "선행"
            cross_badge = '<span style="background:#f1f3f5;color:#495057;border-radius:12px;padding:2px 8px;font-size:0.75rem;margin-left:6px">TikTok·YouTube 동시</span>' if r["is_cross_platform"] else ""
            shape = r["trend_shape"] or "steady"
            shape_meta = SHAPE_META.get(shape, SHAPE_META["steady"])
            shape_badge = f'<span style="background:{shape_meta["bg"]};color:{shape_meta["color"]};border-radius:12px;padding:3px 12px;font-size:0.8rem;font-weight:600;margin-left:8px">{shape_meta["label"]}</span>'
            z_val  = f"{r['z_score']:.2f}" if r["z_score"] else "—"
            mom    = f"{r['momentum_score']:.1f}×" if r["momentum_score"] else "—"
            posts  = f"{int(r['post_count']):,}" if r["post_count"] else "—"

            need_html = (
                f'<div style="font-size:0.85rem;color:#444;margin-bottom:0.5rem">'
                f'<strong>소비자 니즈</strong> · {r["consumer_need"]}</div>'
            ) if r["consumer_need"] else ""

            # SNS 근거 인용 (direct 캡션 인용구)
            quotes = ev_map.get(r["keyword"], [])
            ev_html = ""
            if quotes:
                items = "".join(
                    f'<div style="font-size:0.78rem;color:#555;margin:2px 0;padding-left:0.5rem;border-left:2px solid #ddd">“{q}”</div>'
                    for q in quotes
                )
                ev_html = (
                    f'<div style="margin-bottom:0.5rem">'
                    f'<strong style="font-size:0.8rem">SNS 근거</strong>{items}</div>'
                )

            eng_cur = round(eng_map.get(r["keyword"], {}).get(week, 0), 0)
            z_sort   = r["z_score"] or 0
            mom_sort = r["momentum_score"] or 0

            cards_html += f'''
            <div class="card trend-card" id="card_{i}" data-opp="{ot}" data-shape="{shape}"
                 data-z="{z_sort}" data-mom="{mom_sort}" data-eng="{eng_cur}"
                 style="border-left:4px solid {meta["color"]}">
              <div style="display:flex;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;gap:0.5rem">
                <div>
                  <span style="font-size:1.1rem;font-weight:700">{r["keyword"]}</span>
                  <span style="background:{meta["bg"]};color:{meta["color"]};border-radius:12px;padding:3px 12px;font-size:0.8rem;font-weight:600;margin-left:8px">{meta["label"]}</span>
                  {shape_badge}
                  {cross_badge}
                </div>
                <div style="font-size:0.82rem;color:#666">
                  {lead_icon} {r["lead_platform"] or "—"} &nbsp;|&nbsp;
                  Z={z_val} &nbsp;|&nbsp; 모멘텀 {mom} &nbsp;|&nbsp; 포스트 {posts}건
                </div>
              </div>
              <div style="margin:0.6rem 0">{brand_badges}{comp_badges}</div>
              <div style="display:flex;gap:1rem;flex-wrap:wrap;align-items:flex-start">
                <div style="flex:1;min-width:240px">
                  <div style="font-size:0.85rem;color:#333;margin-bottom:0.5rem">
                    <strong style="color:{meta["color"]}">대화 점유</strong> · {r["insight_summary"] or ""}
                  </div>
                  {need_html}
                  {ev_html}
                  <div style="font-size:0.82rem;background:#f9f9f9;border-radius:8px;padding:0.6rem;color:#555">
                    <strong>제안</strong>{_action_html(r["action_rec"])}
                  </div>
                </div>
                <div style="width:240px;height:130px;flex-shrink:0">
                  <canvas id="mini_{i}"></canvas>
                </div>
              </div>
            </div>'''

        # 하단: 산식 & 선정 기준
        methodology_html = '''
        <div class="card" style="margin-top:1.5rem;background:#fafafa">
          <h3 class="blk">산식과 선정 기준</h3>
          <div style="font-size:0.8rem;color:#555;line-height:1.9">
            <div><strong>Engagement</strong> : TikTok 조회×0.3 + 좋아요×1.0 + 댓글×2.0 · YouTube 조회×0.2 + 좋아요×1.5 + 댓글×3.0</div>
            <div><strong>Z-score</strong> : (이번 주 engagement − 과거 주차 평균) ÷ 표준편차. 과거 데이터가 3개 주차 이상일 때 계산</div>
            <div><strong>모멘텀</strong> : 이번 주 ÷ 데이터가 있는 3번째 전 주차 게시물 비중</div>
          </div>
          <div style="font-size:0.8rem;color:#555;line-height:1.9;margin-top:0.8rem;border-top:1px solid #eee;padding-top:0.7rem">
            <strong>트렌드 키워드 선정</strong>
            <ol style="margin:0.3rem 0 0 1.2rem;padding:0;color:#666">
              <li>순간 급등(z ≥ 2.0) 또는 지속 상승(3개 주차 연속 상승 + 모멘텀 ≥ 1.5)</li>
              <li>광의어(kbeauty, routine 등)·브랜드명 제외 — 브랜드는 '브랜드 점유' 탭에서 따로 집계</li>
              <li>게시물 ≥ 5, 캡션 샘플 ≥ 3</li>
              <li>최대 10개 → LLM 인사이트(Sonnet) → 검증(규칙 + Opus 판정)</li>
            </ol>
          </div>
          <div style="font-size:0.8rem;color:#555;line-height:1.9;margin-top:0.8rem;border-top:1px solid #eee;padding-top:0.7rem">
            <strong>대화 점유(기회 유형)</strong> — 트렌드 캡션 전체에서 코드로 센 등록 브랜드 언급 기준<br>
            우세: 1위 브랜드 ≥ 30%, 2위의 2배 이상, 3건 이상 · 각축: 우세 브랜드 없음 · 공백: K-브랜드 언급 없음(맞는 제품이 있으면 소통 공백, 없으면 제품 공백)
          </div>
        </div>'''

        html = (summary_html + chart_html
                + f'<div id="trendCards">{cards_html}</div>'
                + methodology_html)
        return html, chart_data

    # ──────────────────────────────────────────────────────
    # Tab 2: 브랜드 점유
    # ──────────────────────────────────────────────────────
    def _brand_tab(self, week: str) -> tuple[str, dict]:
        from agents.decision_agent import DecisionAgent
        from tools.quality.insight_checks import _brand_key
        with self._conn() as conn:
            known = DecisionAgent._known_brand_map(conn)
            names, company = {}, {}
            for r in conn.execute("SELECT brand_id, brand_name_en, company FROM dim_brand"):
                names[r["brand_id"]] = r["brand_name_en"] or r["brand_id"]
                company[r["brand_id"]] = r["company"]
            ins = conn.execute("SELECT keyword, competitor_mentions FROM fact_trend_insights "
                               "WHERE week=? ORDER BY z_score DESC", (week,)).fetchall()
            ranked = conn.execute("""SELECT p.brand_id, COUNT(DISTINCT r.product_id) n
                                     FROM fact_retail_rankings r
                                     JOIN dim_product p ON p.product_id = r.product_id
                                     WHERE r.week=? AND r.platform_id LIKE 'oy_%'
                                     GROUP BY p.brand_id ORDER BY n DESC""", (week,)).fetchall()

        # 트렌드 × 브랜드 언급 (알려진 K-브랜드만)
        kws = [r["keyword"] for r in ins]
        matrix: dict = {}
        for r in ins:
            try:
                m = json.loads(r["competitor_mentions"] or "{}")
            except ValueError:
                m = {}
            if not isinstance(m, dict):
                continue
            for name, n in m.items():
                bid = known.get(_brand_key(name))
                if not bid:
                    continue
                try:
                    n = max(int(n), 1)
                except (TypeError, ValueError):
                    n = 1
                row = matrix.setdefault(bid, {})
                row[r["keyword"]] = row.get(r["keyword"], 0) + n
        totals = sorted(((b, sum(v.values())) for b, v in matrix.items()), key=lambda x: -x[1])
        all_mentions = sum(t for _, t in totals) or 1
        top = totals[:12]
        vmax = max((c for v in matrix.values() for c in v.values()), default=1)

        if top:
            head = "".join(f'<th style="text-align:center;font-size:0.75rem">{k.replace("_", " ")}</th>' for k in kws)
            body = ""
            for b, t in top:
                cells = ""
                for k in kws:
                    c = matrix[b].get(k, 0)
                    a = 0 if not c else 0.15 + 0.85 * c / vmax
                    fg = "#fff" if a > 0.55 else "#333"
                    cells += f'<td style="text-align:center;background:rgba(214,51,108,{a:.2f});color:{fg}">{c or ""}</td>'
                body += (f'<tr><td style="white-space:nowrap"><strong>{names.get(b, b)}</strong></td>{cells}'
                         f'<td style="text-align:center">{t}</td>'
                         f'<td style="text-align:center">{t / all_mentions:.0%}</td></tr>')
            heat_html = (
                '<div class="card" style="overflow-x:auto"><h3 class="blk">트렌드별 브랜드 언급</h3>'
                '<div class="muted" style="font-size:0.75rem;margin-bottom:0.6rem">이번 주 트렌드 캡션 샘플에서 언급된 '
                'K-뷰티 브랜드 상위 12개. 판매처·사람 이름·서구 브랜드는 제외. 진할수록 언급이 많음.</div>'
                f'<table><thead><tr><th>브랜드</th>{head}<th>합계</th><th>점유</th></tr></thead>'
                f'<tbody>{body}</tbody></table></div>')
        else:
            heat_html = '<div class="card muted">이번 주 트렌드 캡션에서 언급된 K-뷰티 브랜드가 없습니다.</div>'

        # 리테일(OY 랭킹) 등장 제품 수 — 브랜드·회사
        rk = [(r["brand_id"], r["n"]) for r in ranked]
        by_co: dict = {}
        for b, n in rk:
            co = company.get(b)
            if not co:
                continue
            entry = by_co.setdefault(co, [0, []])
            entry[0] += n
            entry[1].append(names.get(b, b))
        co_rows = sorted(((c, v[0], v[1]) for c, v in by_co.items()), key=lambda x: -x[1])[:8]
        co_html = "".join(
            f'<tr><td><strong>{c}</strong></td><td style="text-align:center">{n}</td>'
            f'<td class="muted" style="font-size:0.78rem">{", ".join(bs[:6])}{" …" if len(bs) > 6 else ""}</td></tr>'
            for c, n, bs in co_rows)
        retail_html = f'''
        <div class="grid2">
          <div class="card"><h3 class="blk">트렌드 대화 점유 (이번 주 트렌드 합산, %)</h3>
            <div style="position:relative;height:300px"><canvas id="shareChart"></canvas></div></div>
          <div class="card"><h3 class="blk">OY 랭킹 등장 제품 수 (브랜드 상위 12)</h3>
            <div style="position:relative;height:300px"><canvas id="retailChart"></canvas></div></div>
        </div>
        <div class="card" style="overflow-x:auto"><h3 class="blk">회사별 OY 랭킹 등장 제품 수</h3>
          <div class="muted" style="font-size:0.75rem;margin-bottom:0.6rem">회사 정보가 등록된 브랜드 기준. SNS 대화 점유와 리테일 존재감을 나란히 비교할 수 있습니다.</div>
          <table><thead><tr><th>회사</th><th>랭킹 제품</th><th>브랜드</th></tr></thead><tbody>{co_html}</tbody></table>
        </div>'''

        data = {
            "share": {"labels": [names.get(b, b) for b, _ in top[:10]],
                      "data": [round(t / all_mentions * 100, 1) for _, t in top[:10]]},
            "retail": {"labels": [names.get(b, b) for b, _ in rk[:12]], "data": [n for _, n in rk[:12]]},
        }
        return heat_html + retail_html, data

    # ──────────────────────────────────────────────────────
    # Tab 3: 제품·VOC (+ 방한 추천)
    # ──────────────────────────────────────────────────────
    def _product_tab(self, week: str) -> tuple[str, dict]:
        with self._conn() as conn:
            _cols = [r[1] for r in conn.execute("PRAGMA table_info(fact_product_insights)").fetchall()]
            _vsw = "pi.voc_source_week" if "voc_source_week" in _cols else "NULL AS voc_source_week"
            _vel = "pi.voc_velocity"  if "voc_velocity"  in _cols else "NULL AS voc_velocity"
            _rt  = "pi.rating_trend"  if "rating_trend"  in _cols else "NULL AS rating_trend"
            _tot = "pi.total_reviews" if "total_reviews" in _cols else "NULL AS total_reviews"
            rows = conn.execute(f"""
                SELECT pi.product_id, p.product_name_en, pi.brand_id, b.brand_name_en,
                       pi.brand_tier, pi.strategy_quad,
                       pi.oy_rank_orders, pi.oy_rank_korea, pi.sephora_rank,
                       pi.retail_score, pi.sentiment_pos, pi.sentiment_neg, pi.avg_rating,
                       {_vsw}, {_vel}, {_rt}, {_tot},
                       pi.pos_keywords, pi.neg_keywords, pi.needs_keywords,
                       pi.insight_summary, pi.action_rec,
                       p.oy_url, p.sephora_url
                FROM fact_product_insights pi
                JOIN dim_product p ON pi.product_id = p.product_id
                JOIN dim_brand   b ON pi.brand_id   = b.brand_id
                WHERE pi.week=?
                ORDER BY pi.strategy_quad, pi.sentiment_pos DESC NULLS LAST
            """, (week,)).fetchall()

        if not rows:
            return "<p style='padding:2rem;color:#666'>제품 인사이트 데이터 없음</p>", {}

        # 사분면 카운트
        quad_counts = {q: 0 for q in QUAD_META}
        for r in rows:
            q = r["strategy_quad"] or "MONITOR"
            quad_counts[q] = quad_counts.get(q, 0) + 1

        # 요약 사분면 카드 (클릭 = 필터, 재클릭 = 전체) + 설명
        summary_html = '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:1rem;margin-bottom:1.2rem">'
        for quad, meta in QUAD_META.items():
            cnt  = quad_counts.get(quad, 0)
            desc = QUAD_DESC.get(quad, "")
            summary_html += f'''
            <div class="card quadcard" data-q="{quad}" onclick="filterQuad('{quad}')"
                 style="text-align:center;border-left:4px solid {meta["color"]};cursor:pointer;transition:box-shadow .15s">
              <div style="font-size:1.8rem;font-weight:700;color:{meta["color"]}">{cnt}</div>
              <div style="font-size:0.86rem;font-weight:600;color:#333;margin-top:2px">{meta["label"]}</div>
              <div style="font-size:0.72rem;color:#888;margin-top:5px;line-height:1.35">{desc}</div>
            </div>'''
        summary_html += '</div>'

        # 검색 + 정렬 컨트롤
        control_html = '''
        <div style="margin-bottom:1rem;display:flex;gap:1rem;flex-wrap:wrap;align-items:center">
          <input id="prodSearch" type="text" placeholder="제품·브랜드 검색"
            oninput="searchProducts(this.value)"
            style="padding:7px 14px;border-radius:8px;border:1px solid #ddd;font-size:0.85rem;min-width:220px"/>
          <label style="font-size:0.82rem;color:#555">정렬
            <select onchange="sortProducts(this.value)" class="ctl-select">
              <option value="vel">리뷰 유입 많은 순</option>
              <option value="voc">VOC 긍정 높은 순</option>
              <option value="rating">평점 높은 순</option>
            </select>
          </label>
          <span id="quadFilterTag" style="font-size:0.78rem;color:#d6336c;display:none">
            · 필터: <b id="quadFilterName"></b>
            <a onclick="filterQuad('ALL')" style="cursor:pointer;color:#999;text-decoration:underline;margin-left:4px">해제</a>
          </span>
        </div>'''

        # 전략 산점도 (리뷰 유입 velocity × VOC 긍정도)
        scatter_pts = []
        for r in rows:
            quad = r["strategy_quad"] or "MONITOR"
            scatter_pts.append({
                "x": round(r["rating_trend"], 3) if r["rating_trend"] is not None else 0,
                "y": round(r["sentiment_pos"], 3) if r["sentiment_pos"] is not None else 0,
                "label": (r["product_name_en"] or r["product_id"] or "")[:30],
                "brand": r["brand_name_en"] or r["brand_id"] or "",
                "color": QUAD_META.get(quad, QUAD_META["MONITOR"])["color"],
                "hasVoc": r["sentiment_pos"] is not None,
            })
        scatter_html = '''
        <div class="card">
          <h3 class="blk">전략 분포 (별점 추세 × VOC 긍정도)</h3>
          <div class="muted" style="font-size:0.75rem;margin-bottom:0.6rem">
            가로 = 플랫폼 평균 별점의 주간 변화(0 기준) · 세로 = 리뷰 긍정 비율(0.65 기준) · 점 색 = 전략 분류.
            별점 추세가 없는 제품은 가로 0에 놓입니다.
          </div>
          <div style="position:relative;height:360px"><canvas id="quadScatter"></canvas></div>
        </div>'''

        # 제품 테이블 (브랜드 티어 + 부정 VOC 추가)
        table_html = '''
        <div class="card" style="overflow-x:auto">
        <table id="productTable">
        <thead><tr>
          <th>제품</th><th>브랜드</th><th>Tier</th><th>사분면</th>
          <th>리뷰유입</th><th>별점추세</th>
          <th>VOC 긍정</th><th>VOC 부정</th><th>OY주문</th><th>OY한국</th><th>전략 요약</th>
        </tr></thead><tbody>'''

        for r in rows:
            quad = r["strategy_quad"] or "MONITOR"
            meta = QUAD_META.get(quad, QUAD_META["MONITOR"])
            voc_pos = r["sentiment_pos"]
            voc_neg = r["sentiment_neg"]
            voc_pct = f"{voc_pos:.0%}" if voc_pos is not None else "—"
            neg_pct = f"{voc_neg:.0%}" if voc_neg is not None else "—"
            # 폴백(과거 주차 VOC) 표시
            vsw = r["voc_source_week"]
            stale_mark = (f'<br><span style="font-size:0.66rem;color:#e65100" title="이번 주 수집 실패, 과거 주차 VOC 사용">📅 {vsw} 기준</span>'
                          if (vsw and vsw != week and voc_pos is not None) else "")
            voc_color = ("#2e7d32" if (voc_pos or 0) >= 0.65 else "#e65100" if (voc_pos or 0) < 0.5 else "#555") if voc_pos is not None else "#aaa"
            neg_color = ("#b71c1c" if (voc_neg or 0) >= 0.3 else "#999") if voc_neg is not None else "#aaa"
            rating = f"⭐ {r['avg_rating']:.1f}" if r["avg_rating"] else "—"

            tier = r["brand_tier"] or ""
            tmeta = TIER_META.get(tier)
            tier_badge = (f'<span style="background:{tmeta["bg"]};color:{tmeta["color"]};border-radius:10px;padding:2px 8px;font-size:0.72rem;white-space:nowrap">{tmeta["label"]}</span>'
                          if tmeta else "—")

            name = (r["product_name_en"] or "")
            brand = r["brand_name_en"] or r["brand_id"] or "—"
            srch = f"{name} {brand}".lower()
            voc_v = voc_pos or 0
            vel_v = r["voc_velocity"] if r["voc_velocity"] is not None else 0

            # 리뷰 유입(velocity) 표시
            vel = r["voc_velocity"]
            if vel is None:
                vel_html = '<span style="color:#aaa">—</span>'
            elif vel > 0:
                vel_html = f'<span style="color:#2e7d32;font-weight:600">▲ +{vel:,}</span>'
            elif vel < 0:
                vel_html = f'<span style="color:#b71c1c">▼ {vel:,}</span>'
            else:
                vel_html = '<span style="color:#999">0</span>'
            # 별점 추세
            rt = r["rating_trend"]
            if rt is None:
                rt_html = '<span style="color:#aaa">—</span>'
            elif rt > 0:
                rt_html = f'<span style="color:#2e7d32">▲ +{rt:.2f}</span>'
            elif rt < 0:
                rt_html = f'<span style="color:#b71c1c">▼ {rt:.2f}</span>'
            else:
                rt_html = '<span style="color:#999">±0</span>'

            table_html += f'''
            <tr data-quad="{quad}" data-search="{srch}"
                data-vel="{vel_v}" data-voc="{voc_v}" data-rating="{r["avg_rating"] or 0}">
              <td style="max-width:160px;font-size:0.85rem"><strong>{name[:35]}</strong></td>
              <td style="font-size:0.82rem">{brand}</td>
              <td>{tier_badge}</td>
              <td><span style="background:{meta["bg"]};color:{meta["color"]};border-radius:12px;padding:3px 10px;font-size:0.78rem;font-weight:600;white-space:nowrap">{meta["label"]}</span></td>
              <td style="text-align:center;font-size:0.82rem">{vel_html}</td>
              <td style="text-align:center;font-size:0.82rem">{rt_html}</td>
              <td style="text-align:center;color:{voc_color};font-weight:600">{voc_pct}{stale_mark}</td>
              <td style="text-align:center;color:{neg_color}">{neg_pct}</td>
              <td style="text-align:center">{r["oy_rank_orders"] or "—"}</td>
              <td style="text-align:center">{r["oy_rank_korea"] or "—"}</td>
              <td style="font-size:0.8rem;color:#555;max-width:200px">{(r["action_rec"] or "")[:80]}</td>
            </tr>'''

        table_html += '</tbody></table></div>'

        # VOC 키워드 하이라이트 (PUSH_NOW + FIX_AND_PUSH만) + 범례
        legend_html = '''
        <div style="display:flex;gap:1rem;flex-wrap:wrap;font-size:0.76rem;color:#777;margin-bottom:0.8rem">
          <span><span style="color:#1b5e20">✓</span> 긍정 키워드</span>
          <span><span style="color:#b71c1c">✗</span> 부정 키워드</span>
          <span><span style="color:#4527a0">→</span> 개선 니즈</span>
        </div>'''
        # VOC 키워드 표 (제품별 긍정/부정/니즈 분리 + 리테일 링크)
        voc_table = ('<div style="margin-top:1.5rem"><h3 style="margin-bottom:0.6rem;font-size:1rem">'
                     ' 제품별 VOC 키워드</h3>' + legend_html)
        # 사분면 필터 박스
        voc_table += '''
        <div style="margin-bottom:0.8rem;display:flex;gap:0.5rem;flex-wrap:wrap;align-items:center">
          <span style="font-size:0.78rem;color:#999">사분면 필터</span>
          <button onclick="filterVocQuad('ALL')" class="vbtn active" data-vq="ALL"
            style="padding:5px 14px;border-radius:16px;border:1px solid #ddd;cursor:pointer;font-size:0.8rem;background:white">전체</button>'''
        for q, qm in QUAD_META.items():
            voc_table += f'''
          <button onclick="filterVocQuad('{q}')" class="vbtn" data-vq="{q}"
            style="padding:5px 14px;border-radius:16px;border:1px solid {qm["color"]};cursor:pointer;font-size:0.8rem;color:{qm["color"]};background:{qm["bg"]}">{qm["label"]}</button>'''
        voc_table += '</div>'
        voc_table += '''
        <div class="card" style="overflow-x:auto;padding:0">
        <table id="vocTable"><thead><tr>
          <th>제품</th><th>사분면</th>
          <th style="color:#1b5e20">✓ 긍정 키워드</th>
          <th style="color:#b71c1c">✗ 부정 키워드</th>
          <th style="color:#4527a0">→ 개선 니즈</th>
          <th>리테일</th>
        </tr></thead><tbody>'''
        for r in rows:
            quad = r["strategy_quad"] or "MONITOR"
            meta = QUAD_META.get(quad, QUAD_META["MONITOR"])
            try:
                pos_kws   = json.loads(r["pos_keywords"]   or "[]")
                neg_kws   = json.loads(r["neg_keywords"]   or "[]")
                needs_kws = json.loads(r["needs_keywords"] or "[]")
            except Exception:
                pos_kws = neg_kws = needs_kws = []
            neg_kws = [k for k in neg_kws if k and k.lower() != "none"]
            # 키워드 모두 없으면 표에서 제외
            if not (pos_kws or neg_kws or needs_kws):
                continue

            def _chips(kws, color, bg):
                return "".join(
                    f'<span style="background:{bg};color:{color};border-radius:10px;padding:2px 8px;font-size:0.74rem;margin:2px;display:inline-block">{k}</span>'
                    for k in kws[:6]
                ) or '<span style="color:#ccc">—</span>'

            # 리테일 링크 (OY / Sephora)
            links = []
            if r["oy_url"]:
                links.append(f'<a href="{r["oy_url"]}" target="_blank" style="color:#2e7d32;font-size:0.76rem;text-decoration:none">🛒 OY</a>')
            if r["sephora_url"]:
                links.append(f'<a href="{r["sephora_url"]}" target="_blank" style="color:#1565c0;font-size:0.76rem;text-decoration:none">🛒 Sephora</a>')
            link_html = " · ".join(links) if links else '<span style="color:#ccc">—</span>'

            voc_table += f'''
            <tr data-quad="{quad}">
              <td style="font-size:0.83rem;max-width:170px"><strong>{(r["product_name_en"] or "")[:35]}</strong>
                <div style="font-size:0.74rem;color:#888">{r["brand_name_en"] or r["brand_id"]}</div></td>
              <td><span style="background:{meta["bg"]};color:{meta["color"]};border-radius:12px;padding:2px 9px;font-size:0.74rem;font-weight:600;white-space:nowrap">{meta["label"]}</span></td>
              <td>{_chips(pos_kws, "#1b5e20", "#e8f5e9")}</td>
              <td>{_chips(neg_kws, "#b71c1c", "#fce4ec")}</td>
              <td>{_chips(needs_kws, "#4527a0", "#ede7f6")}</td>
              <td style="white-space:nowrap">{link_html}</td>
            </tr>'''
        voc_table += '</tbody></table></div></div>'

        # 하단: 산식 (4분면 분류 기준은 제외, 지표 산식만)
        methodology_html = '''
        <div class="card" style="margin-top:1.5rem;background:#fafafe">
          <h3 class="blk">지표와 전략 분류</h3>
          <div style="font-size:0.8rem;color:#555;line-height:1.9">
            <div><strong>VOC 긍정도</strong> : 리뷰 감성 분석 긍정 비율. <b>0.65 이상 = 긍정</b> (부정 0.35 이상 = 불만)</div>
            <div><strong>리뷰 유입</strong> : 플랫폼 누적 리뷰 수의 주간 증가분 (표시용 — 누적값이라 거의 항상 양수여서 분류에는 쓰지 않음)</div>
            <div><strong>분류</strong> : PUSH NOW = 긍정 + 별점 상승 + 불만 없음 · FIX &amp; PUSH = 별점 하락 또는 부정 ≥ 0.35 · HOLD = 긍정이나 정체 · MONITOR = 그 외</div>
            <div><strong>별점 추세</strong> : 플랫폼 전체 평균 평점의 <b>주간 변화</b> (＋ = 만족도 상승)</div>
            <div><strong>리테일 점수</strong>(보조) : max(0, 1 − (최고순위 − 1) ÷ 100)
              — OliveYoung 랭킹 Top 100 기준</div>
          </div>
        </div>'''

        html = summary_html + control_html + scatter_html + table_html + voc_table + methodology_html
        return html, {"scatter": scatter_pts}

    # ──────────────────────────────────────────────────────
    # Tab 3: 방한 추천
    # ──────────────────────────────────────────────────────
    def _inbound_tab(self, week: str) -> str:
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT ip.rank, ip.pick_score, ip.brand_tier,
                       p.product_name_en, b.brand_name_en,
                       ip.korea_rank, ip.orders_rank,
                       ip.voc_pos, ip.sns_linked,
                       ip.pos_keywords, ip.pick_reason
                FROM fact_inbound_picks ip
                JOIN dim_product p ON ip.product_id = p.product_id
                JOIN dim_brand   b ON ip.brand_id   = b.brand_id
                WHERE ip.week=?
                ORDER BY ip.rank
            """, (week,)).fetchall()

        if not rows:
            return "<p style='padding:2rem;color:#666'>방한 추천 데이터 없음 (oy_top_korea 데이터 필요)</p>"

        # 상위 3개 포디움
        podium_html = '<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:1rem;margin-bottom:2rem">'
        medals = ["1", "2", "3"]
        for i, r in enumerate(rows[:3]):
            score_pct = int(r["pick_score"] * 100)
            podium_html += f'''
            <div class="card" style="text-align:center;border-top:4px solid #d6336c;padding:1.5rem">
              <div style="font-size:1.5rem;font-weight:700;color:#868e96">{medals[i]}</div>
              <div style="font-weight:700;font-size:1rem;margin:0.5rem 0">{(r["product_name_en"] or "")[:25]}</div>
              <div style="font-size:0.85rem;color:#666;margin-bottom:0.8rem">{r["brand_name_en"] or "—"}</div>
              <div style="font-size:1.4rem;font-weight:700;color:#d6336c">{r["pick_score"]:.3f}</div>
              <div style="font-size:0.75rem;color:#aaa">pick score</div>
              <div style="height:6px;background:#f0f0f0;border-radius:3px;margin-top:0.8rem">
                <div style="width:{score_pct}%;height:6px;background:#d6336c;border-radius:3px"></div>
              </div>
            </div>'''
        podium_html += '</div>'

        # 전체 리스트
        list_html = '<div class="card" style="overflow-x:auto"><table><thead><tr>'
        list_html += '<th>순위</th><th>제품</th><th>브랜드</th><th>Tier</th>'
        list_html += '<th>OY 한국</th><th>OY 주문</th><th>VOC 긍정</th><th>SNS</th>'
        list_html += '<th>Score</th><th>추천 이유</th></tr></thead><tbody>'

        for r in rows:
            voc_str = f"{r['voc_pos']:.0%}" if r["voc_pos"] else "—"
            voc_color = "#2e7d32" if (r["voc_pos"] or 0) >= 0.65 else "#555"
            sns_icon  = "✅" if r["sns_linked"] else "—"
            score_pct = int(r["pick_score"] * 100)

            try:
                pos_kws = json.loads(r["pos_keywords"] or "[]")[:3]
            except Exception:
                pos_kws = []
            kw_str = " · ".join(pos_kws) if pos_kws else ""

            list_html += f'''
            <tr>
              <td style="text-align:center;font-weight:700;font-size:1.1rem">#{r["rank"]}</td>
              <td style="font-size:0.85rem"><strong>{(r["product_name_en"] or "")[:30]}</strong>
                {f'<div style="font-size:0.75rem;color:#888">{kw_str}</div>' if kw_str else ""}
              </td>
              <td style="font-size:0.82rem">{r["brand_name_en"] or "—"}</td>
              <td style="font-size:0.75rem;color:#888">{r["brand_tier"] or "—"}</td>
              <td style="text-align:center">{r["korea_rank"] or "—"}</td>
              <td style="text-align:center">{r["orders_rank"] or "—"}</td>
              <td style="text-align:center;color:{voc_color};font-weight:600">{voc_str}</td>
              <td style="text-align:center">{sns_icon}</td>
              <td>
                <div style="font-weight:600;font-size:0.9rem;color:#d6336c">{r["pick_score"]:.3f}</div>
                <div style="height:4px;background:#f0f0f0;border-radius:2px;margin-top:3px">
                  <div style="width:{score_pct}%;height:4px;background:#d6336c;border-radius:2px"></div>
                </div>
              </td>
              <td style="font-size:0.8rem;color:#555;max-width:220px">{(r["pick_reason"] or "")[:100]}</td>
            </tr>'''

        list_html += '</tbody></table></div>'

        # 선정 기준 설명 (2026-06 개편: Sephora 포함 + SNS 강화)
        criteria_html = '''
        <div class="card" style="margin-top:1.5rem;background:#fafafe">
          <h3 class="blk">Pick Score 산출 기준</h3>
          <div style="font-size:0.84rem;color:#555;line-height:1.8">
            <strong>Pick Score</strong> =
            <b style="color:#1565c0">0.35 × SNS 트렌드 강도</b>
            + <b style="color:#2e7d32">0.35 × VOC 긍정도</b>
            + <b style="color:#e65100">0.30 × 리테일 인기</b>
          </div>
          <div style="font-size:0.82rem;color:#666;line-height:1.85;margin-top:0.6rem;border-top:1px solid #eee;padding-top:0.6rem">
            <div><b>후보 풀</b> = OliveYoung(한국 인기 ∪ 글로벌 주문) ∪ Sephora(리뷰 활성 제품)
              &nbsp;— 미국 현지(Sephora) 인기까지 포함해 방한 동선을 폭넓게 반영</div>
            <div><b>SNS 트렌드 강도</b> = 연결 트렌드 키워드의 z-score·모멘텀 정규화 (지금 해외에서 뜨는 정도)</div>
            <div><b>VOC 긍정도</b> = 리뷰 감성 긍정 비율 (실제 만족도)</div>
            <div><b>리테일 인기</b> = OY 한국 랭킹 · OY 글로벌 랭킹 · Sephora 인기 중 <b>최고값</b></div>
            <div style="margin-left:1rem;color:#888">└ Sephora 인기 = 리뷰 유입 속도(velocity) 우선, 없으면 누적 리뷰 수 log 보조(스테디셀러 편향 완화)</div>
            <div style="color:#aaa;font-size:0.78rem;margin-top:0.3rem">※ Sephora는 랭킹 접근이 불가해 리뷰 신호로 인기를 대리. velocity는 연속 주차가 쌓일수록 정확해짐</div>
          </div>
        </div>'''

        return podium_html + list_html + criteria_html

    def _overview(self, week: str) -> dict:
        """첫 화면: KPI 4개, 이번 주 3줄 요약, 신뢰 표시줄, 검증 실패(검토 필요) 목록."""
        with self._conn() as conn:
            q = lambda sql: conn.execute(sql, (week,)).fetchall()
            trends = q("""SELECT keyword, z_score, trend_shape, consumer_need
                          FROM fact_trend_insights WHERE week=? ORDER BY z_score DESC""")
            from tools.collect.sns_terms import dictionary_post_counts
            posts = sum(dictionary_post_counts(self.db_path).get(week, {}).values())
            ranked = q("SELECT COUNT(DISTINCT product_id) FROM fact_retail_rankings WHERE week=?")[0][0]
            brands = q("""SELECT COUNT(DISTINCT p.brand_id) FROM fact_retail_rankings r
                          JOIN dim_product p ON p.product_id = r.product_id WHERE r.week=?""")[0][0]
            try:
                vrows = q("""SELECT checker, verdict, COUNT(*) n FROM fact_insight_validations
                             WHERE week=? GROUP BY checker, verdict""")
                fails = q("""SELECT keyword, check_type, target, detail, checker
                             FROM fact_insight_validations WHERE week=? AND verdict='fail'
                             ORDER BY keyword, checker""")
            except sqlite3.OperationalError:   # 검증 테이블이 아직 없는 DB
                vrows, fails = [], []

        # 검증 통과율 (checker 별)
        by_checker: dict = {}
        for r in vrows:
            by_checker.setdefault(r["checker"], {"pass": 0, "warn": 0, "fail": 0})[r["verdict"]] = r["n"]
        def rate(c):
            tot = sum(c.values())
            return (c["pass"] / tot * 100) if tot else None
        rule = by_checker.pop("rule", None)
        llm_name, llm = (next(iter(by_checker.items())) if by_checker else (None, None))
        all_counts = {k: (rule or {}).get(k, 0) + (llm or {}).get(k, 0) for k in ("pass", "warn", "fail")}
        total_rate = rate(all_counts)

        def kpi(val, label, sub=""):
            return (f'<div class="kpi"><div class="kpi-val">{val}</div>'
                    f'<div class="kpi-lbl">{label}</div><div class="kpi-sub">{sub}</div></div>')
        kpis = "".join([
            kpi(len(trends), "급상승 키워드", "z-score · 모멘텀 기준"),
            kpi(f"{posts:,}", "분석한 SNS 게시물", "TikTok · YouTube"),
            kpi(f"{ranked:,}", "랭킹 제품", f"랭킹 등장 브랜드 {brands}개 · OY Global"),
            kpi(f"{total_rate:.0f}%" if total_rate is not None else "–", "인사이트 검증 통과율",
                f"검토 필요 {all_counts['fail']}건"),
        ])

        lines = []
        for t in trends[:3]:
            shape = SHAPE_META.get(t["trend_shape"], {}).get("label", "")
            need = (t["consumer_need"] or "").strip()
            need = re.split(r"(?<=[.다])\s", need, maxsplit=1)[0]   # 요약은 첫 문장만
            lines.append(f'<li><strong>{t["keyword"].replace("_", " ")}</strong>'
                         f'<span class="pill">z {t["z_score"]:.1f}{" · " + str(shape) if shape else ""}</span>'
                         f'{" — " + need if need else ""}</li>')
        summary = "".join(lines) or "<li>이번 주 급상승 키워드 없음</li>"

        def pct(c):
            r = rate(c) if c else None
            return f"{r:.0f}%" if r is not None else "–"
        trust = (f'<span>출처 TikTok · YouTube · OY Global · Sephora</span>'
                 f'<span>검증: 규칙 {pct(rule)} · LLM 판정({llm_name or "미실행"}) {pct(llm)} 통과</span>')

        if fails:
            items = "".join(
                f'<tr><td>{f["keyword"]}</td><td>{f["check_type"]}</td><td>{f["target"]}</td>'
                f'<td>{f["detail"]}</td><td class="muted">{"규칙" if f["checker"] == "rule" else "LLM"}</td></tr>'
                for f in fails)
            review = (f'<details class="card review"><summary>검토 필요 {len(fails)}건 '
                      f'<span class="muted">— 근거와 맞지 않는 LLM 출력 (자동 검증)</span></summary>'
                      f'<table><thead><tr><th>키워드</th><th>검사</th><th>대상</th><th>사유</th><th>판정</th></tr></thead>'
                      f'<tbody>{items}</tbody></table></details>')
        else:
            review = ""
        return {"kpis": kpis, "summary": summary, "trust": trust, "review": review,
                "brands": self._rising_brands(week)}

    def _rising_brands(self, week: str) -> str:
        """
        이번 주 급상승 브랜드. 트렌드 키워드에서는 브랜드명을 제외하므로(analysis_agent._exclude_keywords)
        브랜드 급상승은 여기서 따로 보여준다. 기준은 트렌드와 동일: z ≥ Z_ALERT, 게시물 ≥ MIN_POST_COUNT.
        """
        from agents.analysis_agent import GENERIC_EXCLUDE, _exclude_keywords
        from tools.analyze.stats_tool import StatsTool
        brand_kws = _exclude_keywords(self.db_path) - GENERIC_EXCLUDE
        with self._conn() as conn:
            rows = conn.execute("""SELECT keyword, SUM(post_count) posts, MAX(z_score) z
                                   FROM fact_sns_signals WHERE week=?
                                   GROUP BY keyword HAVING MAX(z_score) >= ?
                                   ORDER BY z DESC""", (week, StatsTool.Z_ALERT)).fetchall()
        rows = [r for r in rows if r["keyword"].lower() in brand_kws]
        main = [r for r in rows if r["posts"] >= StatsTool.MIN_POST_COUNT]
        low = [r for r in rows if r["posts"] < StatsTool.MIN_POST_COUNT]
        chip = lambda r: (f'<span class="bchip"><strong>{r["keyword"]}</strong>'
                          f'<span class="muted"> z {r["z"]:.1f} · {r["posts"]}건</span></span>')
        body = "".join(chip(r) for r in main) or '<span class="muted">기준(z ≥ 2.0, 게시물 ≥ 5) 충족 브랜드 없음</span>'
        note = (f'<div class="muted bnote">게시물 5건 미만이라 참고만: '
                f'{", ".join(f"{r[0]} (z {r[2]:.1f}, {r[1]}건)" for r in low)}</div>') if low else ""
        return (f'<div class="card"><h2 class="blk">이번 주 급상승 브랜드</h2>{body}{note}'
                f'<div class="muted bnote">트렌드 키워드와 같은 기준. 브랜드명은 트렌드(니즈·성분·제형) 목록에서 제외하고 여기서 따로 집계</div></div>')

    @staticmethod
    def _week_label(week: str) -> str:
        """'2026-W24' → '2026년 6월 2주차 (6/8~6/14)' 형식의 사람이 읽을 라벨."""
        try:
            year, wnum = week.split("-W")
            year, wnum = int(year), int(wnum)
            from datetime import date, timedelta
            # ISO 주의 월요일
            monday = date.fromisocalendar(year, wnum, 1)
            sunday = monday + timedelta(days=6)
            # 해당 월의 '몇 주차' (주의 목요일 기준 월 판정 — ISO 관행)
            thursday = monday + timedelta(days=3)
            first_day = date(thursday.year, thursday.month, 1)
            week_of_month = (thursday.day + first_day.weekday()) // 7 + 1
            return (f"{thursday.year}년 {thursday.month}월 {week_of_month}주차 "
                    f"({monday.month}/{monday.day}~{sunday.month}/{sunday.day})")
        except Exception:
            return week

    # ──────────────────────────────────────────────────────
    # 최종 리포트 생성
    # ──────────────────────────────────────────────────────
    def generate(self, week: str = None) -> Path:
        week = week or datetime.now(tz=timezone.utc).strftime("%G-W%V")
        logger.info(f"HTML 리포트 생성 중 (week={week})")

        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        week_label = self._week_label(week)

        trend_html,  chart_data   = self._trend_tab(week)
        product_html, product_data = self._product_tab(week)
        chart_data["scatter"] = product_data.get("scatter", [])
        inbound_html             = self._inbound_tab(week)
        brand_html, brand_data   = self._brand_tab(week)
        chart_data["brand"]      = brand_data
        ov                       = self._overview(week)

        # 요약 통계
        with self._conn() as conn:
            trend_cnt   = conn.execute("SELECT COUNT(*) FROM fact_trend_insights  WHERE week=?", (week,)).fetchone()[0]
            product_cnt = conn.execute("SELECT COUNT(*) FROM fact_product_insights WHERE week=?", (week,)).fetchone()[0]
            inbound_cnt = conn.execute("SELECT COUNT(*) FROM fact_inbound_picks    WHERE week=?", (week,)).fetchone()[0]
            push_cnt    = conn.execute("SELECT COUNT(*) FROM fact_product_insights WHERE week=? AND strategy_quad='PUSH_NOW'", (week,)).fetchone()[0]

        html = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>K-beauty Intelligence Report — {week}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css"/>
<style>
  :root {{
    --primary: #d6336c;
    --secondary: #343a40;
    --bg: #f5f6f8;
    --card: #ffffff;
    --text: #1a1a2e;
    --muted: #666;
    --border: #e0e0e0;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: Pretendard, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
          background: var(--bg); color: var(--text); }}
  header {{ background: var(--card); border-top: 4px solid var(--primary);
            border-bottom: 1px solid var(--border); padding: 1.5rem 1.5rem 1.2rem; }}
  .wrap {{ max-width: 1280px; margin: 0 auto; }}
  header h1 {{ font-size: 1.5rem; font-weight: 700; letter-spacing: -0.01em; }}
  header p  {{ color: var(--muted); margin-top: 0.3rem; font-size: 0.875rem; }}
  .trust {{ display: flex; gap: 1.2rem; flex-wrap: wrap; margin-top: 0.6rem;
            font-size: 0.75rem; color: var(--muted); }}
  .trust span::before {{ content: "●"; color: var(--primary); margin-right: 0.35rem; font-size: 0.6rem; }}
  .landing {{ max-width: 1280px; margin: 0 auto; padding: 1.2rem 1.5rem 0; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.8rem; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 1rem 1.1rem; }}
  .kpi-val {{ font-size: 1.5rem; font-weight: 700; }}
  .kpi-lbl {{ font-size: 0.875rem; margin-top: 0.2rem; }}
  .kpi-sub {{ font-size: 0.75rem; color: var(--muted); margin-top: 0.15rem; }}
  .summary {{ margin-top: 0.8rem; }}
  .summary h2 {{ font-size: 0.875rem; color: var(--muted); font-weight: 600; margin-bottom: 0.5rem; }}
  .summary ol {{ padding-left: 1.2rem; font-size: 0.875rem; line-height: 1.8; }}
  .pill {{ display: inline-block; margin: 0 0.4rem; padding: 0 0.5rem; border-radius: 999px;
           background: #fbe9f0; color: var(--primary); font-size: 0.75rem; }}
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }}
  .sec-title {{ font-size: 1.1rem; margin: 2rem 0 0.4rem; }}
  .trend-card.flash {{ box-shadow: 0 0 0 3px var(--primary); transition: box-shadow .3s; }}
  .blk {{ font-size: 0.875rem; color: var(--muted); font-weight: 600; margin-bottom: 0.6rem; }}
  .bchip {{ display: inline-block; margin: 0 0.5rem 0.4rem 0; padding: 0.3rem 0.7rem; border-radius: 999px;
            background: #fbe9f0; font-size: 0.875rem; }}
  .bnote {{ font-size: 0.75rem; margin-top: 0.4rem; }}
  .review summary {{ cursor: pointer; font-weight: 600; font-size: 0.875rem; }}
  .review table {{ margin-top: 0.8rem; }}
  .muted {{ color: var(--muted); font-weight: 400; }}
  .header-stats {{ display: flex; gap: 2rem; margin-top: 1.2rem; flex-wrap: wrap; }}
  .hstat {{ text-align: center; }}
  .hstat .val {{ font-size: 1.6rem; font-weight: 700; }}
  .hstat .lbl {{ font-size: 0.75rem; opacity: 0.8; margin-top: 2px; }}
  .tabs {{ display: flex; background: white; border-bottom: 2px solid var(--border);
           padding: 0 1.5rem; position: sticky; top: 0; z-index: 10;
           box-shadow: 0 2px 8px rgba(0,0,0,.06); }}
  .tab  {{ padding: 1rem 1.4rem; cursor: pointer; font-size: 0.92rem; font-weight: 500;
           white-space: nowrap; border-bottom: 3px solid transparent; color: var(--muted);
           transition: color 0.2s; }}
  .tab.active {{ color: var(--primary); border-bottom-color: var(--primary); }}
  .tab:hover  {{ color: var(--primary); }}
  .section {{ display: none; padding: 1.5rem; max-width: 1280px; margin: 0 auto; }}
  .section.active {{ display: block; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px;
           padding: 1.2rem; margin-bottom: 1rem; box-shadow: 0 2px 6px rgba(0,0,0,.04); }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
  th {{ background: #f5f5f5; padding: 0.65rem 0.9rem; text-align: left;
        font-weight: 600; border-bottom: 2px solid var(--border); font-size: 0.82rem; }}
  td {{ padding: 0.6rem 0.9rem; border-bottom: 1px solid var(--border); vertical-align: top; }}
  tr:hover td {{ background: #fafafe; }}
  .qbtn.active {{ background: var(--primary) !important; color: white !important; border-color: var(--primary) !important; }}
  .vbtn.active {{ background: var(--primary) !important; color: white !important; border-color: var(--primary) !important; }}
  .oppcard:hover, .quadcard:hover {{ box-shadow: 0 3px 12px rgba(0,0,0,.12); }}
  .oppcard.active, .quadcard.active {{ box-shadow: 0 0 0 2px var(--primary); }}
  .ctl-select {{ margin-left: 6px; padding: 5px 10px; border-radius: 8px;
                 border: 1px solid var(--border); font-size: 0.82rem; background: white;
                 cursor: pointer; }}
  footer {{ text-align: center; padding: 2rem; color: var(--muted); font-size: 0.82rem;
            border-top: 1px solid var(--border); margin-top: 2rem; }}
  @media (max-width: 768px) {{
    .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .grid2 {{ grid-template-columns: 1fr; }}
    .header-stats {{ gap: 1rem; }}
    .tab {{ padding: 0.8rem 0.8rem; font-size: 0.82rem; }}
  }}
</style>
</head>
<body>

<header><div class="wrap">
  <h1>K-beauty Intelligence Report</h1>
  <p>미국 K-뷰티 시장 주간 트렌드 · <strong>{week}</strong> · {week_label} · 생성 {ts}</p>
  <div class="trust">{ov["trust"]}</div>
</div></header>

<section class="landing">
  <div class="kpis">{ov["kpis"]}</div>
  <div class="card summary"><h2>이번 주 요약</h2><ol>{ov["summary"]}</ol></div>
  {ov["brands"]}
  {ov["review"]}
</section>

<div class="tabs">
  <div class="tab active" onclick="switchTab(0)">트렌드 레이더</div>
  <div class="tab"        onclick="switchTab(1)">브랜드 점유</div>
  <div class="tab"        onclick="switchTab(2)">제품·VOC</div>
</div>

<div class="section active" id="s0">{trend_html}</div>
<div class="section"        id="s1">{brand_html}</div>
<div class="section"        id="s2">{product_html}
  <h2 class="sec-title" id="inbound">방한 추천 Top 15</h2>
  <div class="muted" style="font-size:0.8rem;margin-bottom:0.8rem">한국을 찾는 해외 소비자가 쇼핑리스트에 넣을 만한 제품 — 해외 화제성(SNS) + 만족도(VOC) + 리테일 인기</div>
  {inbound_html}
</div>

<footer>K-beauty Intelligence Agent v3</footer>

<script>
function switchTab(idx) {{
  document.querySelectorAll('.tab').forEach((t,i) => t.classList.toggle('active', i===idx));
  document.querySelectorAll('.section').forEach((s,i) => s.classList.toggle('active', i===idx));
  if (idx === 1) renderBrandCharts();  // 숨김 캔버스 크기 문제를 피하려고 탭 첫 진입 시 렌더
  if (idx === 2) renderScatter();
}}

const QUAD_LABELS = {{ PUSH_NOW:'PUSH NOW', FIX_AND_PUSH:'FIX & PUSH', HOLD:'HOLD', MONITOR:'MONITOR' }};
let _quadFilter = 'ALL', _prodSearch = '';
function applyProductFilters() {{
  document.querySelectorAll('#productTable tbody tr').forEach(tr => {{
    const okQ = (_quadFilter==='ALL' || tr.dataset.quad===_quadFilter);
    const okS = (!_prodSearch || (tr.dataset.search||'').includes(_prodSearch));
    tr.style.display = (okQ && okS) ? '' : 'none';
  }});
}}
function filterQuad(q) {{
  _quadFilter = (q === _quadFilter) ? 'ALL' : q;
  document.querySelectorAll('.quadcard').forEach(c =>
    c.classList.toggle('active', c.dataset.q === _quadFilter));
  const tag = document.getElementById('quadFilterTag');
  if (tag) {{
    if (_quadFilter === 'ALL') {{ tag.style.display = 'none'; }}
    else {{
      tag.style.display = '';
      document.getElementById('quadFilterName').textContent = QUAD_LABELS[_quadFilter] || _quadFilter;
    }}
  }}
  applyProductFilters();
}}
function searchProducts(v) {{ _prodSearch = (v||'').toLowerCase().trim(); applyProductFilters(); }}
function filterVocQuad(q) {{
  document.querySelectorAll('.vbtn').forEach(b => b.classList.toggle('active', b.dataset.vq === q));
  document.querySelectorAll('#vocTable tbody tr').forEach(tr => {{
    tr.style.display = (q==='ALL' || tr.dataset.quad===q) ? '' : 'none';
  }});
}}
function sortProducts(key) {{
  const tbody = document.querySelector('#productTable tbody');
  if (!tbody) return;
  const attr = key==='vel' ? 'vel' : key==='voc' ? 'voc' : 'rating';
  Array.from(tbody.querySelectorAll('tr'))
    .sort((a,b) => parseFloat(b.dataset[attr]||0) - parseFloat(a.dataset[attr]||0))
    .forEach(tr => tbody.appendChild(tr));
}}

const OPP_LABELS = {{ leader:'선도 브랜드', contested:'경쟁 구도', white_space:'화이트스페이스', amplify:'즉시 강화', position:'차별화', counter:'대응 필요', new_entry:'신규 진입' }};
let _oppFilter = 'ALL', _shapeFilter = 'ALL';
function applyTrendFilters() {{
  document.querySelectorAll('.trend-card').forEach(c => {{
    const okO = (_oppFilter==='ALL'   || c.dataset.opp===_oppFilter);
    const okS = (_shapeFilter==='ALL' || c.dataset.shape===_shapeFilter);
    c.style.display = (okO && okS) ? '' : 'none';
  }});
}}
function filterOpp(o) {{
  // 같은 카드 재클릭 시 전체 해제 (토글)
  _oppFilter = (o === _oppFilter) ? 'ALL' : o;
  document.querySelectorAll('.oppcard').forEach(c =>
    c.classList.toggle('active', c.dataset.o === _oppFilter));
  const tag = document.getElementById('oppFilterTag');
  if (_oppFilter === 'ALL') {{ tag.style.display = 'none'; }}
  else {{
    tag.style.display = '';
    document.getElementById('oppFilterName').textContent = OPP_LABELS[_oppFilter] || _oppFilter;
  }}
  applyTrendFilters();
}}
function filterShape(s) {{
  _shapeFilter = s;
  applyTrendFilters();
}}
function sortCards(key) {{
  const cont = document.getElementById('trendCards');
  if (!cont) return;
  const cards = Array.from(cont.querySelectorAll('.trend-card'));
  cards.sort((a,b) => parseFloat(b.dataset[key]||0) - parseFloat(a.dataset[key]||0));
  cards.forEach(c => cont.appendChild(c));
}}

// 차트 데이터
const chartData = {json.dumps(chart_data)};

// 트렌드 레이더 (버블)
Chart.defaults.font.family = "Pretendard, -apple-system, sans-serif";
const radar = chartData.radar || [];
if (radar.length) {{
  new Chart(document.getElementById('radarChart'), {{
    type: 'bubble',
    data: {{ datasets: [{{
      data: radar.map(p => ({{ x: p.x, y: p.y, r: p.r }})),
      backgroundColor: radar.map(p => p.color + 'aa'),
      borderColor: radar.map(p => p.color),
    }}] }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      layout: {{ padding: {{ right: 20 }} }},
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{ callbacks: {{ label: (c) => {{
          const p = radar[c.dataIndex];
          return `${{p.kw}} · ${{p.shape}} · ${{p.opp}} · z ${{p.z}} · 모멘텀 ${{p.x.toFixed(1)}}× · 게시물 ${{p.posts}}`;
        }} }} }}
      }},
      onClick: (e, els) => {{
        if (!els.length) return;
        const card = document.getElementById('card_' + radar[els[0].index].idx);
        if (!card) return;
        card.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
        card.classList.add('flash'); setTimeout(() => card.classList.remove('flash'), 1600);
      }},
      scales: {{
        x: {{ type: 'logarithmic', title: {{ display: true, text: '모멘텀 (배수, 로그)' }} }},
        y: {{ suggestedMin: -1, max: 11, title: {{ display: true, text: 'z-score' }} }}
      }}
    }},
    plugins: [{{
      id: 'labels',
      afterDatasetsDraw(chart) {{
        const ctx = chart.ctx; ctx.save(); ctx.font = '12px Pretendard, sans-serif'; ctx.fillStyle = '#343a40';
        const right = chart.chartArea.right;
        chart.getDatasetMeta(0).data.forEach((pt, i) => {{
          const p = radar[i];
          const txt = p.kw.replace(/_/g, ' ') + (p.z > 10 ? ` (z ${{p.z}})` : '');
          const w = ctx.measureText(txt).width;
          const x = (pt.x + p.r + 3 + w > right) ? pt.x - p.r - 3 - w : pt.x + p.r + 3;
          ctx.fillText(txt, x, pt.y + 4);
        }});
        ctx.restore();
      }}
    }}]
  }});
}}

// 브랜드 점유 탭 차트 (탭 첫 진입 시 1회)
let _brandDone = false;
function renderBrandCharts() {{
  if (_brandDone) return; _brandDone = true;
  const b = chartData.brand || {{}};
  const hbar = (id, d, unit) => {{
    const el = document.getElementById(id);
    if (!el || !d || !d.labels || !d.labels.length) return;
    new Chart(el, {{
      type: 'bar',
      data: {{ labels: d.labels, datasets: [{{ data: d.data, backgroundColor: '#d6336c', borderRadius: 4 }}] }},
      options: {{ indexAxis: 'y', responsive: true, maintainAspectRatio: false,
                 plugins: {{ legend: {{ display: false }},
                             tooltip: {{ callbacks: {{ label: (c) => c.raw + unit }} }} }},
                 scales: {{ x: {{ beginAtZero: true, grid: {{ color: '#f1f3f5' }} }}, y: {{ grid: {{ display: false }} }} }} }}
    }});
  }};
  hbar('shareChart', b.share, '%');
  hbar('retailChart', b.retail, '개');
}}

// 키워드별 미니 차트 — 각 카드의 발굴 시점~최대 5주 engagement 추이
const miniCharts = chartData.mini || {{}};
Object.keys(miniCharts).forEach(cid => {{
  const m = miniCharts[cid];
  const el = document.getElementById(cid);
  if (!el || !m.weeks || !m.weeks.length) return;
  new Chart(el, {{
    type: 'line',
    data: {{
      labels: m.weeks,
      datasets: [{{
        data: m.data,
        borderColor: m.color,
        backgroundColor: m.color + '22',
        borderWidth: 2,
        tension: 0.3,
        pointRadius: 3,
        pointHoverRadius: 5,
        fill: true
      }}]
    }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      plugins: {{ legend: {{ display: false }}, tooltip: {{ enabled: true }} }},
      scales: {{
        x: {{ ticks: {{ font: {{ size: 9 }} }} }},
        y: {{ beginAtZero: true, ticks: {{ font: {{ size: 9 }}, maxTicksLimit: 4 }} }}
      }}
    }}
  }});
}});

// 전략 사분면 산점도 (제품 탭 첫 진입 시 1회 렌더)
let _scatterDone = false;
function renderScatter() {{
  if (_scatterDone) return;
  const pts = chartData.scatter || [];
  const el = document.getElementById('quadScatter');
  if (!el || !pts.length) {{ _scatterDone = true; return; }}
  _scatterDone = true;

  // 구분선 (x=0 별점 변화 없음, y=0.65 VOC 긍정)
  const quadrantLines = {{
    id: 'quadrantLines',
    beforeDraw(chart) {{
      const {{ ctx, chartArea, scales }} = chart;
      if (!chartArea) return;
      const xv = scales.x.getPixelForValue(0);
      const yv = scales.y.getPixelForValue(0.65);
      ctx.save();
      ctx.strokeStyle = '#ccc'; ctx.setLineDash([5,4]); ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(xv, chartArea.top); ctx.lineTo(xv, chartArea.bottom); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(chartArea.left, yv); ctx.lineTo(chartArea.right, yv); ctx.stroke();
      ctx.setLineDash([]); ctx.fillStyle = '#bbb'; ctx.font = '11px sans-serif';
      ctx.fillText('PUSH NOW (별점↑ · 긍정)', xv + 6, chartArea.top + 14);
      ctx.fillText('FIX & PUSH (별점↓)', chartArea.left + 6, chartArea.top + 14);
      ctx.fillText('부정 ≥ 0.35 → FIX · 그 외 HOLD/MONITOR', chartArea.left + 6, chartArea.bottom - 6);
      ctx.restore();
    }}
  }};

  new Chart(el, {{
    type: 'scatter',
    data: {{ datasets: [{{
      data: pts.map(p => ({{ x: p.x, y: p.y }})),
      pointBackgroundColor: pts.map(p => p.hasVoc ? p.color : '#ccc'),
      pointBorderColor: pts.map(p => p.hasVoc ? p.color : '#aaa'),
      pointRadius: 6, pointHoverRadius: 9
    }}] }},
    options: {{
      responsive: true, maintainAspectRatio: false,
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{ callbacks: {{ label: (c) => {{
          const p = pts[c.dataIndex];
          return `${{p.brand}} · ${{p.label}} (별점 변화 ${{p.x}}, VOC ${{p.hasVoc ? p.y : 'N/A'}})`;
        }} }} }}
      }},
      scales: {{
        x: {{ title: {{ display: true, text: '별점 추세 (주간 변화) →' }} }},
        y: {{ min: 0, max: 1, title: {{ display: true, text: 'VOC 긍정도 →' }} }}
      }}
    }},
    plugins: [quadrantLines]
  }});
}}
</script>
</body>
</html>"""

        out_path = self.export_dir / f"kbeauty_report_{week.replace(':', '-')}.html"
        out_path.write_text(html, encoding="utf-8")
        logger.info(f"HTML 리포트 저장: {out_path}")
        return out_path
