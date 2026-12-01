"""Generate public crawl and text discovery from the built MkDocs pages."""

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET


SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
pages = {}


class SummaryParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paragraph = None
        self.summary = ""

    def handle_starttag(self, tag, attrs):
        if tag == "p" and not self.summary:
            self.paragraph = []

    def handle_data(self, data):
        if self.paragraph is not None:
            self.paragraph.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.paragraph is not None:
            summary = " ".join("".join(self.paragraph).split())
            if len(summary) >= 20:
                self.summary = summary[:180].rsplit(" ", 1)[0] if len(summary) > 180 else summary
            self.paragraph = None


def on_pre_build(config):
    pages.clear()


def on_page_context(context, page, config, nav):
    url = page.canonical_url
    if not url:
        raise ValueError(f"No canonical URL for {page.file.src_uri}")
    description = page.meta.get("description")
    if not description:
        summary = SummaryParser()
        summary.feed(page.content)
        description = summary.summary or config.site_description

    page.meta["description"] = description
    root = config.site_url.rstrip("/") + "/"
    title = f"{page.title} | {config.site_name}" if url != root else config.site_name
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "WebSite", "@id": root + "#website", "name": config.site_name, "url": root},
            {"@type": "WebPage", "@id": url + "#page", "url": url, "name": title,
             "description": description, "isPartOf": {"@id": root + "#website"}},
        ],
    }
    if url != root:
        parents = [(entry.title, urljoin(root, entry.url)) for entry in reversed(page.ancestors)
                   if getattr(entry, "url", None)]
        trail = list(dict.fromkeys([(config.site_name, root), *parents, (page.title, url)]))
        graph["@graph"][1]["breadcrumb"] = {"@id": url + "#breadcrumbs"}
        graph["@graph"].append({
            "@type": "BreadcrumbList", "@id": url + "#breadcrumbs",
            "itemListElement": [
                {"@type": "ListItem", "position": index, "name": name, "item": target}
                for index, (name, target) in enumerate(trail, 1)
            ],
        })
    context["discovery"] = {
        "url": url, "title": title, "description": description, "graph": graph,
        "image": urljoin(root, "assets/discovery-card.png"),
    }
    if not page.meta.get("draft") and not page.meta.get("noindex"):
        path = urlsplit(url).path.strip("/")
        group = (path.split("/", 1)[0] or "home").replace("_", "-")
        pages[url] = (group, page.title, description, page.markdown or "")
    return context


def write_sitemap(target, kind, locations):
    ET.register_namespace("", SITEMAP_NS)
    tree = ET.Element(f"{{{SITEMAP_NS}}}{kind}")
    element = "url" if kind == "urlset" else "sitemap"
    for location in locations:
        row = ET.SubElement(tree, f"{{{SITEMAP_NS}}}{element}")
        ET.SubElement(row, f"{{{SITEMAP_NS}}}loc").text = location
    ET.indent(tree)
    ET.ElementTree(tree).write(target, encoding="utf-8", xml_declaration=True)


def on_post_build(config):
    root = config.site_url.rstrip("/") + "/"
    output = Path(config.site_dir)
    if not pages or root not in pages:
        raise ValueError("The public documentation inventory must contain its homepage")
    directory = output / "sitemaps"
    directory.mkdir(exist_ok=True)
    groups = {}
    index = [f"# {config.site_name}", "", f"> {config.site_description}", ""]
    corpus = [f"# {config.site_name} documentation", ""]
    for url, (group, title, description, markdown) in sorted(pages.items()):
        groups.setdefault(group, []).append(url)
        corpus.extend((f"## {title}", "", f"Source: {url}", "", markdown.strip(), ""))
    children = []
    for group, urls in sorted(groups.items()):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", group):
            raise ValueError(f"Invalid sitemap group: {group}")
        index.extend((f"## {group.replace('-', ' ').title()}", ""))
        for url in urls:
            _, title, description, _ = pages[url]
            label = title.replace("[", r"\[").replace("]", r"\]")
            index.append(f"- [{label}]({url}): {description}")
        index.append("")
        filename = group + ".xml"
        write_sitemap(directory / filename, "urlset", urls)
        children.append(urljoin(root, "sitemaps/" + filename))
    write_sitemap(output / "sitemap.xml", "sitemapindex", children)
    index.append(f"- [Complete documentation corpus]({root}llms-full.txt)")
    (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {root}sitemap.xml\n", encoding="utf-8")
    (output / "llms.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    (output / "llms-full.txt").write_text("\n".join(corpus), encoding="utf-8")
