"""Register mapped Musinsa products and their S3 gallery keys in theFit."""

import argparse
import subprocess
from pathlib import Path

from dotenv import dotenv_values

from app.collect_musinsa import ATTRIBUTE_FIELDS
from app.import_collected_products import sql_text
from app.upload_collected_images import mysql


CATEGORY_GROUPS = {
    "T_SHIRT": "001001 001003 001010 001011",
    "SHIRT_BLOUSE": "001002",
    "SWEATSHIRT_HOODIE": "001004 001005",
    "KNIT_SWEATER": "001006",
    "JACKET_JUMPER": "002001 002003 002004 002018 002022",
    "COAT": "002007 002008 002024",
    "PADDED_OUTER": "002012 002027",
    "CARDIGAN": "002020",
    "DENIM": "003002",
    "TRAINING_PANTS": "003004",
    "COTTON_PANTS": "003007",
    "SLACKS": "003008",
    "SHORTS": "003009",
    "DRESS": "100001 100002 100003",
    "SKIRT": "100004 100005 100006",
    "DRESS_SHOES_LOAFERS": "103001",
    "BOOTS": "103002",
    "SANDALS_SLIPPERS": "103003",
    "SNEAKERS": "103004 103005",
}

GALLERY = """JSON_TABLE(cp.images, '$[*]' COLUMNS (
    kind VARCHAR(16) PATH '$.image_type',
    s3_key VARCHAR(1024) PATH '$.image_s3_key',
    sort_order INT PATH '$.sort_order'
))"""


def registration_sql(ids, apply):
    # Musinsa shoe codes can include a third category level.
    category_code = """CASE
        WHEN cp.source_category_code = '103007001' THEN '103002'
        WHEN cp.source_category_code = '103007002' THEN '103003'
        WHEN cp.source_category_code REGEXP '^103[0-9]{6}$'
        THEN LEFT(cp.source_category_code, 6)
        ELSE cp.source_category_code
    END"""
    mapping = f"CASE ({category_code})\n" + "\n".join(
        f"WHEN '{source}' THEN '{target}'"
        for target, codes in CATEGORY_GROUPS.items()
        for source in codes.split()
    ) + "\nEND"
    columns = ", ".join(ATTRIBUTE_FIELDS)
    attributes = ", ".join(f"cp.{key}" for key in ATTRIBUTE_FIELDS)
    assignments = ", ".join(
        f"p.{key} = COALESCE(p.{key}, cp.{key})" for key in ATTRIBUTE_FIELDS
    )
    statements = ["START TRANSACTION;"]
    for identifier in ids:
        match = f"cp.source = 'MUSINSA' AND cp.source_product_id = {sql_text(identifier)}"
        statements.extend([
            f"""UPDATE products AS p
                JOIN product_images AS pi ON pi.product_id = p.product_id AND pi.display_order = 0
                JOIN collected_products AS cp ON {match}
                    AND pi.image_url LIKE CONCAT('musinsa/', cp.source_product_id, '/%')
                SET {assignments};""",
            "SET @updated := ROW_COUNT();",
            f"""INSERT INTO products (category_id, style_id, product_name, price, {columns})
                SELECT c.category_id, s.style_id, cp.name, cp.sale_price, {attributes}
                FROM collected_products AS cp
                JOIN categories AS c ON c.category_code = ({mapping})
                JOIN styles AS s ON s.style_name = JSON_UNQUOTE(JSON_EXTRACT(cp.source_style_tags, '$[0]'))
                WHERE {match}
                  AND cp.sale_price BETWEEN 0 AND 2147483647
                  AND EXISTS (SELECT 1 FROM {GALLERY} AS img
                      WHERE img.kind = 'GALLERY' AND img.sort_order = 0 AND img.s3_key <> '')
                  AND NOT EXISTS (SELECT 1 FROM product_images AS pi
                      WHERE pi.image_url LIKE CONCAT('musinsa/', cp.source_product_id, '/%'));""",
            "SET @registered_id := IF(ROW_COUNT() = 1, LAST_INSERT_ID(), NULL);",
            f"""INSERT INTO product_images (product_id, image_url, display_order)
                SELECT @registered_id, img.s3_key, img.sort_order
                FROM collected_products AS cp CROSS JOIN {GALLERY} AS img
                WHERE {match} AND @registered_id IS NOT NULL
                  AND img.kind = 'GALLERY' AND img.s3_key <> '';""",
            f"SELECT {sql_text(identifier)}, COALESCE(@registered_id, 0), ROW_COUNT(), @updated;",
        ])
    statements.append("COMMIT;" if apply else "ROLLBACK;")
    return "\n".join(statements)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-env", type=Path, required=True)
    parser.add_argument("--product-id", action="append", help="Musinsa ID, repeatable")
    parser.add_argument("--apply", action="store_true", help="Commit the batch")
    args = parser.parse_args()
    config = dotenv_values(args.db_env)
    try:
        rows = list(dict.fromkeys(args.product_id)) if args.product_id else mysql(config, """SELECT source_product_id FROM collected_products
                               WHERE source = 'MUSINSA' ORDER BY id;""").splitlines()
        if not rows or any(not row.isascii() or not row.isdecimal() for row in rows):
            raise ValueError("Expected numeric Musinsa product IDs")
        result = mysql(config, registration_sql(rows, args.apply))
        registered = 0
        updated = 0
        for line in result.splitlines():
            identifier, product, images, changed = line.split("\t")
            updated += int(changed)
            if changed != "0":
                print(f"{identifier}: filled missing attributes on {changed} existing product(s)")
            elif product == "0":
                print(f"Skipped {identifier}: existing product or missing category, style, price, or representative image")
            else:
                registered += 1
                print(f"{identifier}: product {product}, {images} images")
        print(f"{'Committed' if args.apply else 'Rolled back'} {registered} new products and {updated} existing product updates")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
