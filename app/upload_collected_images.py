"""Upload collected gallery images and record their S3 keys."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values

from app.import_collected_products import sql_text


IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def mysql(config, statement):
    return subprocess.run(
        ["mysql", "--protocol=TCP", "--host=127.0.0.1", "--port", config["DB_PORT"],
         "--user", config["DB_USER"], "--database", config["DB_NAME"],
         "--default-character-set=utf8mb4", "--batch", "--raw", "--skip-column-names"],
        input=statement.encode("utf-8"),
        stdout=subprocess.PIPE,
        env={**os.environ, "MYSQL_PWD": config["DB_PASSWORD"]},
        check=True,
    ).stdout.decode("utf-8").strip()


def download(client, url, directory):
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc not in {"image.msscdn.net", "image.musinsa.com"}:
        raise ValueError("Expected an HTTPS Musinsa gallery image URL")
    with client.stream("GET", url) as response:
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        extension = IMAGE_TYPES.get(content_type)
        if not extension:
            raise ValueError(f"Unsupported image content type: {content_type}")
        path = directory / f"image.{extension}"
        digest = hashlib.sha256()
        size = 0
        with path.open("wb") as output:
            for chunk in response.iter_bytes(65536):
                size += len(chunk)
                if size > MAX_IMAGE_BYTES:
                    raise ValueError("Image exceeds 20 MiB")
                digest.update(chunk)
                output.write(chunk)
        if not size:
            raise ValueError("Empty image response")
    return path, content_type, f"{digest.hexdigest()}.{extension}"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    target = cli.add_mutually_exclusive_group(required=True)
    target.add_argument("--product-id", action="append", help="Musinsa ID, repeatable")
    target.add_argument("--all", action="store_true", help="Process all pending Musinsa gallery images")
    cli.add_argument("--limit", type=int, help="Maximum number of pending products with --all")
    cli.add_argument("--dry-run", action="store_true", help="Count pending images without uploading")
    cli.add_argument("--bucket", required=True, help="Product image bucket name")
    cli.add_argument("--db-env", type=Path, required=True)
    cli.add_argument("--profile", default="thefit")
    cli.add_argument("--region", default="ap-southeast-2")
    args = cli.parse_args()
    if any(not identifier.isascii() or not identifier.isdecimal() for identifier in args.product_id or []):
        cli.error("Expected a numeric Musinsa product ID")
    if args.limit is not None and (not args.all or args.limit < 1):
        cli.error("--limit requires --all and a positive number")

    config = dotenv_values(args.db_env)
    missing = [key for key in ("DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME") if not config.get(key)]
    if missing:
        cli.error("Missing database settings: " + ", ".join(missing))
    try:
        where = "source = 'MUSINSA'"
        if args.product_id:
            ids = ", ".join(map(sql_text, args.product_id))
            where += f" AND source_product_id IN ({ids})"
        stored = mysql(config, f"""
            SELECT JSON_ARRAY(source_product_id, images)
            FROM collected_products WHERE {where} ORDER BY id;
        """)
        rows = [json.loads(line) for line in stored.splitlines()]
        if args.product_id and set(args.product_id) != {identifier for identifier, _ in rows}:
            raise ValueError("No stored images for this product")
        pending = []
        pending_products = 0
        for product_id, images in rows:
            if images is None and args.product_id:
                raise ValueError("No stored images for this product")
            product_images = [
                (product_id, index, image["source_image_url"])
                for index, image in enumerate(images or [])
                if image["image_type"] == "GALLERY" and image.get("image_s3_key") is None
            ]
            if product_images:
                pending.extend(product_images)
                pending_products += 1
                if pending_products == args.limit:
                    break
        print(f"Read {len(stored.splitlines())} products from {config['DB_NAME']} on 127.0.0.1:{config['DB_PORT']}. "
              f"Pending: {len(pending)} gallery images across {pending_products} products.", flush=True)
        if args.dry_run:
            return
        uploaded = 0
        failed = 0
        with httpx.Client(timeout=20) as client, tempfile.TemporaryDirectory() as temp:
            for product_id, index, url in pending:
                try:
                    path, content_type, filename = download(client, url, Path(temp))
                except (httpx.HTTPError, ValueError) as error:
                    failed += 1
                    print(f"{product_id} image {index}: {error}", flush=True)
                    continue
                key = f"musinsa/{product_id}/{filename}"
                result = subprocess.run(
                    ["aws", "s3", "cp", str(path), f"s3://{args.bucket}/{key}",
                     "--content-type", content_type, "--profile", args.profile,
                     "--region", args.region, "--only-show-errors"],
                )
                if result.returncode:
                    raise ValueError(f"S3 upload stopped at product {product_id}, image {index}. Recorded {uploaded} keys.")
                slot = f"$[{index}]"
                updated = mysql(config, f"""
                    UPDATE collected_products
                    SET images = JSON_SET(images, '{slot}.image_s3_key', {sql_text(key)})
                    WHERE source = 'MUSINSA' AND source_product_id = {sql_text(product_id)}
                      AND BINARY JSON_UNQUOTE(JSON_EXTRACT(images, '{slot}.source_image_url'))
                          = BINARY {sql_text(url)}
                      AND COALESCE(JSON_TYPE(JSON_EXTRACT(images, '{slot}.image_s3_key')), 'NULL') = 'NULL';
                    SELECT ROW_COUNT();
                """)
                if updated != "1":
                    raise ValueError(f"Image row changed during upload. S3 key: {key}")
                uploaded += 1
                print(f"{product_id} image {index}: recorded S3 key", flush=True)
        print(f"Recorded {uploaded} new gallery image keys. Download failures: {failed}")
        if failed:
            cli.exit(1)
    except (subprocess.CalledProcessError, httpx.HTTPError, OSError, ValueError, KeyError, TypeError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
