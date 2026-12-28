#!/usr/bin/env python3
"""Draws the work on morcatt.com from content/work.json.

It writes:
  - the cards of the selected work on the home page (index.html),
  - the wall of all work, with its filter (work/index.html),
  - one page for every entry that has a story (work/<id>/index.html),
  - the page for wrong addresses (404.html),
  - the same pages in every other language of the site, under /<language>/,
  - sitemap.xml, from every index.html in the site that search engines may list,
    and robots.txt.

The home page is written by hand, in English. Its top bar, footer and script are reused
on the other pages, so there is one place to change them.

Languages: English is written in the pages and in the entries. Every other language comes
from "text" in content/work.json, where each English line has its translations beside it.
A line without a translation stays in English, and the run ends with a list of what is missing.

Run from anywhere: python3 -I .github/site/build.py
Standard library only. Nothing is fetched and nothing is deleted.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "content", "work.json")
HOME = os.path.join(ROOT, "index.html")
SITE = "https://morcatt.com"
MAIL = "contact@morcatt.com"
SHARE = f"{SITE}/assets/og.png"
SHARE_ALT = "Morcatt: software that keeps your business running quietly."

# The language being written, and what load() reads from the data file.
DEFAULT = "en"
LANG = DEFAULT
LANGS = []
TEXT = {}
SAME = set()
MISSING = set()

# The home page and the work pages exist in every language. Other parts of the site
# (the apps, the pages of the products) are found by looking for <address>/<language>/.
OWN_RE = re.compile(r"^/(?:work/[^#]*)?(?:#.*)?$")
CARDS_START, CARDS_END = '<ul class="cards">', '</ul>\n<p class="all-work">'
LANG_ROW_RE = re.compile(r'<nav class="langs".*?</nav>', re.S)
ALTERNATES_RE = re.compile(r'(?:<link rel="alternate" hreflang="[^"]*" href="[^"]*">\n)+')
DETECT_RE = re.compile(r"<script>\n/\* Language:.*?</script>", re.S)
WORDS_RE = re.compile(r'\b(alt|aria-label|content|data-done|data-said|data-home|data-label)="([^"]*)"')

ID_RE = re.compile(r"^[a-z0-9-]{1,40}$")
PIC_TYPES = ("image", "icon", "phones", "plate", "drawn")
PIC_FORMATS = {"avif": "image/avif", "webp": "image/webp"}
NARROW = "(max-width: 760px)"

# Drawn screens for cards: pictures made of CSS, never screenshots.
SCREENS = {
    "week": (
        '<div class="mock-head"><span>This week</span><span>Mon to Fri</span></div>\n'
        '<div class="mock-body mock-week">'
        + "".join(
            f'<span class="{c}"></span>' if c else "<span></span>"
            for c in [
                "", "full", "", "pick", "",
                "full", "", "", "full", "",
                "", "pick", "full", "", "full",
                "", "", "", "full", "",
                "full", "", "pick", "", "",
            ]
        )
        + "</div>"
    ),
    "lines": (
        '<div class="mock-head"><span>New quote</span><span>Draft</span></div>\n'
        '<div class="mock-body mock-lines">'
        "<div><span>Kitchen wall</span><span>12 m²</span></div>"
        "<div><span>Paint, two coats</span><span>2 rooms</span></div>"
        "<div><span>Skirting boards</span><span>18 m</span></div>"
        '<div class="full"><span>Total</span><span>ready to send</span></div>'
        '<div class="pick"><span>Send to client</span></div>'
        "</div>"
    ),
    "board": (
        '<div class="mock-head"><span>Orders</span><span>Today</span></div>\n'
        '<div class="mock-body mock-board">'
        '<div><span>New</span><span class="full"></span><span></span><span></span></div>'
        '<div><span>Packed</span><span></span><span class="pick"></span></div>'
        "<div><span>Sent</span><span></span><span></span><span></span><span></span></div>"
        "</div>"
    ),
}


def fail(message):
    sys.exit(f"build.py: {message}")


def e(text):
    return html.escape(str(text), quote=True)


def t(text, quiet=False):
    """A line in the language being written. English comes back as it is."""
    if LANG == DEFAULT or text in SAME:
        return text
    found = TEXT.get(text, {}).get(LANG)
    if found is None:
        if not quiet:
            MISSING.add((LANG, text))
        return text
    return found


def to(href, lang=None):
    """An address inside the site, in the language being written (or in the one given)."""
    lang = lang or LANG
    if lang == DEFAULT or not href.startswith("/"):
        return href
    if OWN_RE.match(href):
        return f"/{lang}{href}"
    if href.endswith("/") and os.path.isfile(os.path.join(ROOT, href.strip("/"), lang, "index.html")):
        return f"{href}{lang}/"
    return href


def safe_href(href, where):
    if (href.startswith("/") and not href.startswith("//")) or href.startswith("https://"):
        return href
    fail(f"{where}: a link must start with / or https:// ({href!r})")


def load():
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    groups = data["groups"]
    LANGS[:] = data["languages"]
    if not LANGS or LANGS[0]["id"] != DEFAULT:
        fail(f"languages: the first one must be {DEFAULT!r}, the language the pages are written in")
    for lang in LANGS:
        if not re.match(r"^[a-z]{2}$", lang.get("id", "")) or not lang.get("name") or not lang.get("locale"):
            fail("languages: each one needs a two-letter id, its own name and a locale")
    known = {lang["id"] for lang in LANGS}
    for line, said in data.get("text", {}).items():
        if not isinstance(said, dict) or set(said) - known:
            fail(f"text: {line[:40]!r} has a translation for a language the site does not have")
    TEXT.clear()
    TEXT.update(data.get("text", {}))
    SAME.clear()
    SAME.update(data.get("same", []))
    group_ids = [g["id"] for g in groups]
    seen = set()
    for item in data["entries"]:
        where = f"entry {item.get('id', '?')}"
        for key in ("id", "group", "title", "kind", "summary"):
            if not item.get(key):
                fail(f"{where}: missing {key}")
        if not ID_RE.match(item["id"]) or item["id"] in seen:
            fail(f"{where}: bad or repeated id")
        seen.add(item["id"])
        if item["group"] not in group_ids:
            fail(f"{where}: unknown group {item['group']!r}")
        if item.get("client") and not item.get("who"):
            fail(f"{where}: client work needs who it was for (no name, unless the client agreed)")
        if "year" in item and not isinstance(item["year"], int):
            fail(f"{where}: year must be a number")
        if "href" in item:
            safe_href(item["href"], where)
        if item.get("href") and item.get("story"):
            fail(f"{where}: has both its own page (story) and a link elsewhere (href); keep one")
        live = item.get("site")
        if live and (not live.get("name") or not str(live.get("href", "")).startswith("https://")):
            fail(f"{where}: the live site needs a name and an https:// link")
        for shop in item.get("stores", []):
            if not shop.get("name") or not str(shop.get("href", "")).startswith("https://"):
                fail(f"{where}: every store needs a name and an https:// link")
        for part in item.get("story", []):
            if not part.get("title") or not part.get("text"):
                fail(f"{where}: every part of the story needs a title and text")
        pic = item.get("pic")
        if pic:
            if pic.get("type") not in PIC_TYPES:
                fail(f"{where}: unknown picture type {pic.get('type')!r}")
            if pic["type"] in ("image", "icon"):
                for key in ("src", "width", "height", "alt"):
                    if not pic.get(key):
                        fail(f"{where}: the picture needs {key}")
                if not os.path.isfile(os.path.join(ROOT, pic["src"].lstrip("/"))):
                    fail(f"{where}: picture {pic['src']} not found")
            if pic.get("anchor") not in (None, "center"):
                fail(f"{where}: unknown picture anchor {pic.get('anchor')!r}")
            if pic["type"] == "image":
                for name in ("wide", "detail"):
                    if pic.get(name):
                        check_set(pic[name], f"{where}: picture set {name}")
                if pic.get("detail") and not (pic["detail"].get("width") and pic["detail"].get("height")):
                    fail(f"{where}: the detail picture needs width and height")
            if pic["type"] == "phones":
                if not pic.get("shots"):
                    fail(f"{where}: phones need shots")
                for shot in pic["shots"]:
                    for key in ("width", "height", "alt"):
                        if not shot.get(key):
                            fail(f"{where}: every phone shot needs {key}")
                    check_set(shot, f"{where}: phone shot")
                    for lang in shot.get("own", []):
                        if lang not in known or lang == DEFAULT:
                            fail(f"{where}: a phone shot has its own files for {lang!r}, which is not another language of the site")
                        check_set({**shot, "base": f'{shot["base"]}-{lang}'}, f"{where}: phone shot in {lang!r}")
                    if "webp" not in shot["formats"]:
                        fail(f"{where}: a phone shot needs a webp file")
            if pic["type"] == "drawn" and pic.get("screen") not in SCREENS:
                fail(f"{where}: unknown drawn screen {pic.get('screen')!r}")
            if pic["type"] == "plate" and not pic.get("items"):
                fail(f"{where}: a plate needs items")
        if "delivered" in item and not (isinstance(item["delivered"], list) and item["delivered"]):
            fail(f"{where}: delivered must be a list of what was handed over")
        thumb = item.get("thumb")
        if thumb:
            check_set(thumb, f"{where}: thumbnail")
            if "webp" not in thumb["formats"] or not (thumb.get("width") and thumb.get("height")):
                fail(f"{where}: a thumbnail needs a webp file, width and height")
        app = item.get("app")
        if app:
            if not app.get("name") or not app.get("href"):
                fail(f"{where}: the app needs a name and an href")
            safe_href(app["href"], where)
            if app["href"].startswith("/") and not os.path.isfile(os.path.join(ROOT, app["href"].strip("/"), "index.html")):
                fail(f"{where}: app {app['href']} not found")
        if "featured" in item and not pic:
            fail(f"{where}: a card on the home page needs a picture")
    return groups, data["entries"]


def target(item):
    """Where a card or a row leads: the entry's own page, a page elsewhere, or nowhere."""
    if item.get("story"):
        return to(f"/work/{item['id']}/")
    href = item.get("href")
    return to(href) if href else href


def name_of(item):
    """Whose work it is, or the name of the app when it has one."""
    who = item.get("who")
    return t(who) if who else item.get("app", {}).get("name")


def stores(item):
    """Links straight to the shops an app is sold in. They sit above the link that covers the whole card."""
    shops = item.get("stores")
    if not shops:
        return ""
    links = "".join(
        f'<a href="{e(shop["href"])}">{e(shop["name"])} <span aria-hidden="true">↗</span></a>' for shop in shops
    )
    return f'<p class="stores">{links}</p>'


def card_kind(item):
    if item.get("client"):
        return f"{t('Client work')} · {t(item['who'])}"
    return " · ".join(part for part in (name_of(item), t(item["kind"])) if part)


def meta_line(item, with_year=False):
    parts = [part for part in (name_of(item), t(item["kind"])) if part]
    if with_year and item.get("year"):
        parts.append(str(item["year"]))
    if with_year and item.get("status"):
        parts.append(t(item["status"]))
    return " · ".join(parts)


def check_set(group, where):
    """A picture set is one crop saved at several widths and formats: <base>-<width>.<format>."""
    for key in ("base", "widths", "formats"):
        if not group.get(key):
            fail(f"{where} needs {key}")
    for fmt in group["formats"]:
        if fmt not in PIC_FORMATS:
            fail(f"{where}: unknown format {fmt!r}")
        for width in group["widths"]:
            name = f'{group["base"]}-{width}.{fmt}'
            if not os.path.isfile(os.path.join(ROOT, name.lstrip("/"))):
                fail(f"{where}: {name} not found")


def spoken(group):
    """A screen with words on it can have its own files in some languages: <base>-<language>-<width>.<format>."""
    if LANG in group.get("own", []):
        return {**group, "base": f'{group["base"]}-{LANG}'}
    return group


def srcset(group, fmt):
    return ", ".join(f'{group["base"]}-{width}.{fmt} {width}w' for width in group["widths"])


def sources(pic, sizes):
    """The phone gets a close crop, wider screens the whole screen; the browser picks the width."""
    out = []
    detail, wide = pic.get("detail"), pic.get("wide")
    if detail:
        for fmt in detail["formats"]:
            out.append(
                f'<source media="{NARROW}" type="{PIC_FORMATS[fmt]}" srcset="{e(srcset(detail, fmt))}" '
                f'sizes="{sizes}" width="{detail["width"]}" height="{detail["height"]}">'
            )
    if wide:
        for fmt in wide["formats"]:
            out.append(f'<source type="{PIC_FORMATS[fmt]}" srcset="{e(srcset(wide, fmt))}" sizes="{sizes}">')
    return "".join(out)


CARD_SIZES = "(max-width: 760px) calc(100vw - 72px), (max-width: 1250px) 50vw, 571px"
LEAD_SIZES = "(max-width: 1040px) calc(100vw - 64px), 920px"


def picture(item, extra="", style="", lead=False):
    """lead: the picture at the top of a work page, loaded at once; cards load theirs when they come near."""
    pic = item["pic"]
    kind = pic["type"]
    style = f' style="{style}"' if style else ""
    load = 'fetchpriority="high" decoding="async"' if lead else 'loading="lazy" decoding="async"'
    if kind == "image":
        img = (
            f'<img src="{e(pic["src"])}" alt="{e(t(pic["alt"]))}" '
            f'width="{pic["width"]}" height="{pic["height"]}" {load}>'
        )
        inner = sources(pic, LEAD_SIZES if lead else CARD_SIZES)
        if inner:
            img = f"<picture>{inner}{img}</picture>"
        mid = " mid" if pic.get("anchor") == "center" else ""
        fade = " fade" if pic.get("fade") else ""
        return f'<div class="card-pic{mid}{fade}{extra}"{style}>{img}</div>'
    if kind == "phones":
        shots = []
        for shot in map(spoken, pic["shots"]):
            inner = "".join(
                f'<source type="{PIC_FORMATS[fmt]}" srcset="{e(srcset(shot, fmt))}" sizes="(max-width: 760px) 130px, 200px">'
                for fmt in shot["formats"] if fmt != "webp"
            )
            shots.append(
                f'<picture>{inner}<img src="{e(shot["base"])}-{max(shot["widths"])}.webp" '
                f'srcset="{e(srcset(shot, "webp"))}" sizes="(max-width: 760px) 130px, 200px" alt="{e(t(shot["alt"]))}" '
                f'width="{shot["width"]}" height="{shot["height"]}" {load}></picture>'
            )
        return f'<div class="card-pic phones{extra}"{style}>{"".join(shots)}</div>'
    if kind == "icon":
        return (
            f'<div class="card-pic icon{extra}"{style}><img src="{e(pic["src"])}" alt="{e(t(pic["alt"]))}" '
            f'width="{pic["width"]}" height="{pic["height"]}" loading="lazy" decoding="async"></div>'
        )
    if kind == "plate":
        rows = "".join(f"<li>{e(t(row))}</li>" for row in pic["items"])
        return f'<div class="card-pic plate{extra}"{style}><p>{e(t(pic.get("label", "Delivered")))}</p><ul>{rows}</ul></div>'
    return (
        f'<div class="card-pic drawn{extra}"{style} aria-hidden="true">\n<div class="mock">\n'
        f'{SCREENS[pic["screen"]]}\n</div>\n</div>'
    )


def render_cards(entries):
    chosen = sorted((i for i in entries if "featured" in i), key=lambda i: i["featured"])
    out = ['<ul class="cards">']
    for n, item in enumerate(chosen):
        href = target(item)
        if not href:
            fail(f"entry {item['id']}: a card on the home page needs a story or a link")
        arrow = "↗" if href.startswith("https://") else "→"
        out += [
            f'<li class="card" style="--i:{n};--t:t-{item["id"]};--p:i-{item["id"]}">',
            '<div class="card-text">',
            f'<p class="card-kind">{e(card_kind(item))}</p>',
            f'<h3><a href="{e(href)}">{e(t(item["title"]))}</a></h3>',
            f'<p class="card-sum">{e(t(item["summary"]))}</p>',
            stores(item) or f'<span class="card-go" aria-hidden="true">{e(t(item.get("go", "See the project")))} {arrow}</span>',
            "</div>",
            # The first card is one screen down: its picture is fetched ahead, quietly, so it is there on arrival.
            picture(item).replace('loading="lazy"', 'loading="eager" fetchpriority="low"') if n == 0 else picture(item),
            "</li>",
        ]
    out.append("</ul>")
    return "\n".join(out)


def thumbnail(item):
    """A small picture at the end of a row in "All work". The title next to it says what it is, so alt stays empty."""
    thumb = item.get("thumb")
    if not thumb:
        return ""
    inner = "".join(
        f'<source type="{PIC_FORMATS[fmt]}" srcset="{e(srcset(thumb, fmt))}" sizes="108px">'
        for fmt in thumb["formats"] if fmt != "webp"
    )
    return (
        f'<picture class="entry-thumb">{inner}<img src="{e(thumb["base"])}-{max(thumb["widths"])}.webp" alt="" '
        f'width="{thumb["width"]}" height="{thumb["height"]}" loading="lazy" decoding="async"></picture>'
    )


def row(item):
    href = target(item)
    title = e(t(item["title"]))
    meta = e(meta_line(item))
    thumb = thumbnail(item)
    kind = "entry has-thumb" if thumb else "entry"
    if not href:
        return (
            f'<li><div class="{kind}"><span class="entry-title">{title}</span>'
            f'<span class="entry-meta">{meta}</span>{thumb}</div></li>'
        )
    mark = ' <span aria-hidden="true">↗</span>' if not item.get("story") else ""
    return (
        f'<li><a class="{kind}" href="{e(href)}">'
        f'<span class="entry-title" style="view-transition-name:t-{item["id"]}">{title}{mark}</span>'
        f'<span class="entry-meta">{meta}</span>{thumb}</a></li>'
    )


def ask():
    return (
        f'<p class="work-ask">{e(t("Need something like this?"))} '
        f'<a href="mailto:{MAIL}">{MAIL}</a></p>'
    )


def lang_row(path):
    """The row of languages in the top corner. Each link leads to the same page in that language;
    on a page without an address of its own (the one for wrong addresses) it leads to the home page."""
    links = []
    for lang in LANGS:
        here = ' aria-current="page"' if lang["id"] == LANG else ""
        links.append(
            f'<a href="{e(to(path or "/", lang["id"]))}" lang="{lang["id"]}" hreflang="{lang["id"]}"{here}>'
            f'{lang["id"].upper()}<span> {e(lang["name"])}</span></a>'
        )
    return f'<nav class="langs" aria-label="{e(t("Language"))}"><div class="wrap">{"".join(links)}</div></nav>'


def alternates(path):
    """Tells search engines that a page has the same content in the other languages."""
    rows = [f'<link rel="alternate" hreflang="{lang["id"]}" href="{SITE}{to(path, lang["id"])}">' for lang in LANGS]
    rows.append(f'<link rel="alternate" hreflang="x-default" href="{SITE}{path}">')
    return "\n".join(rows)


def locale():
    return next(lang["locale"] for lang in LANGS if lang["id"] == LANG)


def page(shell, path, title, description, current, body, more="", style=""):
    # The home page carries the stops of its own dial. Other pages keep two plain links.
    work = to("/work/")
    top = re.sub(r'<a class="(?:dial-only|home-only)"[^>]*>[^<]*</a>\n', "", shell["top"])
    top = top.replace('href="#work"', f'href="{work}"').replace('href="#', f'href="{to("/")}#')
    more = f"\n{more}" if more else ""
    style = f"\n<style>{style}</style>" if style else ""
    if current:
        top = top.replace(f'<a href="{work}">', f'<a href="{work}" aria-current="{current}">')
    if path:
        where = f'<link rel="canonical" href="{SITE}{to(path)}">\n{alternates(path)}'
        og_url = f'\n<meta property="og:url" content="{SITE}{to(path)}">'
        lost = ""
    else:
        where = '<meta name="robots" content="noindex">'
        og_url = ""
        lost = " data-lost"
    # Only the English pages send a visitor on to their own language.
    if LANG == DEFAULT:
        where += f'\n{shell["detect"]}'
    else:
        lost = ""
    return f"""<!doctype html>
<html lang="{LANG}"{lost}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
{where}
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#14161a">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Morcatt">
<meta property="og:locale" content="{locale()}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">{og_url}
<meta property="og:image" content="{SHARE}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(SHARE_ALT)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/assets/icon-64.png">
<link rel="apple-touch-icon" href="/assets/icon-180.png">
<link rel="stylesheet" href="/assets/site.css">{style}
</head>
<body>
<a class="skip" href="#main">{e(t("Skip to content"))}</a>
{lang_row(path)}
{top}

{body}

{shell["foot"]}

{shell["script"]}{more}
</body>
</html>
"""


WALL_SIZES = "(max-width: 900px) calc(100vw - 48px), (max-width: 1250px) 66vw, 800px"


def one_crop(group, alt, width, height, cls):
    inner = "".join(
        f'<source type="{PIC_FORMATS[fmt]}" srcset="{e(srcset(group, fmt))}" sizes="{WALL_SIZES}">'
        for fmt in group["formats"] if fmt != "webp"
    )
    middle = sorted(group["widths"])[len(group["widths"]) // 2]
    return (
        f'<picture class="{cls}">{inner}<img src="{e(group["base"])}-{middle}.webp" '
        f'srcset="{e(srcset(group, "webp"))}" sizes="{WALL_SIZES}" alt="{e(alt)}" '
        f'width="{width}" height="{height}" loading="lazy" decoding="async"></picture>'
    )


def small_only(item):
    """Work without a screen of its own never takes a large place on the wall."""
    return item.get("pic", {}).get("type") not in ("image", "phones")


def piece_picture(item):
    """The picture of one piece on the wall. An image carries two crops: the whole screen for a
    large place, a close-up for a small place and for the phone. The stylesheet shows one of them."""
    pic = item.get("pic")
    if not pic:
        thumb = item.get("thumb")
        if not thumb:
            return ""
        return (
            f'<div class="piece-pic mini"><img src="{e(thumb["base"])}-{max(thumb["widths"])}.webp" alt="" '
            f'width="{thumb["width"]}" height="{thumb["height"]}" loading="lazy" decoding="async">'
            f'<p>{e(t(item["who"]) if item.get("who") else "")}</p></div>'
        )
    kind = pic["type"]
    if kind == "image":
        wide, detail = pic.get("wide"), pic.get("detail")
        if wide:
            whole = one_crop(wide, t(pic["alt"]), pic["width"], pic["height"], "whole")
        else:
            whole = (
                f'<picture class="whole"><img src="{e(pic["src"])}" alt="{e(t(pic["alt"]))}" '
                f'width="{pic["width"]}" height="{pic["height"]}" loading="lazy" decoding="async"></picture>'
            )
        close = one_crop(detail, t(pic["alt"]), detail["width"], detail["height"], "close") if detail else ""
        cls = "piece-pic"
        cls += " mid" if pic.get("anchor") == "center" else ""
        cls += " fade" if pic.get("fade") else ""
        cls += "" if detail else " one"
        return f'<div class="{cls}">{whole}{close}</div>'
    if kind == "phones":
        shots = "".join(
            f'<picture><img src="{e(shot["base"])}-{max(shot["widths"])}.webp" srcset="{e(srcset(shot, "webp"))}" '
            f'sizes="(max-width: 760px) 130px, 200px" alt="{e(t(shot["alt"]))}" width="{shot["width"]}" '
            f'height="{shot["height"]}" loading="lazy" decoding="async"></picture>'
            for shot in map(spoken, pic["shots"])
        )
        return f'<div class="piece-pic phones">{shots}</div>'
    if kind == "plate":
        rows = "".join(f"<li>{e(t(row))}</li>" for row in pic["items"])
        return f'<div class="piece-pic plate"><p>{e(t(pic.get("label", "Delivered")))}</p><ul>{rows}</ul></div>'
    return ""


def lay(items, lead):
    """Sets the wall in whole rows: a large piece with two small ones beside it, then two of
    middle size, and so on. Small places go first to work without a screen, then to the pieces
    at the end of the line. The script on the page does the same when the filter changes.
    Returns the pieces in the order they are drawn, each with its size."""
    big = [i for i in items if not small_only(i)]
    small = [i for i in items if small_only(i)]
    out = []
    turn, flip = 0, False

    def few():
        return small.pop(0) if small else big.pop()

    if lead and big:
        out.append((big.pop(0), "s6"))
    while big or small:
        if not big:
            if len(small) == 1:
                out.append((small.pop(0), "s6"))
            elif len(small) in (2, 4):
                out += [(small.pop(0), "s3"), (small.pop(0), "s3")]
            else:
                out += [(small.pop(0), "s2"), (small.pop(0), "s2"), (small.pop(0), "s2 last")]
        elif len(big) + len(small) >= 3 and (turn % 2 == 0 or len(big) == 1):
            side = " flip" if flip else ""
            flip = not flip
            out.append((big.pop(0), "s4" + side))
            out.append((few(), "s2" + side))
            out.append((few(), "s2" + side))
        elif len(big) >= 2:
            out += [(big.pop(0), "s3"), (big.pop(0), "s3")]
        elif len(small) == 1:
            out += [(big.pop(0), "s4"), (small.pop(0), "s2 tall")]
        else:
            out.append((big.pop(0), "s6"))
        turn += 1
    return out


TINTS = 6


def piece(item, size, place, tint):
    href = target(item)
    wid = item["id"]
    title = e(t(item["title"]))
    pic = piece_picture(item)
    cls = "piece" + ("" if href else " still") + ("" if pic else " bare") + f" {size}"
    small = " data-small" if small_only(item) else ""
    if href:
        mark = ' <span aria-hidden="true">↗</span>' if not item.get("story") else ""
        title = f'<a href="{e(href)}">{title}{mark}</a>'
    text = item["summary"]
    summary = "" if text.rstrip(".").lower() == item["title"].lower() else f'<p class="piece-sum">{e(t(text))}</p>'
    return (
        f'<li class="{cls}" data-g="{item["group"]}" data-n="{place}"{small} style="--c:var(--tint-{tint});--p:i-{wid}">'
        f'{pic}<div class="piece-text"><p class="piece-meta">{e(meta_line(item))}</p>'
        f'<h2 style="view-transition-name:t-{wid}">{title}</h2>{summary}{stores(item)}</div></li>'
    )


# Small and written by hand: it shows one group at a time and sets the wall again, the way lay() does.
WALL_SCRIPT = """<script>
(function () {
  var box = document.querySelector('.sift'), wall = document.querySelector('.wall'), said = document.querySelector('.sift-said');
  if (!box || !wall) return;
  var all = [].slice.call(wall.children).sort(function (a, b) { return a.getAttribute('data-n') - b.getAttribute('data-n'); });
  function lay(group) {
    var big = [], small = [], out = [], turn = 0, flip = false, side;
    function put(piece, size) {
      piece.className = piece.className.replace(/ (s\\d|tall|flip|last)(?= |$)/g, '') + ' ' + size;
      out.push(piece);
    }
    function few() { return small.length ? small.shift() : big.pop(); }
    all.forEach(function (piece) {
      var on = !group || piece.getAttribute('data-g') === group;
      piece.hidden = !on;
      if (on) (piece.hasAttribute('data-small') ? small : big).push(piece);
    });
    if (!group && big.length) put(big.shift(), 's6');
    while (big.length || small.length) {
      if (!big.length) {
        if (small.length === 1) put(small.shift(), 's6');
        else if (small.length === 2 || small.length === 4) { put(small.shift(), 's3'); put(small.shift(), 's3'); }
        else { put(small.shift(), 's2'); put(small.shift(), 's2'); put(small.shift(), 's2 last'); }
      } else if (big.length + small.length >= 3 && (turn % 2 === 0 || big.length === 1)) {
        side = flip ? ' flip' : '';
        flip = !flip;
        put(big.shift(), 's4' + side); put(few(), 's2' + side); put(few(), 's2' + side);
      } else if (big.length >= 2) { put(big.shift(), 's3'); put(big.shift(), 's3'); }
      else if (small.length === 1) { put(big.shift(), 's4'); put(small.shift(), 's2 tall'); }
      else put(big.shift(), 's6');
      turn++;
    }
    out.forEach(function (piece) { wall.appendChild(piece); });
  }
  box.addEventListener('change', function (event) {
    var top;
    lay(event.target.value);
    said.textContent = said.getAttribute('data-say') + ' ' + event.target.nextElementSibling.textContent + '.';
    top = wall.getBoundingClientRect().top;
    if (top < 0) window.scrollTo(0, window.pageYOffset + top - 96);
  });
})();
</script>"""

LIST_LEAD = "Web apps, websites, phone apps and bots. Some of it is work for clients, most of it shown without their names."


def render_list(shell, groups, entries):
    ranked = sorted(entries, key=lambda i: (i.get("featured", 999), entries.index(i)))
    place = {i["id"]: n for n, i in enumerate(ranked)}
    shown = [g for g in groups if any(i["group"] == g["id"] for i in entries)]
    # The filter also works with scripts off: these rules hide the other groups, the script only tidies the rows.
    rules = "".join(
        f'.all:has(.sift [value="{g["id"]}"]:checked) .piece:not([data-g="{g["id"]}"]){{display:none}}' for g in shown
    )
    out = [
        '<main id="main" class="sheet all">',
        f'<h1>{e(t("All work"))}</h1>',
        f'<p class="sheet-lead">{e(t(LIST_LEAD))}</p>',
        '<fieldset class="sift">',
        f'<legend>{e(t("Show"))}</legend>',
        f'<label><input type="radio" name="show" value="" checked><span>{e(t("Everything"))}</span></label>',
    ]
    for group in shown:
        out.append(f'<label><input type="radio" name="show" value="{group["id"]}"><span>{e(t(group["title"]))}</span></label>')
    out += ["</fieldset>", f'<p class="sift-said" role="status" data-say="{e(t("Showing:"))}"></p>', '<ul class="wall">']
    for n, (item, size) in enumerate(lay(ranked, lead=True)):
        html = piece(item, size, place[item["id"]], entries.index(item) * 5 % TINTS + 1)
        # The first picture is what the page opens on, so it does not wait for scrolling.
        out.append(html.replace('loading="lazy"', 'loading="eager"') if n == 0 else html)
    out += ["</ul>", ask(), "</main>"]
    return page(
        shell,
        "/work/",
        t("Work: web apps, websites and tools | Morcatt"),
        t(LIST_LEAD),
        "page",
        "\n".join(out),
        WALL_SCRIPT,
        rules,
    )


def render_work(shell, item, before, after):
    wid = item["id"]
    out = [
        '<main id="main" class="sheet work">',
        f'<a class="back" href="{to("/work/")}"><span aria-hidden="true">←</span> {e(t("All work"))}</a>',
        f'<h1 style="view-transition-name:t-{wid}">{e(t(item["title"]))}</h1>',
        f'<p class="work-meta">{e(meta_line(item, with_year=True))}</p>',
    ]
    if item.get("delivered"):
        rows = "".join(f"<li>{e(t(row))}</li>" for row in item["delivered"])
        out.append(f'<ul class="delivered" aria-label="{e(t("Delivered"))}">{rows}</ul>')
    pic = item.get("pic")
    if pic:
        out.append(picture(item, " work-pic", f"view-transition-name:i-{wid}", lead=True))
    out.append('<div class="story">')
    for part in item["story"]:
        out.append(f'<h2>{e(t(part["title"]))}</h2>')
        out += [f"<p>{e(t(text))}</p>" for text in part["text"]]
    out.append("</div>")
    app = item.get("app")
    if app:
        out.append(f'<a class="mailbar" href="{e(to(app["href"]))}">{e(t("Try {name}").format(name=app["name"]))} <span aria-hidden="true">→</span></a>')
    live = item.get("site")
    if live:
        out.append(f'<a class="mailbar" href="{e(live["href"])}">{e(t("Visit {name}").format(name=live["name"]))} <span aria-hidden="true">↗</span></a>')
    out.append(ask())
    others = [i for i in (before, after) if i and i is not item]
    others = [i for n, i in enumerate(others) if i not in others[:n]]
    if others:
        out += ['<section class="more" aria-labelledby="more-title">', f'<h2 id="more-title">{e(t("More work"))}</h2>', '<ul class="index">']
        out += [row(i) for i in others]
        out += ["</ul>", "</section>"]
    out.append("</main>")
    return page(shell, f"/work/{wid}/", f'{t(item["title"])} | Morcatt', t(item["summary"]), "true", "\n".join(out))


def render_missing(shell):
    # The last line is a whole sentence with its two links, so each language keeps its own word order.
    ask = t('Go to the <a href="/">home page</a> or see <a href="/work/">all work</a>.')
    ask = ask.replace('href="/work/"', f'href="{to("/work/")}"').replace('href="/"', f'href="{to("/")}"')
    body = (
        '<main id="main" class="sheet">\n'
        f'<h1>{e(t("This page is not here"))}</h1>\n'
        f'<p class="sheet-lead">{e(t("The address may be old, or there is a typo in it."))}</p>\n'
        f'<p class="work-ask">{ask}</p>\n'
        "</main>"
    )
    return page(shell, None, t("Page not found | Morcatt"), t("This page is not on morcatt.com."), None, body)


def render_sitemap():
    paths = []
    for folder, names, files in os.walk(ROOT):
        names[:] = sorted(n for n in names if not n.startswith(".") and n != "packages")
        if "index.html" not in files:
            continue
        with open(os.path.join(folder, "index.html"), encoding="utf-8") as f:
            # Pages that only forward to another address are left out too.
            if re.search(r'<meta (name="robots" content="[^"]*noindex|http-equiv="refresh")', f.read()):
                continue
        rel = os.path.relpath(folder, ROOT).replace(os.sep, "/")
        paths.append("/" if rel == "." else f"/{rel}/")
    rows = "\n".join(f"<url><loc>{SITE}{e(p)}</loc></url>" for p in sorted(paths))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{rows}\n</urlset>\n"
    )


ROBOTS = f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n"


def read_shell(home, detect):
    shell = {"detect": detect}
    body = home[home.index("<body>"):]
    for name, pattern in (
        ("top", r'<header class="top">.*?</header>'),
        ("foot", r'<footer class="foot">.*?</footer>'),
        ("script", r"<script>.*?</script>"),
    ):
        found = re.findall(pattern, body, flags=re.S)
        if len(found) != 1:
            fail(f"index.html needs exactly one {name} block, found {len(found)}")
        shell[name] = found[0]
    return shell


def set_cards(home, cards):
    if home.count(CARDS_START) != 1 or home.count(CARDS_END) != 1:
        fail("index.html needs exactly one list of cards, followed by the All work link")
    head, rest = home.split(CARDS_START)
    _, tail = rest.split(CARDS_END)
    return f'{head}{cards}\n<p class="all-work">{tail}'


def home_in(home, entries, detect):
    """The home page in the language being written, made from the English one.

    Parts drawn from the data (the cards, the row of languages) are drawn again. Everything
    else is looked up in "text": first whole pieces of HTML (a sentence with a link in it, the
    headline with its line breaks), then every run of plain text and every label."""
    held = []

    def hold(text):
        held.append(text)
        return f"\x00{len(held) - 1}\x00"

    def local(text):
        return re.sub(r'href="(/[^"]*)"', lambda m: f'href="{e(to(m.group(1)))}"', text)

    out = home.replace(f'<html lang="{DEFAULT}">', f'<html lang="{LANG}">', 1).replace(detect + "\n", "", 1)
    out = re.sub(r'<script type="application/ld\+json">.*?</script>\n', "", out, flags=re.S)
    for tag in ('<link rel="canonical" href="{}">', '<meta property="og:url" content="{}">'):
        out = out.replace(tag.format(f"{SITE}/"), tag.format(f"{SITE}{to('/')}"), 1)
    first = next(lang["locale"] for lang in LANGS if lang["id"] == DEFAULT)
    out = out.replace(f'<meta property="og:locale" content="{first}">', f'<meta property="og:locale" content="{locale()}">', 1)
    out = set_cards(out, hold(render_cards(entries)))
    out = LANG_ROW_RE.sub(lambda m: hold(lang_row("/")), out, count=1)
    out = re.sub(r"<script>.*?</script>", lambda m: hold(m.group(0)), out, flags=re.S)
    for line, said in TEXT.items():
        if "<" in line and line in out:
            if LANG in said:
                out = out.replace(line, hold(local(said[LANG])))
            else:
                MISSING.add((LANG, line))

    def label(match):
        name, value = match.group(1), html.unescape(match.group(2))
        if not re.search(r"[A-Za-z]", value):
            return match.group(0)
        # "content" is also the name of settings that are not words, so it is only changed when known.
        return f'{name}="{e(t(value, quiet=name == "content"))}"'

    parts = re.split(r"(<[^>]+>)", out)
    for n, part in enumerate(parts):
        if part.startswith("<"):
            parts[n] = WORDS_RE.sub(label, part)
            continue
        words = part.strip()
        if re.search(r"[A-Za-z]", words):
            parts[n] = part.replace(words, html.escape(t(html.unescape(words)), quote=False))
    # What was set aside already has its addresses in this language, so it is put back last.
    out = local("".join(parts))
    return re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], out)


def write(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except FileNotFoundError:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"{os.path.relpath(path, ROOT)}: updated")


def main():
    global LANG
    groups, entries = load()
    with open(HOME, encoding="utf-8") as f:
        home = f.read()

    # The English home page: the cards, the row of languages, and what its head says about the other languages.
    for name, pattern in (("row of languages", LANG_ROW_RE), ("list of alternates", ALTERNATES_RE), ("language script", DETECT_RE)):
        if len(pattern.findall(home)) != 1:
            fail(f"index.html needs exactly one {name}")
    others = ", ".join(f"'{lang['id']}'" for lang in LANGS[1:])
    home = set_cards(home, render_cards(entries))
    home = LANG_ROW_RE.sub(lambda m: lang_row("/"), home, count=1)
    home = ALTERNATES_RE.sub(lambda m: alternates("/") + "\n", home, count=1)
    home = re.sub(r"var have = \[[^\]]*\]", f"var have = [{others}]", home, count=1)
    write(HOME, home)
    detect = DETECT_RE.search(home).group(0)

    with_page = [i for i in entries if i.get("story")]
    for lang in LANGS:
        LANG = lang["id"]
        first = LANG == DEFAULT
        base = ROOT if first else os.path.join(ROOT, LANG)
        said = home if first else home_in(home, entries, detect)
        if not first:
            write(os.path.join(base, "index.html"), said)
        shell = read_shell(said, detect)
        write(os.path.join(base, "work", "index.html"), render_list(shell, groups, entries))
        for n, item in enumerate(with_page):
            before = with_page[n - 1]
            after = with_page[(n + 1) % len(with_page)]
            write(os.path.join(base, "work", item["id"], "index.html"), render_work(shell, item, before, after))
        # GitHub Pages serves one 404.html for every wrong address. It is the English one;
        # its script sends a visitor on to /<language>/404/ when their language is another.
        lost = os.path.join(ROOT, "404.html") if first else os.path.join(base, "404", "index.html")
        write(lost, render_missing(shell))
    LANG = DEFAULT

    write(os.path.join(ROOT, "sitemap.xml"), render_sitemap())
    write(os.path.join(ROOT, "robots.txt"), ROBOTS)

    if MISSING:
        print(f"Still in English, {len(MISSING)} lines without a translation in content/work.json:")
        for code, line in sorted(MISSING):
            print(f"  {code}: {line}")


if __name__ == "__main__":
    main()
