"""Extract unique product URLs from saved Musinsa category pages."""

import argparse
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit


BASE_URL = "https://www.musinsa.com"


class ProductLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if not href:
            return
        url = urlsplit(urljoin(BASE_URL, href))
        match = re.fullmatch(r"/products/([0-9]+)/?", url.path)
        if url.scheme == "https" and url.netloc == "www.musinsa.com" and match:
            self.urls[f"{BASE_URL}/products/{match[1]}"] = None


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()

    urls = {}
    try:
        for path in sorted(args.directory.iterdir()):
            if not path.is_file() or path.suffix.lower() not in {".html", ".htm"}:
                continue
            parser = ProductLinkParser()
            parser.feed(path.read_text(encoding="utf-8-sig"))
            parser.close()
            urls.update(parser.urls)
            print(f"Extracted {len(parser.urls)} links from category HTML")
        if not urls:
            cli.error("No product links found")
        with args.output.open("x", encoding="utf-8") as output:
            output.write("\n".join(urls) + "\n")
    except (OSError, ValueError) as error:
        cli.exit(1, f"{error}\n")
    print(f"Extracted {len(urls)} unique product links")


if __name__ == "__main__":
    main()