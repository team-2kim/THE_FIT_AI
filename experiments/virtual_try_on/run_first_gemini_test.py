import argparse
import base64
import os
from pathlib import Path
from time import monotonic

import httpx
from dotenv import dotenv_values

experiment = Path(__file__).resolve().parent
repo = experiment.parents[1]


CATEGORY_INSTRUCTIONS = {
    "top": (
        "Replace the existing top. Preserve the original hem shape and length. "
        "Keep the top untucked unless requested otherwise. Where the hem overlaps "
        "the waistband, let it fall visibly over the waistband."
    ),
    "bottom": (
        "Replace the existing bottom. Preserve its rise, leg shape, and visible pleats. "
        "Place the waistband at the height implied by the garment's rise on the target person."
    ),
    "outerwear": (
        "Layer it over the selected top or dress. If neither is selected, layer it over the existing top or dress."
    ),
    "dress": "Replace the existing top and bottom with the dress. Keep any selected outerwear over the dress.",
    "shoes": "Fit the shoes to both feet while preserving the foot position.",
}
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
OUTFIT_PROMPT = (
    "Create one photorealistic full-body virtual try-on image. Image 1 is the target person. "
    "Dress the person in all selected items together as one outfit, using each item in its listed role. "
    "Use each reference only for the listed garment. Ignore other garments, accessories, "
    "and styling in the reference photos. Preserve each selected garment's visible color, "
    "pattern, cut, length, visible details, and intended fit. Preserve the target person's face, "
    "body proportions, pose, background, and all clothing or footwear outside the requested changes. "
    "Keep the entire head and both feet inside the original full-body framing. "
    "Determine where items overlap from their lengths, shapes, and the person's pose. "
    "Where garments overlap, render the outer layer in front and show only the naturally visible "
    "parts of the inner layers. Leave room for the layers underneath. Let the fabric hang naturally, "
    "with distinct edges, soft folds, and contact shadows where fabrics meet. "
    "Match the lighting in Image 1. Return one edited image."
)


def build_outfit_prompt(garments):
    instructions = [
        f"Image {index}: apply only the {description} (role: {category}). {CATEGORY_INSTRUCTIONS[category]}"
        for index, (_, category, description) in enumerate(garments, start=2)
    ]
    return "\n".join([OUTFIT_PROMPT, *instructions])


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
        prompt = build_outfit_prompt(garments)
        output_name = f"VTO-outfit-{args.outfit}-gms-v3"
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
    if args.dry_run:
        print(f"{model}: {', '.join(names)} -> {output_name}.*")
        print(prompt)
        return
    if list(experiment.glob(f"{output_name}.*")):
        raise SystemExit(f"{output_name} already has a result.")
    if not key:
        raise SystemExit(f"{key_name} is missing.")

    parts = [{"text": prompt}]
    for path in paths:
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        parts.append({"inlineData": {"mimeType": mime, "data": data}})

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
