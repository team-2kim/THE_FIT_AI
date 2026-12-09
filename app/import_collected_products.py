"""Load the initial Musinsa collection using the MySQL command-line client."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from dotenv import dotenv_values

from app.collect_musinsa import ATTRIBUTE_FIELDS


def sql_text(value):
    return f"CONVERT(X'{value.encode('utf-8').hex()}' USING utf8mb4)"


def build_sql(products):
    optional_fields = ("brand_name", "source_category_code", "list_price", *ATTRIBUTE_FIELDS)
    rows = []
    for product in products:
        images = []
        for key, image_type in (("gallery_image_urls", "GALLERY"), ("detail_image_urls", "DETAIL")):
            for url in product[key]:
                images.append({
                    "source_image_url": url,
                    "image_s3_key": None,
                    "sort_order": len(images),
                    "is_primary": image_type == "GALLERY" and not images,
                    "image_type": image_type,
                })
        price = product["price"]
        if type(price) is not int or not 0 <= price <= 4294967295:
            raise ValueError("Invalid unsigned sale price")
        fields = [sql_text(product[key]) for key in (
            "source", "source_product_id", "source_product_url", "name"
        )]
        fields.extend([str(price), sql_text(json.dumps(images, ensure_ascii=False))])
        for key in optional_fields:
            value = product.get(key)
            fields.append("NULL" if value is None else str(value) if type(value) is int else sql_text(value))
        rows.append("(" + ", ".join(fields) + ")")
    if not rows:
        raise ValueError("No products to import")
    return (
        "INSERT INTO collected_products "
        "(source, source_product_id, source_product_url, name, sale_price, images, "
        + ", ".join(optional_fields) + ") VALUES\n"
        + ",\n".join(rows)
        + "\nAS incoming ON DUPLICATE KEY UPDATE "
        + ", ".join(f"{key} = COALESCE(collected_products.{key}, incoming.{key})" for key in optional_fields)
        + ";\n"
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("products", type=Path)
    cli.add_argument("--db-env", type=Path, required=True)
    cli.add_argument("--dry-run", action="store_true")
    args = cli.parse_args()
    try:
        products = json.loads(args.products.read_text(encoding="utf-8-sig"))
        if not isinstance(products, list):
            raise ValueError("Expected a JSON array of products")
        sql = build_sql(products)
        if args.dry_run:
            print(f"Validated {len(products)} product records")
            return
        config = dotenv_values(args.db_env)
        required = ("DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME")
        missing = [key for key in required if not config.get(key)]
        if missing:
            raise ValueError("Missing database settings: " + ", ".join(missing))
        subprocess.run(
            ["mysql", "--protocol=TCP", "--host=127.0.0.1", "--port", config["DB_PORT"],
             "--user", config["DB_USER"], "--database", config["DB_NAME"],
             "--default-character-set=utf8mb4"],
            input=sql,
            text=True,
            env={**os.environ, "MYSQL_PWD": config["DB_PASSWORD"]},
            check=True,
        )
    except subprocess.CalledProcessError as error:
        cli.exit(error.returncode, "MySQL import failed\n")
    except (OSError, TypeError, ValueError, KeyError) as error:
        cli.exit(1, f"{error}\n")
    print(f"Import completed for {len(products)} input records")


if __name__ == "__main__":
    main()
