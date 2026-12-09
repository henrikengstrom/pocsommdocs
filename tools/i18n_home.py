#!/usr/bin/env python3
"""Write the home page as real pages in every language.

index.html is English; i18n.js holds the other languages and swaps the text
in the browser. Crawlers and AI assistants mostly don't run that script, so
without this they only ever see the English page. Run after any change to
index.html or i18n.js:

    python3 tools/i18n_home.py
    python3 tools/i18n_guides.py     # brand links and sitemap

It writes /<lang>/index.html (fr, it, es, ja, zh) with the translated text
already in the HTML, its own title, description, canonical URL and FAQ data,
and fills the <!-- HREFLANG --> block of every version, English included.

The tools/ folder is listed in .assetsignore, so it is never published.
"""
import html
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://pocsomm.com"
LANGS = [("en", "en"), ("fr", "fr"), ("it", "it"), ("es", "es"), ("ja", "ja"), ("zh", "zh-Hans")]
VOID = {"br", "img", "hr", "input", "meta", "link"}


def load_dicts():
    src = open(f"{ROOT}/i18n.js", encoding="utf-8").read()
    start, end = src.index("var SUPPORTED"), src.index("// ---- Loader")
    js = ("const f = new Function(" + json.dumps(src[start:end] + "; return {META: META, I18N: I18N};") +
          "); process.stdout.write(JSON.stringify(f()));")
    return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)


def home_url(code):
    return f"{SITE}/" if code == "en" else f"{SITE}/{code}/"


def hreflang_block():
    lines = [f'    <link rel="alternate" hreflang="{hl}" href="{home_url(c)}">' for c, hl in LANGS]
    lines.append(f'    <link rel="alternate" hreflang="x-default" href="{home_url("en")}">')
    return "    <!-- HREFLANG:BEGIN -->\n" + "\n".join(lines) + "\n    <!-- HREFLANG:END -->"


def set_hreflang(s):
    block = hreflang_block()
    if "<!-- HREFLANG:BEGIN -->" in s:
        return re.sub(r"    <!-- HREFLANG:BEGIN -->.*?<!-- HREFLANG:END -->", lambda m: block, s, flags=re.S)
    return re.sub(r'(    <link rel="canonical" href="[^"]*">)', lambda m: m.group(1) + "\n" + block, s, count=1)


def end_of_element(s, tag, pos):
    """Index of the closing tag that matches the element whose content starts at pos."""
    depth = 1
    for m in re.compile(rf"<(/?){tag}\b[^>]*>").finditer(s, pos):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.start()
    raise ValueError(f"unclosed <{tag}>")


def translate(s, d):
    """Replace the inner HTML of every data-i18n element that has a translation."""
    out, pos = [], 0
    for m in re.finditer(r'<(\w+)\b[^>]*\sdata-i18n="([^"]+)"[^>]*>', s):
        if m.start() < pos:
            continue
        tag, key = m.group(1), m.group(2)
        if tag in VOID or key not in d:
            continue
        close = end_of_element(s, tag, m.end())
        out.append(s[pos:m.end()])
        out.append(d[key])
        pos = close
    out.append(s[pos:])
    return "".join(out)


def plain(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def faq_data(s):
    """The FAQ as shown on the page, for the FAQPage structured data."""
    items = []
    for q, a in re.findall(r'<summary data-i18n="faq\.q\d+">(.*?)</summary>\s*<p data-i18n="faq\.a\d+">(.*?)</p>', s, flags=re.S):
        items.append({"@type": "Question", "name": plain(q),
                      "acceptedAnswer": {"@type": "Answer", "text": plain(a)}})
    return items


def local_shots(code):
    d = f"{ROOT}/screenshots/{code}"
    return {f[:-4] for f in os.listdir(d) if f.endswith(".png")} if os.path.isdir(d) else set()


def check_shot_list():
    """i18n.js swaps images on the root page from its own list: it must match the files."""
    js = open(f"{ROOT}/i18n.js", encoding="utf-8").read()
    names = set(json.loads(re.search(r"var LOCAL_SHOTS = (\[.*?\]);", js).group(1)))
    langs = json.loads(re.search(r"var LOCAL_SHOT_LANGS = (\[.*?\]);", js).group(1))
    for code in langs:
        if local_shots(code) != names:
            raise SystemExit(f"screenshots/{code}/ does not match LOCAL_SHOTS in i18n.js: {sorted(local_shots(code) ^ names)}")


def main():
    check_shot_list()
    data = load_dicts()
    base = open(f"{ROOT}/index.html", encoding="utf-8").read()
    base = set_hreflang(base)
    open(f"{ROOT}/index.html", "w", encoding="utf-8").write(base)

    for code, hl in LANGS[1:]:
        d, meta = data["I18N"][code], data["META"][code]
        s = translate(base, d)
        title, desc = html.escape(meta["title"], quote=True), html.escape(meta["desc"], quote=True)
        s = s.replace('<html lang="en">', f'<html lang="{hl}" data-static-lang="{code}">', 1)
        s = re.sub(r"<title>.*?</title>", lambda m: f"<title>{title}</title>", s, count=1, flags=re.S)
        s = re.sub(r'<meta name="description" content="[^"]*">', lambda m: f'<meta name="description" content="{desc}">', s, count=1)
        s = re.sub(r'<meta property="og:title" content="[^"]*">', lambda m: f'<meta property="og:title" content="{title}">', s, count=1)
        s = re.sub(r'<meta property="og:description" content="[^"]*">', lambda m: f'<meta property="og:description" content="{desc}">', s, count=1)
        s = s.replace(f'<link rel="canonical" href="{SITE}/">', f'<link rel="canonical" href="{home_url(code)}">', 1)
        s = s.replace(f'<meta property="og:url" content="{SITE}/">', f'<meta property="og:url" content="{home_url(code)}">', 1)
        # Links to pages that exist in every language.
        s = re.sub(r'href="[^"]*"(\s[^>]*?)data-i18n-href="([^"]+)"', lambda m: f'href="/{code}{m.group(2)}"{m.group(1)}data-i18n-href="{m.group(2)}"', s)
        s = re.sub(r'data-i18n-href="([^"]+)"(\s[^>]*?)href="[^"]*"', lambda m: f'data-i18n-href="{m.group(1)}"{m.group(2)}href="/{code}{m.group(1)}"', s)
        # Files live at the site root.
        s = re.sub(r'(src|href)="(screenshots/|logo\.png|app-store-badge\.svg|about-team\.jpg|i18n\.js|privacy-policy|terms-of-service)',
                   lambda m: f'{m.group(1)}="/{m.group(2)}', s)
        # App screenshots taken in this language (screenshots/<code>/<name>.png);
        # screens without one keep the English image.
        s = re.sub(r'src="/screenshots/([a-z0-9-]+)\.png"',
                   lambda m: f'src="/screenshots/{code}/{m.group(1)}.png"' if m.group(1) in local_shots(code) else m.group(0), s)
        # FAQ structured data in the page's language.
        faq = faq_data(s)

        def fix_ld(m):
            ld = json.loads(m.group(1))
            for node in ld.get("@graph", []):
                if node.get("@type") == "FAQPage" and faq:
                    node["mainEntity"] = faq
                    node["inLanguage"] = hl
            return '<script type="application/ld+json">\n' + json.dumps(ld, ensure_ascii=False, indent=2) + "\n    </script>"
        s = re.sub(r'<script type="application/ld\+json">(.*?)</script>', fix_ld, s, count=1, flags=re.S)
        s = s.replace("<!DOCTYPE html>", "<!DOCTYPE html>\n<!-- GENERATED by tools/i18n_home.py from index.html and i18n.js. Edit those, not this file. -->", 1)
        os.makedirs(f"{ROOT}/{code}", exist_ok=True)
        open(f"{ROOT}/{code}/index.html", "w", encoding="utf-8").write(s)
        left = len(re.findall(r'data-i18n="([^"]+)"', base)) - sum(1 for k in re.findall(r'data-i18n="([^"]+)"', base) if k in d)
        print(f"{code}/index.html written ({left} strings without a translation)")


if __name__ == "__main__":
    main()
