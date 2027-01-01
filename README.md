# 💄 K-beauty Trend Radar

> 미국 SNS(TikTok·YouTube)와 Olive Young Global·Sephora 데이터를 모아, **소비자 관심이 증가하는 K-뷰티 키워드와 관련 대화의 브랜드별 점유율을 매주 동일한 기준으로 판정한 데이터 파이프라인**입니다.

🌐 **[대시보드 보기](https://eugenee726.github.io/K-beauty-agent-intelligence-Agent-/)** · 2026년 W53(12/31)까지 운영하고 종료했습니다. 대시보드에는 W47~W53 결과가 남아 있습니다.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Airflow](https://img.shields.io/badge/Apache_Airflow-AWS_Lightsail-017CEE?logo=apacheairflow&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-Sonnet_%7C_Opus_%7C_Haiku-D97757)
![Playwright](https://img.shields.io/badge/Playwright-Scraping-2EAD33?logo=playwright&logoColor=white)

[<img width="100%" alt="2026-W49 대시보드 개요 화면" src="https://github.com/user-attachments/assets/22728578-107a-4d43-8864-d8c0e224b3a1" />](https://eugenee726.github.io/K-beauty-agent-intelligence-Agent-/?w=2026-W49#overview)

## 1. 프로젝트 개요

해외 K-뷰티 수요는 SNS에서 시작해 리테일 구매와 방한 쇼핑으로 이어집니다. 하지만 데이터가 플랫폼마다 흩어져 있어 어떤 키워드의 관심이 왜 증가하는지, 어떤 브랜드가 관련 대화를 주도하는지 파악하기 어렵습니다. 아모레퍼시픽 공모전 과제에서 출발해, 특정 회사 관점 없이 43개 브랜드를 같은 기준으로 비교하는 파이프라인으로 발전시켰습니다.

- **LLM 해석과 판정 분리:** 트렌드와 대화 점유는 LLM 없이 고정된 수식과 기준값으로 판정합니다. 같은 데이터면 항상 같은 결과가 나옵니다.
- **LLM 결과 이중 검증:** 규칙 검사와 다른 모델의 판정을 거칩니다. 2026-W47에서 서로 다른 오류 34건을 찾았고, 대부분 캡션에 없는 브랜드를 센 경우여서 브랜드 집계를 코드로 옮겼습니다.
- **주간 자동 실행:** AWS Lightsail의 Airflow가 매주 목요일 18:30(KST)에 수집·분석·검증·대시보드 생성을 실행했고, 결과를 확인한 뒤 공개했습니다.

| 데이터 | 규모 |
|---|---|
| SNS 게시물 | 29,333건 (W47~W53) |
| 추적 브랜드 | 43개 (제품 2,909개) |
| 전체 제품 카탈로그 | 3,546개 |

## 2. 파이프라인

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 22, "rankSpacing": 30, "padding": 10, "curve": "linear"}}}%%
flowchart LR
    subgraph S1["1 수집"]
        direction TB
        A1("<b>YouTube</b><br/>매일") ~~~ A2("<b>TikTok</b><br/>매주") ~~~ A3("<b>OY 판매 순위</b><br/>매주") ~~~ A4("<b>OY·Sephora<br/>카탈로그</b><br/>매월")
    end
    subgraph S2["2 저장"]
        direction TB
        B1[("<b>수집 데이터</b><br/>게시물·순위")] ~~~ B2[("<b>기준 정보</b><br/>브랜드·제품")]
    end
    subgraph S3["3 트렌드 분석"]
        direction TB
        C1("<b>품질 검사</b><br/>건수·빈 본문") --> C2("<b>트렌드 탐지</b><br/>z-score·모멘텀") --> C3("<b>니즈 분석</b><br/>캡션·제품 연결")
    end
    subgraph S4["4 판정·검증"]
        direction TB
        D1("<b>리뷰 분석</b><br/>대상 제품만") --> D2("<b>판정</b><br/>점유·4분면·추천") --> D3("<b>교차 검증</b><br/>규칙+다른 모델")
    end
    subgraph S5["5 제공"]
        direction TB
        E1("<b>대시보드</b><br/>확인 후 공개")
    end

    S1 --> S2 --> S3 --> S4 --> S5

    classDef base fill:#F6F8FA,stroke:#AFB8C1,color:#1F2328
    classDef rule fill:#DDF4FF,stroke:#0969DA,color:#0A3069
    classDef llm fill:#FFF1E5,stroke:#BC4C00,color:#762C00
    classDef group fill:none,stroke:#8C959F,stroke-dasharray:3 3
    class A1,A2,A3,A4,B1,B2,E1 base
    class C1,C2,D2 rule
    class C3,D1,D3 llm
    class S1,S2,S3,S4,S5 group
```

🟦 규칙 계산　🟧 LLM 사용　⬜ 수집·저장·제공

| Airflow 실행 일정 | 작업 |
|---|---|
| 매일 17:30 | YouTube 수집 |
| 매주 목요일 18:30 | 수집부터 대시보드 생성까지 전체 실행 |
| 매월 1일 03:00 | 제품 카탈로그 갱신 |

### 설계 포인트

- **품질 검사를 먼저 통과해야 분석합니다.** SNS와 순위 데이터가 기준에 못 미치면 중단해, 잘못된 결과와 불필요한 LLM 비용을 막습니다. TikTok만 부족하면 경고를 남기고 이어갑니다.
- **수집을 두 번으로 나눴습니다.** 먼저 넓게 모아 트렌드를 찾고, 추가 캡션과 리뷰는 선정된 키워드와 제품만 수집합니다.
- **주차와 단계별로 다시 실행할 수 있습니다.** 이미 끝난 단계는 건너뛰고, 과거 주차는 새로 수집하지 않고 저장된 데이터로 재분석합니다.

### 데이터별 수집 방식

| 데이터 | 방식 | 주기 | 쓰이는 곳 |
|---|---|---|---|
| YouTube 영상 | Data API | 매일 | 트렌드 탐지, 니즈 분석, 대화 점유 |
| TikTok 영상 | Apify | 매주 | 트렌드 탐지, 니즈 분석, 대화 점유 |
| Olive Young Global 순위 | Playwright | 매주 | 제품 4분면, 방한 추천, 리뷰 대상 선정 |
| Olive Young Global·Sephora 카탈로그 | Playwright, Bazaarvoice API | 매월 | 키워드와 제품 연결, 브랜드·제품 식별 |
| Olive Young Global·Sephora 리뷰 | Playwright, Bazaarvoice API | 매주 | 제품 4분면, 방한 추천 |

### LLM이 맡은 일

| LLM | 맡은 일 |
|---|---|
| Claude Sonnet | 캡션에서 소비자 니즈와 관련 제품 추출, 참고용 해석 작성 |
| Claude Haiku | 리뷰 감성 분석과 키워드 추출 |
| Claude Opus | Sonnet이 쓴 인사이트를 근거와 대조해 판정 |

## 3. 판정 기준

| 판정 | 기준 |
|---|---|
| 급등 | 게시물 비중의 z-score ≥ 2.0 |
| 지속 상승 | 3주 연속 상승 + 비중이 1.5배 이상 |
| 트렌드 후보 하한 | 해당 주 게시물 5건 이상 |
| 대화 점유 우세 | 1위 점유 30% 이상, 2위의 2배 이상, 언급 3건 이상 |
| 제품 4분면 | 리뷰 긍정률, 부정률, 별점 추세, 리테일 순위 |
| 방한 추천 점수 | 0.35 × SNS 트렌드 + 0.35 × 리뷰 긍정률 + 0.30 × 리테일 순위 |

- 수집량이 주마다 달라서 게시물 수 대신 **전체에서 차지하는 비중**을 비교합니다.
- 제품 4분면과 방한 추천은 계산식이 고정돼 있지만, 입력값인 리뷰 긍정률은 LLM이 분석합니다.

## 4. 검증 결과

| 주차 | 규칙 검사 통과 | 다른 모델 판정 통과 |
|---|---|---|
| 2026-W47 | 67% (96/143) | 58% (73/125) |
| 2026-W53 | 71% (45/63) | 77% (37/48) |

통과하지 못한 항목에는 오류뿐 아니라 근거가 부족한 '주의'도 포함됩니다. 두 주는 트렌드 수가 다르고 그사이 검증 규칙도 고쳤기 때문에, 이 차이를 그대로 성능 향상으로 볼 수는 없습니다.

### 운영하며 고친 문제

- **조회수 쏠림:** 플랫폼 구성이 바뀌면 관심이 늘지 않은 키워드도 상승으로 보였습니다. 모멘텀 기준을 조회·좋아요에서 게시물 비중으로 바꿨습니다.
- **작은 기준값:** 1건에서 14건으로 늘어난 키워드가 급성장으로 잡혔습니다. 비교 기준 주의 게시물이 5건 미만이면 배수를 계산하지 않습니다.
- **고정 키워드 사전:** PDRN 같은 새 성분을 놓쳤습니다. 게시물 원문을 모두 저장하고, 매주 나온 후보를 사람이 승인하도록 바꿨습니다.

### 한계

- 게시물이 적은 키워드는 1건 차이로도 판정이 바뀔 수 있습니다. W53의 exosome은 12건으로 기준을 넘었지만 11건이면 탈락합니다.
- 트렌드 판정이 이후 실제 수요로 이어졌는지는 아직 검증하지 못했습니다.
- SNS 데이터의 대부분이 YouTube이고, TikTok은 주 100건 안팎입니다.

## 5. 실행 방법

Python 3.12와 Anthropic, YouTube Data API, Apify 키가 필요합니다. 전체 실행에는 API 비용이 발생합니다.

```bash
cp .env.example .env               # API 키 입력
pip install -r requirements.txt
playwright install chromium
python init_db.py
python main.py build-catalog       # 제품 카탈로그 (처음 한 번)
python main.py full                # 수집부터 리포트까지
python -m tools.report.dashboard_builder db/kbeauty.db exports/dashboard
```

테스트는 API 키 없이 실행할 수 있습니다.

```bash
python -m unittest discover -s tests
```

## 6. 폴더 구조

```
airflow/      Docker 설정, DAG 3개 (주간 · YouTube 일간 · 월간 카탈로그)
agents/       수집 · 분석 · 판정 · 검증 단계와 실행 순서
tools/        수집기, 통계·LLM 분석, 품질 검사, 리포트
dashboard/    대시보드 소스
docs/         GitHub Pages 공개본
db/           테이블 정의
tests/        모멘텀 · 검증 · 대시보드 주차 테스트
```
