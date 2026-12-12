import argparse
import base64
import os
from pathlib import Path
from time import monotonic

import httpx
from dotenv import dotenv_values

experiment = Path(__file__).resolve().parent
repo = experiment.parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gms", action="store_true", help="Use SSAFY GMS with Gemini 3.1 Flash Image")
    args = parser.parse_args()
    key_name = "GMS_API_KEY" if args.gms else "GEMINI_API_KEY"
    key = os.getenv(key_name) or dotenv_values(repo / ".env").get(key_name)
    if not key:
        raise SystemExit(f"{key_name} is missing.")
    model = "gemini-3.1-flash-image" if args.gms else "gemini-2.5-flash-image"
    base_url = "https://generativelanguage.googleapis.com"
    output_name = "VTO-001-gemini"
    if args.gms:
        base_url = "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com"
        output_name = "VTO-001-gms-gemini-3.1-flash-image"
    if list(experiment.glob(f"{output_name}.*")):
        raise SystemExit(f"{output_name} already has a result.")
    prompt = next(
        line.removeprefix("> ") for line in
        (experiment / "prompt-experiments.md").read_text(encoding="utf-8-sig").splitlines()
        if line.startswith("> Create one photorealistic full-body")
    )
    parts = [{"text": prompt}]
    for name, mime in (("natural-model.png", "image/png"), ("sample-tshirt.jpg", "image/jpeg")):
        data = (experiment / "samples" / name).read_bytes()
        parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode("ascii")}})

    started = monotonic()
    try:
        response = httpx.post(
            f"{base_url}/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json={"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["IMAGE"]}},
            timeout=httpx.Timeout(90, connect=10),
        )
    except httpx.RequestError as error:
        raise SystemExit(f"{type(error).__name__} after {monotonic() - started:.2f}s") from None

    print(f"HTTP {response.status_code} | {monotonic() - started:.2f}s")
    payload = response.json()
    if response.is_error:
        raise SystemExit(payload.get("error", {}).get("status", "Gemini request failed"))
    print("Model:", payload.get("modelVersion"), "| Usage:", payload.get("usageMetadata"))
    extensions = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
    for candidate in payload.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            image = part.get("inlineData")
            if image:
                output = experiment / f"{output_name}.{extensions[image['mimeType']]}"
                with output.open("xb") as stream:
                    stream.write(base64.b64decode(image["data"], validate=True))
                print("Image:", output)
                return
    raise SystemExit("Gemini returned no image.")


if __name__ == "__main__":
    main()
