# 가상 피팅 프롬프트 실험

## V1

상의만 교체하고 얼굴, 체형, 자세, 전신 구도, 하의, 신발과 배경을 유지하도록 요청했다. 티셔츠의 색상, 패턴, 넥라인과 소매를 평가 항목에 맞춰 명시했다.

> Create one photorealistic full-body virtual try-on image. Image 1 is the person. Image 2 shows the reference T-shirt. Replace only the person's top with that T-shirt. Preserve the face, body proportions, pose, full-body framing, trousers, shoes and background. Preserve the T-shirt color, pattern, neckline, sleeves and visible details. Return the edited image.

샘플 VTO-001, 실행 VTO-001-R01에서 사용했다. 연결 오류로 결과 이미지가 없어 프롬프트 품질은 평가하지 못했다.

VTO-001-R02에서 같은 V1으로 이미지 생성에 성공했다(12.45초). 상의 교체와 인물의 정면 자세는 대체로 유지됐으나 발이 잘렸다. V2에서는 같은 모델과 입력으로 전신 프레이밍 지시만 강화해 비교한다.

VTO-001-R03은 동일한 V1로 GMS Gemini 3.1 Flash Image에서 생성했다. 발끝까지 포함됐다. 프롬프트 변경 없이 모델 및 호출 경로를 바꾼 결과다.
