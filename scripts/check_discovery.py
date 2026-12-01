"""Verify the real built files that the docs image will serve."""

import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET


class Head(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.canonical = []
        self.meta = {}
        self.graph = []
        self.in_graph = False
        self.feed(source)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical.append(attrs["href"])
        if tag == "meta" and (name := attrs.get("property") or attrs.get("name")):
            self.meta[name] = attrs.get("content")
        if tag == "script":
            self.in_graph = attrs.get("type") == "application/ld+json"

    def handle_data(self, data):
        if self.in_graph:
            self.graph.append(json.loads(data))

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_graph = False


site = Path("site")
robots = (site / "robots.txt").read_text(encoding="utf-8")
sitemap_url = next(line.removeprefix("Sitemap: ") for line in robots.splitlines() if line.startswith("Sitemap: "))
origin = sitemap_url.removesuffix("/sitemap.xml")
root = ET.parse(site / "sitemap.xml").getroot()
assert root.tag.endswith("}sitemapindex")
seen = set()
for location in root.findall(".//{*}loc"):
    assert location.text.startswith(origin + "/sitemaps/"), location.text
    sitemap = ET.parse(site / urlsplit(location.text).path.lstrip("/")).getroot()
    assert sitemap.tag.endswith("}urlset")
    assert len(sitemap), location.text
    for item in sitemap.findall(".//{*}loc"):
        url = item.text
        assert url.startswith(origin + "/") and url not in seen, url
        seen.add(url)
        path = unquote(urlsplit(url).path).lstrip("/")
        file = site / path
        if file.is_dir():
            file /= "index.html"
        head = Head(file.read_text(encoding="utf-8"))
        assert head.canonical == [url], (url, head.canonical)
        for tag in ("description", "og:title", "og:description", "og:site_name", "og:image",
                    "og:image:alt", "twitter:card", "twitter:image:alt"):
            assert head.meta.get(tag), (url, tag)
        assert head.meta.get("og:url") == url
        assert len(head.graph) == 1 and any(node.get("url") == url for node in head.graph[0]["@graph"])
        image = site / urlsplit(head.meta["og:image"]).path.lstrip("/")
        with image.open("rb") as asset:
            header = asset.read(24)
        assert header.startswith(b"\x89PNG") and tuple(int.from_bytes(header[i:i+4], "big") for i in (16, 20)) == (1200, 630)
assert len(seen) > 1
for name in ("llms.txt", "llms-full.txt"):
    content = (site / name).read_text(encoding="utf-8")
    assert content.startswith("# ") and origin in content, name
print(f"Verified {len(seen)} canonical documentation pages and {len(root)} sitemap leaves")
