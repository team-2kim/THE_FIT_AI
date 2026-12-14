# THE FIT AI

THE FIT의 Python AI 서버입니다. 설문 응답으로 체형을 분석하고, 인물 사진에 선택한 상품을 입힌 가상 피팅 이미지를 생성합니다. 피팅 결과와 상품 정보, 체형 분석 결과를 바탕으로 코디가 어울리는 이유와 스타일링 팁을 제공합니다.

## 주요 기능

### 체형 분석

- 설문 V1·V2 응답을 규칙에 따라 채점해 스트레이트(`STRAIGHT`), 웨이브(`WAVE`), 내추럴(`NATURAL`) 중 대표 유형을 판정합니다. 판정 결과와 함께 유형별 점수와 체형 태그를 반환합니다.
- 판정 기준을 충족하지 못하면 판정을 보류합니다. 설문 V2 응답에는 추천 유형과 후보 유형을 담는 필드도 포함됩니다.
- 확정된 유형과 설문 근거를 Gemini 3.1 Flash-Lite로 설명합니다. 판정 보류 또는 설명 생성 실패 시에는 템플릿으로 작성한 설명을 반환합니다.

### 가상 피팅

- 인물 이미지 한 장과 상품 이미지 한 장 이상을 받아, 여러 상품을 함께 착용한 모습을 모델 호출 한 번으로 생성합니다.
- 상의(`TOP`), 하의(`BOTTOM`), 아우터(`OUTER`), 원피스(`DRESS`), 신발(`SHOES`)에 맞는 지시를 공통 프롬프트에 추가합니다.
- SSAFY GMS를 통해 Gemini 3.1 Flash Image를 호출하고, 피팅 결과를 JPEG 이미지로 반환합니다.

### 어울림 분석

- 가상 피팅 결과 이미지와 상품 정보를 Gemini 3.1 Flash-Lite에 전달해 코디 요약, 상품별 어울리는 이유와 디자인 요소, 스타일링 팁, 대안 코디를 반환합니다.
- 체형 유형이 확정되면 설문 근거와 상품 디자인을 연결한 개인화 분석(`PERSONALIZED`)을 제공합니다. 체형 판정이 보류되면 상품과 착장 이미지를 바탕으로 일반 분석(`GENERAL`)을 제공합니다.
- 생성 결과에 요청 상품이 빠짐없이 포함됐는지, 개인화 설명이 전달된 설문 근거를 정확히 인용하는지 검증합니다.

### 상품 데이터 준비

- 저장한 무신사 상품 HTML에서 상품 정보를 추출하고 스타일 분류 결과를 검수합니다. 상품 이미지는 S3에 업로드하고 상품 정보와 이미지 키는 로컬 MySQL DB에 등록합니다.
- 처음 등록하는 환경과 기존 환경에서 상품을 추가하는 절차는 [무신사 상품 등록 가이드](docs/musinsa-local-import.md)를 참고합니다.

## 내부 API

THE FIT 백엔드는 AI 서버에 요청을 보낼 때 `Authorization: Bearer <서비스 토큰>` 헤더에 각 API에 해당하는 토큰을 전달합니다.

| 기능 | 메서드 및 경로 | 요청 | 성공 응답 |
| --- | --- | --- | --- |
| 체형 분석 | `POST /internal/v1/body-analyses` | JSON · `requestId`, `surveyVersion`, `surveyAnswers` | JSON · 판정 상태, 체형 유형, 점수, 설명 |
| 가상 피팅 | `POST /internal/v1/virtual-fittings` | multipart · `requestId`, `personImage`, `garments`, `garmentImage` | `image/jpeg` 바이너리와 `X-Request-Id`, `X-Model-Version` 헤더 |
| 어울림 분석 | `POST /internal/v1/styling-reports` | multipart · `metadata`와 `fittingImage` | JSON · 분석 유형, 코디 요약, 상품별 분석, 스타일링 팁 |

가상 피팅 요청에서 `garments`는 `productId`와 `garmentCategory`를 담은 객체의 JSON 배열 문자열입니다. 각 상품의 이미지를 배열 순서에 맞춰 `garmentImage` 필드로 전송합니다. 인물·상품 이미지는 JPEG, PNG, WebP를 지원하며 파일당 최대 10MB입니다.

어울림 분석 요청의 `metadata`는 `requestId`, `fittingId`, `bodyProfile`, `products`를 담은 JSON 문자열입니다. 가상 피팅 API가 반환한 JPEG 이미지를 `fittingImage`에 첨부합니다. 이미지 용량은 최대 10MB입니다.

## 로컬 실행

AI API 서버는 Python 3.11, FastAPI, Uvicorn을 사용합니다. 명령은 저장소 루트에서 실행합니다.

### 1. 가상환경과 환경변수 파일 준비

**Windows (PowerShell)**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
```

**macOS (Terminal)**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
cp .env.example .env
```

기존 `.env`가 있다면 그대로 사용하고, `.env.example`과 비교해 새로 필요한 항목을 추가합니다.

### 2. 의존성 설치 및 환경변수 설정

```bash
python -m pip install -r requirements.txt
```

| 환경변수 | 용도 |
| --- | --- |
| `BODY_ANALYSIS_SERVICE_TOKEN` | 체형 분석 API 호출에 사용하는 서비스 토큰 |
| `VIRTUAL_FITTING_SERVICE_TOKEN` | 가상 피팅 API 호출에 사용하는 서비스 토큰 |
| `STYLING_REPORT_SERVICE_TOKEN` | 어울림 분석 API 호출에 사용하는 서비스 토큰 |
| `GEMINI_API_KEY` | 체형 분석 설명 및 어울림 분석 생성에 사용하는 Gemini API 키 |
| `GMS_API_KEY` | 가상 피팅 이미지 생성에 사용하는 SSAFY GMS API 키 |

서비스 토큰은 백엔드의 호출 설정과 같은 값으로 맞춥니다. 헬스 체크는 키 없이 실행할 수 있으며, 체형 분석은 Gemini 키가 비어 있으면 템플릿 설명을 반환합니다. `.env`는 Git에 커밋하지 않습니다.

### 3. 서버 실행 및 확인

```bash
python -m uvicorn app.main:app --reload
```

| 항목 | 주소 |
| --- | --- |
| Swagger UI | [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| 헬스 체크 | [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health) |

헬스 체크가 정상이면 `{"status":"UP"}`이 반환됩니다. 기본 포트가 사용 중이면 실행 명령 뒤에 `--port 8001`을 붙입니다.

### 4. 테스트

```bash
python -m pytest -q
```

테스트는 체형 판정, 멀티파트 요청 검증, 가상 피팅 이미지 응답, 어울림 분석 결과 검증을 다룹니다. 테스트에서 외부 모델 호출은 모킹합니다.

## 저장소 구성

| 경로 | 역할 |
| --- | --- |
| `app/main.py` | FastAPI 진입점과 라우터 등록 |
| `app/body_analysis_api.py`, `app/api/` | 체형 분석, 가상 피팅, 어울림 분석 요청 처리 |
| `app/services/` | 체형 판정 규칙, 모델 연동, 프롬프트, 응답 검증 |
| `app/schemas/` | 어울림 분석 요청·응답 스키마 |
| `app/register_musinsa_batch.py` | 무신사 상품 데이터 일괄 등록 |
| `docs/`, `experiments/` | 설계 문서와 실험 기록 |
| `tests/` | 주요 기능의 테스트 |

## 관련 문서

| 기능 | 문서 |
| --- | --- |
| 체형 분석 | [체형 분석 규칙 설계](docs/body-analysis/body-analysis-rule-design.md) · [설문 응답 매핑](docs/body-analysis/body-analysis-response-mapping.md) · [Gemini 설명 실험](experiments/gemini/body-analysis-explanation.md) |
| 가상 피팅 | [모델 평가](docs/fitting/model-evaluation.md) · [공통 코디 프롬프트 실험](docs/fitting/prompt-experiments.md) |
| 어울림 분석 | [스타일링 리포트 프롬프트 실험](docs/styling-report/prompt-experiments.md) |
