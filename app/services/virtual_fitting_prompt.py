from collections.abc import Iterable


CATEGORY_INSTRUCTIONS = {
    "top": (
        "Replace the existing top using only the upper-body garment from this reference. Preserve its neckline, sleeves (including sleeveless cuts), hem shape and length. "
        "Keep the top untucked unless requested otherwise. Where the hem overlaps "
        "the waistband, let it fall visibly over the waistband."
    ),
    "bottom": (
        "Replace the existing bottom using only the trousers, shorts or skirt from this reference. Never copy its top, outerwear or footwear. Preserve its rise, silhouette, hem and visible pleats. "
        "Place the waistband at the height implied by the garment's rise on the target person."
    ),
    "outerwear": (
        "Use only the outerwear from this reference and layer it over the selected top or dress. If neither is selected, layer it over the existing top or dress."
    ),
    "dress": "Replace the existing top and bottom with only the dress from this reference. Keep any selected outerwear over the dress.",
    "shoes": "Replace existing footwear or bare feet with the footwear from this reference on both feet. Preserve its shape, color, details and shaft height, including tall boots. Keep the original foot position.",
}

OUTFIT_PROMPT = (
    "Create one photorealistic full-body virtual try-on image. "
    "The target person image is the only image to edit. Each subsequent garment image "
    "has an explicit role in the text immediately before it. Treat these as separate "
    "item references, not complete outfit references. The role labels are authoritative. "
    "Use every selected item together in one outfit. A garment reference may contain "
    "a model wearing other clothes: ignore every item outside its assigned role. "
    "Never use one reference to replace a garment assigned to another reference. "
    "Preserve each selected garment's visible color, pattern, cut, length, details and intended fit. "
    "Treat this as a localized clothing edit of the target image, not a new portrait or a recreation of the model. "
    "Fit the selected clothes to the existing body; never reshape the body to fit the clothes. "
    "Preserve the target person's face, underlying body shape, pose, background, and clothing or "
    "footwear outside the requested changes. Keep the entire head and both feet in the original framing. "
    "Determine natural overlaps from garment lengths, shapes and the person's pose. "
    "Render outer layers in front with only naturally visible parts of inner layers, "
    "leaving room for layers underneath. Use natural folds, distinct edges and contact shadows. "
    "Match the lighting of the target image."
)

TARGET_INSTRUCTION = (
    "Image 1 [TARGET PERSON]: Edit only the person in the following image. "
    "This image is the sole source of the person's identity, anatomy and pose. "
    "Preserve the exact underlying body proportions: shoulder width, torso length and shape, "
    "waist and hip width, arm and leg lengths and thickness, and overall height. "
    "Keep the original positions and angles of the shoulders, elbows, wrists, hips, knees and ankles, "
    "including arm spacing, hand position, stance, and the distance between the feet. "
    "Do not slim, enlarge, lengthen, shorten, retouch or reposition any body part. "
    "Keep the original camera viewpoint, aspect ratio, subject scale and placement, and background. "
    "Natural changes to the visible clothing silhouette and the coverage of skin are allowed; "
    "changes to the underlying body geometry are not."
)


def build_outfit_parts(
    garments: Iterable[tuple[str, str]], images: list[dict]
) -> list[dict]:
    roles = list(garments)
    if len(images) != len(roles) + 1:
        raise ValueError("Expected one target image and one image for each garment")

    parts = [{"text": OUTFIT_PROMPT}, {"text": TARGET_INSTRUCTION}, images[0]]
    selections = []
    for index, ((category, description), image) in enumerate(
        zip(roles, images[1:], strict=True), start=2
    ):
        label = f"Image {index} [{category.upper()}]"
        parts.extend([
            {"text": (
                f"{label}: Use only the {description} in the following image. "
                f"{CATEGORY_INSTRUCTIONS[category]} "
                "Ignore all other garments and accessories in this reference, "
                "even if they form a matching outfit. Do not copy the reference model's body shape, pose or proportions."
            )},
            image,
        ])
        selections.append(f"{category.upper()} from Image {index}")

    parts.append({"text": (
        f"Required items ({len(roles)}): {', '.join(selections)}. "
        "Before returning the image, check that every selected item is present in its own role "
        "and no item from the wrong reference has been copied. Do not omit, substitute "
        "or invent selected items, even if a reference model's outfit looks more coordinated. "
        "Allow only natural occlusion from selected garment layers; do not leave selected footwear "
        "unapplied or revert selected regions to the target's original clothing. "
        "Also compare the result with Image 1: preserve the same body geometry, joint positions, pose, "
        "camera framing and aspect ratio. Adapt the garments to the person, not the person to the garments. "
        "Return exactly one edited image, with no text or labels."
    )})
    return parts
