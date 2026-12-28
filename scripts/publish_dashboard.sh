#!/usr/bin/env bash
# 서버 주간 실행이 만든 대시보드를 docs/(GitHub Pages 공개본)에 반영하고 커밋한다.
# push 는 하지 않는다 — 결과를 확인한 뒤 직접 `git push`.
#
# 사용: bash scripts/publish_dashboard.sh [--dry-run]
#   --dry-run  받아와서 검사·비교만 하고 docs/ 는 건드리지 않음
#
# 검사 (하나라도 걸리면 중단, docs/ 변경 없음):
#   - data.js 형식(window.DASH = {...};)과 JSON 파싱
#   - 서버 생성 시각이 현재 공개본보다 새로운지 (주간 실행 전·실행 중이면 같음 → 중단)
#   - 공개 중인 주차가 사라지지 않았는지 (hidden_through 까지 숨기기로 한 주차는 예외), 최신 주차가 뒤로 가지 않았는지
set -euo pipefail

HOST="${KBEAUTY_HOST:-kbeauty}"
REMOTE_DIR="/opt/kbeauty/exports/dashboard"
FILES=(data.js app.js index.html style.css)
DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DOCS="$ROOT/docs"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cd "$ROOT"

# docs/ 에 커밋 안 된 수정이 있으면 덮어쓰지 않는다
if [ -n "$(git status --porcelain -- docs)" ]; then
  echo "중단: docs/ 에 커밋되지 않은 변경이 있습니다." >&2
  git status --short -- docs >&2
  exit 1
fi

echo "[1/4] 서버($HOST)에서 대시보드 받는 중..."
for f in "${FILES[@]}"; do
  scp -q -o BatchMode=yes -o ClearAllForwardings=yes "$HOST:$REMOTE_DIR/$f" "$TMP/$f"
done

echo "[2/4] 검사"
PY="$ROOT/venv/Scripts/python.exe"
[ -x "$PY" ] || PY="$(command -v python3 || command -v python)"
"$PY" -I -X utf8 - "$DOCS/data.js" "$TMP/data.js" <<'EOF'
import json, sys

def load(path):
    s = open(path, encoding="utf-8").read().strip()
    pre, suf = "window.DASH = ", ";"
    if not (s.startswith(pre) and s.endswith(suf)):
        sys.exit(f"중단: {path} 형식이 window.DASH = {{...}}; 가 아닙니다.")
    try:
        return json.loads(s[len(pre):-len(suf)])
    except json.JSONDecodeError as e:
        sys.exit(f"중단: {path} JSON 파싱 실패: {e}")

old, new = load(sys.argv[1]), load(sys.argv[2])
ow, nw = [w["week"] for w in old["weeks"]], [w["week"] for w in new["weeks"]]
print(f"  공개본: 생성 {old['generated']} · 주차 {len(ow)}개 · 최신 {ow[-1]}")
print(f"  서버본: 생성 {new['generated']} · 주차 {len(nw)}개 · 최신 {nw[-1]}")

if new["generated"] <= old["generated"]:
    sys.exit("중단: 서버본이 공개본보다 새롭지 않습니다 (주간 실행 전이거나 아직 진행 중).")
hidden = new.get("hidden_through") or ""
lost = [w for w in ow if w not in nw and w > hidden]
if not nw or lost:
    sys.exit(f"중단: 공개 중인 주차가 서버본에 없습니다 ({', '.join(lost) or '전체'}).")
gone = [w for w in ow if w not in nw]
if gone:
    print(f"  숨기는 주차({hidden} 까지): {', '.join(gone)}")
if nw[-1] < ow[-1]:
    sys.exit(f"중단: 최신 주차가 뒤로 갔습니다 ({ow[-1]} → {nw[-1]}).")

latest = new["weeks"][-1]
print(f"  최신 주차: {latest.get('label', latest['week'])} · KPI {latest.get('kpi')}")
added = [w for w in nw if w not in ow]
if added:
    print(f"  새 주차: {', '.join(added)}")
open(sys.argv[2] + ".week", "w").write(nw[-1])
EOF
LATEST_WEEK="$(cat "$TMP/data.js.week")"

if [ "$DRY_RUN" = 1 ]; then
  echo "[dry-run] 검사 통과. docs/ 는 바꾸지 않았습니다."
  exit 0
fi

echo "[3/4] docs/ 에 복사"
for f in "${FILES[@]}"; do
  cp "$TMP/$f" "$DOCS/$f"
done
git add -- "${FILES[@]/#/docs/}"
if git diff --cached --quiet -- docs; then
  echo "변경 없음 — 커밋하지 않습니다."
  exit 0
fi
git diff --cached --stat -- docs

echo "[4/4] 커밋"
git commit -q -m "Dashboard: publish ${LATEST_WEEK#*-} weekly results" -- "${FILES[@]/#/docs/}"
git log -1 --format="  %h %s"
echo
echo "확인 후 공개하려면:  git push"
