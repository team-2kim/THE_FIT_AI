"""Store approved theFit style labels in collected_products.source_style_tags."""

import argparse
import csv
import json
import subprocess
from pathlib import Path

from dotenv import dotenv_values

from app.classify_product_styles import STYLE_RULES
from app.import_collected_products import sql_text
from app.upload_collected_images import mysql


def build_sql(path):
    statements = ["START TRANSACTION;"]
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            identifier = row["source_product_id"].strip()
            label = row["approved_style"].strip()
            if not identifier or identifier in seen or label not in STYLE_RULES:
                raise ValueError(f"Invalid or duplicate approved style row: {identifier}")
            seen.add(identifier)
            tags = sql_text(json.dumps([label], ensure_ascii=False))
            statements.append(
                f"UPDATE collected_products SET source_style_tags = {tags} "
                f"WHERE source = 'MUSINSA' AND source_product_id = {sql_text(identifier)} "
                "AND source_style_tags IS NULL;"
            )
            statements.append("SELECT ROW_COUNT();")
    if not seen:
        raise ValueError("No approved styles found")
    return len(seen), "\n".join([*statements, "COMMIT;"])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("review", type=Path)
    cli.add_argument("--db-env", type=Path, required=True)
    args = cli.parse_args()
    try:
        count, sql = build_sql(args.review)
        config = dotenv_values(args.db_env)
        missing = [key for key in ("DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME") if not config.get(key)]
        if missing:
            raise ValueError("Missing DB settings: " + ", ".join(missing))
        print(f"Validated {count} approved styles", flush=True)
        counts = mysql(config, sql)
        print(f"Updated {sum(map(int, counts.splitlines()))} products")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
