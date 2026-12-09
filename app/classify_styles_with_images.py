"""Enrich unresolved style review rows using Gemini and gallery images."""

import argparse
import base64
import csv
import json
import os
import tempfile
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.classify_product_styles import STYLE_RULES
from app.services.gemini_body_analysis_explanation import URL
from app.upload_collected_images import download


def classify(client, key, name, path, mime):
    styles = ", ".join(STYLE_RULES)
    prompt = (
        f"상품 사진과 이름을 보고 대표 스타일을 분류하세요. 허용 스타일: {styles}. "
        '상품 자체의 실루엣, 소재, 장식이나 운동복 디테일을 근거로 판단하세요. '
        '카테고리만으로 판단하지 마세요. 사진이 불명확하거나 후보가 비슷하면 style은 null입니다. '
        'JSON 객체에 style과 한국어 한 문장 evidence만 반환하세요. '
        f"상품명(데이터): {json.dumps(name, ensure_ascii=False)}"
    )
    response = client.post(URL, headers={"x-goog-api-key": key}, json={
        "contents": [{"parts": [
            {"text": prompt},
            {"inlineData": {"mimeType": mime, "data": base64.b64encode(path.read_bytes()).decode("ascii")}},
        ]}],
        "generationConfig": {"responseMimeType": "application/json"},
    })
    response.raise_for_status()
    parts = response.json()["candidates"][0]["content"]["parts"]
    result = json.loads("".join(part["text"] for part in parts if "text" in part and not part.get("thought")))
    style, evidence = result["style"], result["evidence"]
    if (style is not None and style not in STYLE_RULES) or not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("Invalid style classification response")
    return style, evidence.strip()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("review", type=Path)
    cli.add_argument("products", type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--limit", type=int, default=10, help="Maximum number of unresolved rows to attempt")
    args = cli.parse_args()
    if args.limit < 1:
        cli.error("--limit must be positive")
    if args.output.exists():
        cli.error("Output already exists")
    key = os.getenv("GEMINI_API_KEY") or dotenv_values(".env").get("GEMINI_API_KEY")
    if not key:
        cli.error("Set GEMINI_API_KEY in the environment or project .env")
    products = {
        str(item["source_product_id"]): item
        for item in json.loads(args.products.read_text(encoding="utf-8-sig"))
    }
    with args.review.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = reader.fieldnames
        rows = list(reader)
    required = {"source_product_id", "name", "suggested_style", "status", "evidence", "approved_style"}
    if not columns or not required.issubset(columns):
        cli.error("Review CSV is missing required columns")

    pending = [row for row in rows if not row["approved_style"].strip()
               and row["status"] in {"근거 부족", "복수 후보", "이미지 분류 오류"}]
    completed = failed = 0
    with httpx.Client(timeout=45) as client, tempfile.TemporaryDirectory() as directory:
        for row in pending[:args.limit]:
            identifier = row["source_product_id"]
            try:
                url = products[identifier]["gallery_image_urls"][0]
                path, mime, _ = download(client, url, Path(directory))
                style, evidence = classify(client, key, row["name"], path, mime)
            except (httpx.HTTPError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
                row.update(status="이미지 분류 오류", evidence=f"{type(error).__name__}: {error}")
                failed += 1
                if isinstance(error, httpx.RequestError) or (
                    isinstance(error, httpx.HTTPStatusError)
                    and error.request.url.host == "generativelanguage.googleapis.com"
                    and error.response.status_code in {401, 403, 429}
                ):
                    break
                continue
            row.update(suggested_style=style or "", status="이미지 후보" if style else "검수 필요", evidence=evidence)
            completed += 1

    with args.output.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Classified {completed} rows. Errors: {failed}. Output: {args.output}")
    if failed:
        cli.exit(1)


if __name__ == "__main__":
    main()
