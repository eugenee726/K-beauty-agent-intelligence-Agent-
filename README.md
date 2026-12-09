# 💄 K-beauty Trend Radar
> 미국 SNS(TikTok·YouTube)와 리테일(Olive Young Global·Sephora) 데이터를 매주 수집·교차 분석하여 **지금 뜨는 K-뷰티 니즈와 브랜드 대화 점유율을 자동 판정하는 Airflow 분석 파이프라인**입니다.

🌐 **[라이브 인터랙티브 대시보드 바로가기](https://eugenee726.github.io/K-beauty-agent-intelligence-Agent-/)** *(URL 파라미터 `?w=2026-W47#trends` 형태로 주차·화면 바로 이동 가능)*

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Airflow](https://img.shields.io/badge/Apache_Airflow-AWS_Lightsail-017CEE?logo=apacheairflow&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-Sonnet_%26_Opus-D97757)
![Playwright](https://img.shields.io/badge/Playwright-Scraping-2EAD33?logo=playwright&logoColor=white)

---

## 📌 1. 프로젝트 개요 (Executive Summary)

* **기획 배경:** 해외 K-뷰티 수요는 SNS에서 시작해 리테일 구매와 방한 쇼핑으로 이어지지만, 데이터가 플랫폼별로 파편화되어 *'무엇이 왜 뜨는지, 누가 시장을 선점했는지'* 한눈에 파악하기 어렵습니다. 아모레퍼시픽 공모전 과제에서 출발해, 현재는 **43개 브랜드(1,534개 제품 · 전체 카탈로그 1,736개)**를 동일 기준으로 추적하는 브랜드 중립 파이프라인으로 운영 중입니다.
* **핵심 엔지니어링 성과:**
  * **환각(Hallucination) 원천 차단 아키텍처:** LLM(Claude Sonnet)은 캡션 기반 소비자 니즈 요약만 수행하고, 트렌드·대화 점유·액션 판정은 **100% 결정론적 Python 코드 및 수식**으로 분리했습니다.
  * **이중 검증으로 오류 34건 적발:** 1차 규칙 검사(통과율 67%, 96/143)와 2차 교차 모델 검증(Claude Opus, 통과율 58%, 73/125)을 도입해 LLM의 미언급 브랜드 카운팅 등 오류 34건을 검출하고 브랜드 집계를 코드로 이관했습니다.
  * **주간 자동화 운영:** AWS Lightsail 위 Docker 기반 Apache Airflow로 매주 목요일 18:30(KST) 정기 수집부터 정적 대시보드 배포까지 자동 실행합니다.

[![대시보드 개요 화면](https://private-user-images.githubusercontent.com/173678186/735426725-f588185e-a81d-4a1c-82df-2b7136161990.png?jwt=eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJnaXRodWIuY29tIiwiYXVkIjoicmF3LmdpdGh1YnVzZXJjb250ZW50LmNvbSIsImtleSI6ImtleTUiLCJleHAiOjE3OTY4MTg0OTcsIm5iZiI6MTc5NjgxODE5NywicGF0aCI6Ii8xNzM2NzgxODYvNzM1NDI2NzI1LWY1ODgxODVlLWE4MWQtNGExYy04MmRmLTJiNzEzNjE2MTk5MC5wbmc_WC1BbXotQWxnb3JpdGhtPUFXUzQtSE1BQy1TSEEyNTYmWC1BbXotQ3JlZGVudGlhbD1BS0lBVkNPRFlMU0E1M1BRSzRaQSUyRjIwMjYxMjA5JTJGdXMtZWFzdC0xJTJGczMlMkZhd3M0X3JlcXVlc3QmWC1BbXotRGF0ZT0yMDI2MTIwOVQxMjA5NTdaJlgtQW16LUV4cGlyZXM9MzAwJlgtQW16LVNpZ25hdHVyZT03MjlhNzdjNWZmMmZhMTM5MDY1MzE3NDU2MGVhMjMyN2FhMzU4ZDRmNzBkNjFmMGQzYjk2ZDhhZjE0YWEwNWU0JlgtQW16LVNpZ25lZEhlYWRlcnM9aG9zdCZyZXNwb25zZS1jb250ZW50LXR5cGU9aW1hZ2UlMkZwbmcifQ.Oys4q2zETwfGWESAhcdm6cAxx0QLVd07TxH1r-BK5_I)](https://eugenee726.github.io/K-beauty-agent-intelligence-Agent-/)

---

## ⚙️ 2. 파이프라인 아키텍처

```mermaid
flowchart LR
    A[다중 채널 수집<br/>TikTok·YT·OY·Sephora] --> B[데이터 품질 검사<br/>최소 건수·빈 본문 필터]
    B --> C[통계 탐지<br/>Z-Score & 모멘텀]
    C --> D[심층 캡션 수집 &<br/>LLM 니즈 추출]
    D --> E[결정론적 의사결정<br/>점유율·4분면·방한점수]
    E --> F[이중 검증<br/>규칙 + Opus 교차판정]
    F --> G[HTML 리포트 &<br/>정적 대시보드 배포]
