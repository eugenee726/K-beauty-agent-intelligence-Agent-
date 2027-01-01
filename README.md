# 💄 K-beauty Trend Radar

> 미국·영어 대상 설정으로 수집한 TikTok·YouTube 게시물과 Olive Young Global·Sephora 데이터로, **관심이 증가하는 K-뷰티 키워드와 브랜드별 언급 비중을 매주 동일한 기준으로 판정한 데이터 파이프라인**입니다.

🌐 **[대시보드 보기](https://eugenee726.github.io/K-beauty-agent-intelligence-Agent-/)** · 2026년 W53(12/31)까지 운영 후 종료했으며, 대시보드에서 W47~W53 결과를 확인할 수 있습니다.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Airflow](https://img.shields.io/badge/Apache_Airflow-AWS_Lightsail-017CEE?logo=apacheairflow&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-Sonnet_%7C_Opus_%7C_Haiku-D97757)
![Playwright](https://img.shields.io/badge/Playwright-Scraping-2EAD33?logo=playwright&logoColor=white)

[<img width="100%" alt="2026-W49 대시보드 개요 화면" src="https://github.com/user-attachments/assets/22728578-107a-4d43-8864-d8c0e224b3a1" />](https://eugenee726.github.io/K-beauty-agent-intelligence-Agent-/?w=2026-W49#overview)

## 1. 프로젝트 개요

해외 K-뷰티 수요는 SNS에서 시작해 리테일 구매와 방한 쇼핑으로 이어집니다. 그러나 관련 데이터가 플랫폼별로 분산되어 있어 키워드별 관심 증가 요인과 대화를 주도하는 브랜드를 파악하기 어렵습니다. 본 프로젝트는 아모레퍼시픽 공모전 과제에서 출발했으며, 이후 특정 기업의 관점을 배제하고 43개 브랜드를 동일한 기준으로 비교하는 파이프라인으로 확장했습니다.

- **LLM 해석과 판정 분리:** 트렌드와 대화 점유는 LLM을 사용하지 않고 고정된 수식과 기준값으로 판정하므로, 동일한 데이터에 대해 항상 동일한 결과를 산출합니다.
- **LLM 결과 이중 검증:** 규칙 검사와 별도 모델의 교차 판정을 적용했습니다. 초기에는 LLM이 게시물에 없는 브랜드까지 집계하는 경우가 있어, 브랜드 집계를 코드로 전환했습니다.
- **주간 자동 실행:** AWS Lightsail의 Airflow가 매주 목요일 18:30(KST)에 수집·분석·검증·대시보드 생성을 자동 실행했으며, 결과 검토 후 공개했습니다.

| 데이터 | 규모 |
|---|---|
| 저장한 SNS 게시물 | 29,333건 (W47~W53, 이 중 키워드가 포함된 게시물 17,338건) |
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
        D1("<b>리뷰 분석</b><br/>대상 제품 한정") --> D2("<b>판정</b><br/>점유·4분면·추천") --> D3("<b>교차 검증</b><br/>규칙+별도 모델")
    end
    subgraph S5["5 제공"]
        direction TB
        E1("<b>대시보드</b><br/>검토 후 공개")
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
| 매주 목요일 18:30 | 전체 파이프라인 (수집~대시보드 생성) |
| 매월 1일 03:00 | 제품 카탈로그 갱신 |

### 설계 원칙

- **품질 검사 선행:** SNS와 순위 데이터가 기준에 미달하면 분석을 중단하여 부정확한 결과와 불필요한 LLM 비용을 방지합니다. TikTok 데이터만 기준에 미달하면 경고를 기록하고 분석을 계속합니다.
- **2단계 수집:** 1차로 광범위한 데이터를 수집해 트렌드를 탐지하고, 2차로 선정된 키워드의 캡션과 대상 제품의 리뷰를 추가 수집합니다.
- **주차·단계별 재실행:** 완료된 단계는 생략하며, 과거 주차는 추가 수집 없이 저장된 데이터로 재분석합니다.

### 데이터별 수집 방식

| 데이터 | 방식 | 주&#8288;기 | 활용 단계 |
|---|---|---|---|
| YouTube 영상 | Data API | 매&#8288;일 | 트렌드 탐지, 니즈 분석, 대화 점유 |
| TikTok 영상 | Apify | 매&#8288;주 | 트렌드 탐지, 니즈 분석, 대화 점유 |
| OY 판매 순위 | Playwright | 매&#8288;주 | 제품 4분면, 방한 추천, 리뷰 대상 선정 |
| OY·Sephora 카탈로그 | Playwright, Bazaarvoice API | 매&#8288;월 | 키워드·제품 연결, 브랜드·제품 식별 |
| OY·Sephora 리뷰 | Playwright, Bazaarvoice API | 매&#8288;주 | 제품 4분면, 방한 추천 |

※ OY: Olive Young Global

### LLM별 역할

| 모델 | 역할 |
|---|---|
| Claude Sonnet | 캡션에서 소비자 니즈와 관련 제품 추출, 참고용 해석 생성 |
| Claude Haiku | 리뷰 감성 분석, 키워드 추출 |
| Claude Opus | Sonnet이 생성한 인사이트의 근거 부합 여부 판정 |

## 3. 판정 기준

| 판정 | 기준 |
|---|---|
| 급등 | 게시물 비중의 z-score ≥ 2.0 |
| 지속 상승 | 3주 연속 상승, 게시물 비중 1.5배 이상, 비교 시작 주의 게시물 5건 이상 |
| 트렌드 후보 하한 | 해당 주 게시물 5건 이상 |
| 대화 점유 우세 | 1위 점유 30% 이상, 2위의 2배 이상, 언급 3건 이상 |
| 제품 4분면 | 리뷰 긍정률, 부정률, 별점 추세, 리테일 순위 |
| 방한 추천 점수 | 0.35 × SNS 트렌드 + 0.35 × 리뷰 긍정률 + 0.30 × 리테일 순위 |

- 주차별 수집량의 차이를 보정하기 위해 게시물 수가 아닌 **전체 대비 비중**을 비교합니다.
- 제품 4분면과 방한 추천은 고정된 계산식을 사용하지만, 입력값인 리뷰 긍정률은 LLM 분석 결과입니다.

## 4. 검증 결과

| 주차 | 규칙 검사 통과율 | 별도 모델 판정 통과율 |
|---|---|---|
| 2026-W47 | 67% (96/143) | 58% (73/125) |
| 2026-W53 | 71% (45/63) | 77% (37/48) |

미통과 항목에는 오류와 함께 근거가 부족한 '주의' 항목이 포함됩니다. 두 주차는 트렌드 수와 검증 규칙이 서로 다르므로, 통과율 차이를 성능 향상으로 해석하기에는 한계가 있습니다.

### 운영 중 개선 사항

- **플랫폼 구성 변화에 따른 왜곡:** 플랫폼 구성이 달라지면 관심이 증가하지 않은 키워드도 상승으로 판정되는 문제가 있었습니다. 모멘텀 산정 기준을 조회수·좋아요 비중에서 게시물 비중으로 변경했습니다.
- **소표본에 따른 과대 판정:** 게시물이 1건에서 14건으로 증가한 키워드가 지속 상승으로 판정되었습니다. 비교 기준 주차의 게시물이 5건 미만이면 증가 배수를 산정하지 않도록 변경했습니다.
- **고정 키워드 사전의 한계:** PDRN 등 신규 성분이 탐지되지 않았습니다. 게시물 원문을 모두 저장하고, 매주 추출한 후보 용어를 직접 검토·승인하는 방식으로 변경했습니다.

### 한계

- 게시물 수가 적은 키워드는 1건의 차이로도 판정이 달라질 수 있습니다. W53의 exosome은 12건으로 기준을 충족했으나, 11건일 경우 기준에 미달합니다.
- 트렌드 판정과 이후 실제 수요 간의 연관성은 검증하지 않았습니다.
- 운영 종료 후 2주 유지율은 트렌드 78%, 비교 키워드 32%였습니다. 그러나 검색어를 추가한 이후의 주차만 기준으로 하면 21%와 8%로 낮아져, 처음의 차이에 검색어 변경의 영향이 섞였을 가능성이 있습니다. 표본이 작아 기준의 효과는 판단할 수 없습니다.
- W53 게시물의 약 98%가 YouTube이며, TikTok은 주당 약 70~110건입니다. 브랜드 언급 비중은 수집한 표본의 결과로, 판매 점유율이 아닙니다.

## 5. 실행 방법

Python 3.12와 Anthropic, YouTube Data API, Apify 키가 필요합니다. 전체 실행에는 API 비용이 발생합니다.

```bash
cp .env.example .env               # API 키 입력
pip install -r requirements.txt
playwright install chromium
python init_db.py
python main.py build-catalog       # 제품 카탈로그 (최초 1회)
python main.py full                # 수집~리포트 생성
python -m tools.report.dashboard_builder db/kbeauty.db exports/dashboard
```

테스트는 API 키 없이 실행 가능합니다.

```bash
python -m unittest discover -s tests
```

## 6. 폴더 구조

```
airflow/      Docker 설정, DAG 3개 (주간 · YouTube 일간 · 월간 카탈로그)
agents/       수집 · 분석 · 판정 · 검증 단계와 실행 순서
tools/        수집기, 통계·LLM 분석, 품질 검사, 리포트
dashboard/    대시보드 소스
docs/         GitHub Pages 배포본
db/           테이블 정의
tests/        모멘텀 · 검증 · 대시보드 주차 테스트
```
