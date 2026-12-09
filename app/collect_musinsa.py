"""Extract product records from locally saved Musinsa detail pages."""

import argparse
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit


GOODS_CONTENTS = re.compile(r'"goodsContents"\s*:\s*("(?:[^"\\]|\\.)*")')


class DetailImageParser(HTMLParser):
    def __init__(self, product_url):
        super().__init__()
        self.product_url = product_url
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        attributes = dict(attrs)
        source = attributes.get("data-src") or attributes.get("src")
        if not source or not source.strip():
            return
        url = urljoin(self.product_url, source.strip())
        if urlsplit(url).scheme in {"http", "https"}:
            self.urls[url] = None


def extract_detail_image_urls(html, product_url):
    parser = DetailImageParser(product_url)
    for contents in dict.fromkeys(GOODS_CONTENTS.findall(html)):
        parser.feed(json.loads(contents))
        parser.close()
        parser.reset()
    return list(parser.urls)


class ProductParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_json_ld = False
        self.documents = []

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type") == "application/ld+json":
            self.in_json_ld = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_json_ld = False

    def handle_data(self, data):
        if self.in_json_ld:
            self.documents.append(json.loads(data))


def extract_product(html):
    parser = ProductParser()
    parser.feed(html)
    parser.close()
    for document in parser.documents:
        nodes = document if isinstance(document, list) else document.get("@graph", [document])
        for node in nodes:
            if node.get("@type") == "Product":
                record = product_record(node)
                record["detail_image_urls"] = extract_detail_image_urls(
                    html, record["source_product_url"]
                )
                return record
    raise ValueError("No Product JSON-LD found")


def product_record(product):
    offer = product["offers"]
    url = urlsplit(offer["url"])
    match = re.fullmatch(r"/products/(\d+)/?", url.path)
    if url.scheme != "https" or url.netloc != "www.musinsa.com" or not match:
        raise ValueError("Invalid Musinsa product URL")
    if offer["priceCurrency"] != "KRW":
        raise ValueError("Expected a KRW price")
    images = product["image"]
    if isinstance(images, str):
        images = [images]
    if not images or any(urlsplit(image).scheme != "https" for image in images):
        raise ValueError("Expected HTTPS gallery image URLs")
    return {
        "source": "MUSINSA",
        "source_product_id": match[1],
        "source_product_url": f"https://www.musinsa.com/products/{match[1]}",
        "name": product["name"],
        "price": int(str(offer["price"])),
        "gallery_image_urls": list(dict.fromkeys(images)),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="Directory containing saved HTML pages")
    cli.add_argument("--output", type=Path, required=True, help="New JSON file to write")
    args = cli.parse_args()
    files = sorted(path for path in args.directory.glob("*.htm*") if path.suffix.lower() in {".htm", ".html"} and path.is_file())
    if not files:
        cli.error("No HTML files found")

    products = {}
    for path in files:
        try:
            record = extract_product(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            cli.exit(1, f"{path.name}: {error}\n")
        products[record["source_product_id"]] = record

    try:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(list(products.values()), output, ensure_ascii=False, indent=2)
            output.write("\n")
    except OSError as error:
        cli.exit(1, f"{error}\n")
    print(f"Extracted {len(products)} products to {args.output}")


if __name__ == "__main__":
    main()
