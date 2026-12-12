# 가상 피팅 프롬프트 실험

## V1

상의만 교체하고 얼굴, 체형, 자세, 전신 구도, 하의, 신발과 배경을 유지하도록 요청했다. 티셔츠의 색상, 패턴, 넥라인과 소매를 평가 항목에 맞춰 명시했다.

> Create one photorealistic full-body virtual try-on image. Image 1 is the person. Image 2 shows the reference T-shirt. Replace only the person's top with that T-shirt. Preserve the face, body proportions, pose, full-body framing, trousers, shoes and background. Preserve the T-shirt color, pattern, neckline, sleeves and visible details. Return the edited image.

샘플 VTO-001, 실행 VTO-001-R01에서 사용했다. 연결 오류로 결과 이미지가 없어 프롬프트 품질은 평가하지 못했다.

VTO-001-R02에서 같은 V1으로 이미지 생성에 성공했다(12.45초). 상의 교체와 인물의 정면 자세는 대체로 유지됐으나 발이 잘렸다. V2에서는 같은 모델과 입력으로 전신 프레이밍 지시만 강화해 비교한다.

VTO-001-R03은 동일한 V1로 GMS Gemini 3.1 Flash Image에서 생성했다. 발끝까지 포함됐다. 프롬프트 변경 없이 모델 및 호출 경로를 바꾼 결과다.

## V2 · 공통 코디 프롬프트

[실험 스크립트](run_first_gemini_test.py)의 OUTFIT_PROMPT는 세 체형에 공통으로 적용한다. 이미지 1은 대상 인물이며 이후 이미지는 순서대로 선택한 상품이다. CATEGORY_INSTRUCTIONS가 상품별로 교체할 부위와 레이어링을 지정한다.

- 인물의 얼굴, 체형 비율, 자세, 배경과 머리부터 발끝까지의 구도를 유지한다.
- 참조 사진에서는 지정한 상품의 색상, 형태, 기장과 디테일을 반영한다. 사진 속 다른 옷, 액세서리와 착용 연출은 참조하지 않는다.
- 상의는 별도 지시가 없으면 밑단을 밖으로 두고, 하의는 상품의 원래 밑위와 착용자의 허리 위치를 기준으로 표현한다.
- 아우터는 상의 위에 겹치고, 원피스는 기존 상·하의를 교체하며, 신발은 발 영역에 적용한다.

스트레이트 초기 결과에서는 블라우스가 반바지 안으로 들어갔다. 같은 상품 사진으로 V2를 실행한 뒤 블라우스 밑단과 반바지 밑위가 자연스럽게 유지되는지 비교한다. V2 결과는 아직 생성하지 않았다.
