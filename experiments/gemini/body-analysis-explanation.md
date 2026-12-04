# Gemini 체형 분석 설명 실험

| 시점 | 모델과 입력 | 결과 |
| --- | --- | --- |
| 첫 연결 테스트 | Gemini 3.1 Flash-Lite, 웨이브와 근거 두 개를 직접 입력 | 사용자 로컬에서 HTTP 200. 설문에 없던 부드러운 곡선미와 여성스러운 스타일 추천이 추가됨 |
| 판정 함수 연동 | 같은 모델, 실제 판정 함수가 반환한 웨이브와 근거 세 개 | 모의 응답으로 프롬프트와 반환값 확인. 실제 호출은 ConnectError로 기본 안내 반환 |
| 예외 검증 | 판정 보류, 연결 실패, 빈 후보 목록 | 보류 시 요청 생략. 실패와 빈 후보 목록에서는 기본 설명 반환 |

## 프롬프트 변경

판정된 유형을 고정하고 그 유형의 점수에 반영된 설문 근거만 전달한다. 설문 응답이라는 점을 밝히고 근거를 빠짐없이 사용하도록 요청한다. 새로운 신체 특징, 스타일 추천, 성별 표현을 추가하지 않도록 명시했다. 실제 생성 문구가 이 조건을 지키는지는 로컬 재호출에서 확인해야 한다.

## 로컬 재현

프로젝트 루트에서 실행한다.

```powershell
@'
from app.services.body_analysis import ANSWER_TYPES, analyze_body_type
from app.services.gemini_body_analysis_explanation import explain_body_analysis_with_gemini

answers = dict.fromkeys(ANSWER_TYPES, "UNKNOWN")
answers.update(Q1="THIN", Q2="SLOPED", Q5="THIN_FLAT")
result = analyze_body_type(answers)
print(result.representative_type)
print(explain_body_analysis_with_gemini(result))
'@ | .\.venv\Scripts\python.exe -X utf8 -
```
