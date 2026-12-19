import argparse
import base64
import os
import sys
from pathlib import Path
from time import monotonic

import httpx
from dotenv import dotenv_values

experiment = Path(__file__).resolve().parent
repo = experiment.parents[1]


if not __package__:
    sys.path.insert(0, str(repo))

from app.services.virtual_fitting_prompt import build_outfit_parts


OUTFITS = {
    "straight": (
        "straight-model.png",
        (("sample_blous.jpg", "top", "gray blouse"),
         ("sample_shorts.jpg", "bottom", "black pleated shorts"),
         ("sample_shoes.jpg", "shoes", "loafers")),
    ),
    "wave": (
        "wave-model.png",
        (("sample_onepiece.jpg", "dress", "dress"),),
    ),
    "natural": (
        "natural-model.png",
        (("sample_outer.jpg", "outerwear", "outerwear"),
         ("sample_pants.jpg", "bottom", "pants")),
    ),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gms", action="store_true", help="Use SSAFY GMS with Gemini 3.1 Flash Image")
    parser.add_argument("--outfit", choices=OUTFITS, help="Select one GMS outfit case")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list inputs without calling the API")
    args = parser.parse_args()
    if args.outfit and not args.gms:
        parser.error("--outfit requires --gms")
    key_name = "GMS_API_KEY" if args.gms else "GEMINI_API_KEY"
    key = os.getenv(key_name) or dotenv_values(repo / ".env").get(key_name)
    model = "gemini-3.1-flash-image" if args.gms else "gemini-2.5-flash-image"
    base_url = "https://generativelanguage.googleapis.com"
    output_name = "VTO-001-gemini"
    if args.gms:
        base_url = "https://gms.ssafy.io/gmsapi/generativelanguage.googleapis.com"
        output_name = "VTO-001-gms-gemini-3.1-flash-image"
    if args.outfit:
        person, garments = OUTFITS[args.outfit]
        names = (person, *(filename for filename, _, _ in garments))
        output_name = f"VTO-outfit-{args.outfit}-gms-v5"
    else:
        names = ("natural-model.png", "sample-tshirt.jpg")
        prompt = next(
            line.removeprefix("> ") for line in
            (experiment / "prompt-experiments.md").read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("> Create one photorealistic full-body")
        )

    paths = [experiment / "samples" / name for name in names]
    for path in paths:
        if not path.is_file() or path.stat().st_size == 0:
            raise SystemExit(f"Missing or empty sample: {path.name}")
    images = []
    for path in paths:
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        images.append({"inlineData": {"mimeType": mime, "data": data}})
    if args.outfit:
        parts = build_outfit_parts(
            ((category, description) for _, category, description in garments), images
        )
    else:
        parts = [{"text": prompt}, *images]

    if args.dry_run:
        print(f"{model}: {', '.join(names)} -> {output_name}.*")
        image_names = iter(names)
        for part in parts:
            print(part["text"] if "text" in part else f"[image: {next(image_names)}]")
        return
    if list(experiment.glob(f"{output_name}.*")):
        raise SystemExit(f"{output_name} already has a result.")
    if not key:
        raise SystemExit(f"{key_name} is missing.")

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
