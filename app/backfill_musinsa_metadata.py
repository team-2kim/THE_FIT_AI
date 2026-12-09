"""Fill missing product metadata from saved Musinsa detail pages."""

import argparse
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

from app.collect_musinsa import ProductParser, product_id
from app.import_collected_products import sql_text
from app.upload_collected_images import mysql


class MetadataParser(ProductParser):
    def __init__(self):
        super().__init__()
        self.metadata = {}

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "meta":
            attributes = dict(attrs)
            name = attributes.get("property")
            value = attributes.get("content")
            if name and value:
                self.metadata.setdefault(name, value)


def extract_metadata(html):
    parser = MetadataParser()
    parser.feed(html)
    parser.close()
    nodes = [
        node
        for document in parser.documents
        for node in (document if isinstance(document, list) else document.get("@graph", [document]))
        if isinstance(node, dict)
    ]
    product = next((node for node in nodes if node.get("@type") == "Product"), None)
    if product is None:
        return None
    url = product.get("url") or product["offers"]["url"]
    identifier = product_id(url)
    category_code = None
    for node in nodes:
        if node.get("@type") != "BreadcrumbList":
            continue
        for item in sorted(node.get("itemListElement", []), key=lambda item: item["position"]):
            category_url = urlsplit(item.get("item", ""))
            match = re.fullmatch(r"/category/([0-9]+)(?:/goods)?/?", category_url.path)
            if category_url.hostname == "www.musinsa.com" and match:
                category_code = match[1]
        if category_code:
            break
    brand = product.get("brand")
    brand_name = parser.metadata.get("product:brand") or (
        brand.get("name") if isinstance(brand, dict) else brand
    )
    price = parser.metadata.get("product:price:normal_price", "")
    return identifier, {
        "brand_name": brand_name or None,
        "source_category_code": category_code,
        "list_price": int(price) if re.fullmatch(r"[0-9]{1,10}", price) and int(price) <= 4294967295 else None,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--db-env", type=Path)
    cli.add_argument("--dry-run", action="store_true")
    args = cli.parse_args()
    if not args.directory.is_dir():
        cli.error("Expected an HTML directory")
    if not args.dry_run and not args.db_env:
        cli.error("--db-env is required when applying changes")

    products = {}
    try:
        for path in sorted(args.directory.rglob("*")):
            if path.suffix.lower() not in {".html", ".htm"} or not path.is_file():
                continue
            if any(part.endswith("_files") for part in path.relative_to(args.directory).parts[:-1]):
                continue
            record = extract_metadata(path.read_text(encoding="utf-8-sig"))
            if record is not None:
                identifier, fields = record
                products.setdefault(identifier, {}).update(
                    (key, value) for key, value in fields.items() if value is not None
                )
        if not products:
            raise ValueError("No Musinsa product HTML found")
        print(f"Read {len(products)} unique products", flush=True)
        for key in ("brand_name", "source_category_code", "list_price"):
            print(f"{key}: {sum(key in fields for fields in products.values())}", flush=True)
        if args.dry_run:
            return

        config = dotenv_values(args.db_env)
        missing = [key for key in ("DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME") if not config.get(key)]
        if missing:
            raise ValueError("Missing DB settings: " + ", ".join(missing))
        statements = ["START TRANSACTION;"]
        for identifier, fields in products.items():
            if not fields:
                continue
            assignments = ", ".join(
                f"{key} = COALESCE({key}, {value if isinstance(value, int) else sql_text(value)})"
                for key, value in fields.items()
            )
            statements.append(
                f"UPDATE collected_products SET {assignments} "
                f"WHERE source = 'MUSINSA' AND source_product_id = {sql_text(identifier)};"
            )
            statements.append("SELECT ROW_COUNT();")
        counts = mysql(config, "\n".join([*statements, "COMMIT;"]))
        print(f"Updated {sum(map(int, counts.splitlines()))} existing products")
    except (OSError, TypeError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
