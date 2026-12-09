"""Extract product records from Musinsa detail pages."""

import argparse
import json
import re
import time
from contextlib import contextmanager, nullcontext
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx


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


def product_id(address):
    url = urlsplit(address)
    match = re.fullmatch(r"/products/(\d+)/?", url.path)
    if url.scheme != "https" or url.netloc != "www.musinsa.com" or not match:
        raise ValueError("Invalid Musinsa product URL")
    return match[1]


def product_record(product):
    offer = product["offers"]
    identifier = product_id(offer["url"])
    if offer["priceCurrency"] != "KRW":
        raise ValueError("Expected a KRW price")
    images = product["image"]
    if isinstance(images, str):
        images = [images]
    if not images or any(urlsplit(image).scheme != "https" for image in images):
        raise ValueError("Expected HTTPS gallery image URLs")
    return {
        "source": "MUSINSA",
        "source_product_id": identifier,
        "source_product_url": f"https://www.musinsa.com/products/{identifier}",
        "name": product["name"],
        "price": int(str(offer["price"])),
        "gallery_image_urls": list(dict.fromkeys(images)),
    }


@contextmanager
def browser_pages():
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise ValueError("Install Playwright with python -m pip install playwright") from error

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=False)
            try:
                page = browser.new_page()

                def read_page(url):
                    try:
                        response = page.goto(url, wait_until="domcontentloaded", timeout=15000)
                        if response is None:
                            raise ValueError("Browser navigation returned no response")
                        return response.status, page.content() if response.ok else ""
                    except Error as error:
                        raise ValueError(str(error)) from error

                yield read_page
            finally:
                browser.close()
    except Error as error:
        raise ValueError(str(error)) from error


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    inputs = cli.add_mutually_exclusive_group(required=True)
    inputs.add_argument("directory", nargs="?", type=Path, help="Directory containing saved HTML pages, including subdirectories")
    inputs.add_argument("--urls", type=Path, help="Text file with one product URL per line")
    cli.add_argument("--browser", action="store_true", help="Open product URLs with Chrome")
    cli.add_argument("--limit", type=int, help="Maximum number of detail pages to process")
    cli.add_argument("--output", type=Path, required=True, help="New JSON file to write")
    args = cli.parse_args()
    if args.browser and not args.urls:
        cli.error("--browser requires --urls")
    if args.limit is not None and args.limit < 1:
        cli.error("--limit must be positive")
    if args.output.exists():
        cli.error(f"Output already exists: {args.output}")
    retry_file = args.output.with_suffix(".retry.txt")
    if args.urls and retry_file.exists():
        cli.error(f"Retry file already exists: {retry_file}")

    products = {}
    retry_urls = []
    location = args.urls or args.directory
    try:
        if args.urls:
            lines = args.urls.read_text(encoding="utf-8-sig").splitlines()
            identifiers = dict.fromkeys(product_id(line.strip()) for line in lines if line.strip())
            sources = [f"https://www.musinsa.com/products/{identifier}" for identifier in identifiers]
        else:
            if not args.directory.is_dir():
                raise ValueError("Input must be a directory")
            sources = sorted(
                path for path in args.directory.rglob("*")
                if path.suffix.lower() in {".htm", ".html"} and path.is_file()
                and not any(part.endswith("_files") for part in path.relative_to(args.directory).parts[:-1])
            )
        if not sources:
            raise ValueError("No product detail pages found")

        session = nullcontext()
        if args.browser:
            session = browser_pages()
        elif args.urls:
            session = httpx.Client(timeout=15)
        selected = sources[:args.limit]
        with session as client:
            for index, source in enumerate(selected):
                location = source
                try:
                    if client is not None and index:
                        time.sleep(1)
                    if client is None:
                        html = source.read_text(encoding="utf-8-sig")
                    else:
                        if args.browser:
                            status, html = client(source)
                        else:
                            response = client.get(source)
                            status, html = response.status_code, response.text
                        if status in {401, 403, 429}:
                            print(f"{source}: HTTP {status}. Stopping collection.")
                            retry_urls.extend(selected[index:])
                            break
                        if not 200 <= status < 300:
                            raise ValueError(f"HTTP {status}")
                    record = extract_product(html)
                    identifier = record["source_product_id"]
                    if args.urls and identifier != product_id(source):
                        raise ValueError("Response product ID differs from requested product ID")
                    products[identifier] = record
                except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
                    if not args.urls:
                        raise
                    print(f"{source}: {error}")
                    retry_urls.append(source)

        location = args.output
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(list(products.values()), output, ensure_ascii=False, indent=2)
            output.write("\n")
        if retry_urls:
            location = retry_file
            with retry_file.open("x", encoding="utf-8") as output:
                output.write("\n".join(retry_urls) + "\n")
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        cli.exit(1, f"{location}: {error}\n")
    print(f"Extracted {len(products)} products to {args.output}")
    if retry_urls:
        cli.exit(1, f"{len(retry_urls)} pending URLs saved to {retry_file}\n")


if __name__ == "__main__":
    main()
