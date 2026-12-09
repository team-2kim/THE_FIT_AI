"""Prepare and register a manually saved batch of Musinsa product pages."""

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

from app.apply_approved_styles import build_sql


def run(module, *args):
    subprocess.run(
        [sys.executable, "-m", f"app.{module}", *map(str, args)], check=True
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Extract saved HTML and generate a style review CSV")
    prepare.add_argument("html", type=Path)
    prepare.add_argument("batch", type=Path)
    register = commands.add_parser("register", help="Import a reviewed batch, upload galleries and register products")
    register.add_argument("batch", type=Path)
    register.add_argument("--db-env", type=Path, required=True)
    register.add_argument("--bucket", required=True)
    register.add_argument("--profile", default="thefit")
    register.add_argument("--region", default="ap-southeast-2")
    register.add_argument("--apply", action="store_true", help="Commit products and product_images")
    args = parser.parse_args()
    products = args.batch / "products.json"
    review = args.batch / "styles.csv"

    try:
        if args.command == "prepare":
            args.batch.mkdir(parents=True, exist_ok=True)
            if products.exists() or review.exists():
                raise ValueError("Choose a new batch directory to preserve the existing review")
            run("collect_musinsa", args.html, "--output", products)
            run("classify_product_styles", products, "--output", review)
            return

        records = json.loads(products.read_text(encoding="utf-8-sig"))
        identifiers = [record["source_product_id"] for record in records]
        if not identifiers or any(not identifier.isascii() or not identifier.isdecimal() for identifier in identifiers):
            raise ValueError("Expected numeric Musinsa product IDs")
        with review.open(encoding="utf-8-sig", newline="") as source:
            reviewed_ids = {row["source_product_id"].strip() for row in csv.DictReader(source)}
        count, _ = build_sql(review)
        if count != len(identifiers) or reviewed_ids != set(identifiers):
            raise ValueError("The style review must contain one approved row for each batch product")

        database = ("--db-env", args.db_env)
        targets = [argument for identifier in identifiers for argument in ("--product-id", identifier)]
        run("import_collected_products", products, *database)
        run("apply_approved_styles", review, *database)
        run("upload_collected_images", *targets, *database,
            "--bucket", args.bucket, "--profile", args.profile, "--region", args.region)
        run("register_musinsa_products", *targets, *database, *(("--apply",) if args.apply else ()))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
