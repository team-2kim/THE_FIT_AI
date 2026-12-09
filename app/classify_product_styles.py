"""Suggest one theFit style per collected product for review."""

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path


STYLE_RULES = {
    "베이직/미니멀": (
        ("베이직", "미니멀", "미니멀룩"),
        ("basic", "minimal", "무지", "플레인"),
    ),
    "캐주얼": (
        ("캐주얼", "캐주얼룩"),
        ("casual", "후드티", "맨투맨", "스웨트셔츠", "hoodie", "sweatshirt"),
    ),
    "스트리트": (
        ("스트릿", "스트리트", "스트릿룩"),
        ("streetwear", "카고", "cargo", "그래피티", "graffiti", "배기", "baggy"),
    ),
    "클래식/포멀": (
        ("클래식", "포멀", "포멀룩"),
        ("formal", "테일러드", "tailored", "블레이저", "blazer", "수트", "suit", "옥스포드 셔츠"),
    ),
    "스포티": (
        ("스포티", "스포티룩", "애슬레저"),
        ("sporty", "athleisure", "러닝", "running", "트레이닝", "training", "트랙재킷", "track jacket"),
    ),
    "페미닌": (
        ("페미닌", "페미닌룩", "로맨틱", "로맨틱룩"),
        ("feminine", "romantic", "러플", "ruffle", "ruffled", "프릴", "frill", "레이스", "lace", "셔링", "shirring"),
    ),
}


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().strip().lstrip("#")


def suggest_style(product):
    name = normalize(product["name"])
    tags = {normalize(tag) for tag in product.get("source_style_tags") or []}
    matches = {
        style: [tag for tag in aliases if tag in tags]
        for style, (aliases, _) in STYLE_RULES.items()
    }
    if not any(matches.values()):
        matches = {
            style: [term for term in (*aliases, *terms) if re.search(
                rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", name
            )]
            for style, (aliases, terms) in STYLE_RULES.items()
        }
    candidates = {style: hits for style, hits in matches.items() if hits}
    evidence = " | ".join(f"{style}: {', '.join(hits)}" for style, hits in candidates.items())
    if len(candidates) == 1:
        return next(iter(candidates)), "후보", evidence
    return "", "복수 후보" if candidates else "근거 부족", evidence


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("products", type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()

    products = json.loads(args.products.read_text(encoding="utf-8-sig"))
    with args.output.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow([
            "source_product_id", "name", "source_product_url", "suggested_style",
            "status", "evidence", "approved_style",
        ])
        for product in products:
            writer.writerow([
                product["source_product_id"], product["name"], product["source_product_url"],
                *suggest_style(product), "",
            ])
    print(f"Wrote {len(products)} products")


if __name__ == "__main__":
    main()
