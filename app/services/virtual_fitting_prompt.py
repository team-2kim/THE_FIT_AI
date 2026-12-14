from collections.abc import Iterable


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


def build_outfit_prompt(garments: Iterable[tuple[str, str]]) -> str:
    instructions = [
        f"Image {index}: apply only the {description} (role: {category}). {CATEGORY_INSTRUCTIONS[category]}"
        for index, (category, description) in enumerate(garments, start=2)
    ]
    return "\n".join([OUTFIT_PROMPT, *instructions])
