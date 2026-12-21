#!/usr/bin/env python3
"""Draws morcatt.com/work/ and the selected work on the home page from content/work.json.

For entries with a public GitHub repo it also shows the latest published
release, kept in content/releases.json so the pages still build offline.

Run from anywhere: python3 -I .github/site/build.py [--offline]
Standard library only.
"""
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, "content", "work.json")
RELEASES = os.path.join(ROOT, "content", "releases.json")
HOME = os.path.join(ROOT, "index.html")
WORK_PAGE = os.path.join(ROOT, "work", "index.html")

ID_RE = re.compile(r"^[a-z0-9-]{1,40}$")
REPO_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,31}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def fail(message):
    sys.exit(f"build.py: {message}")


def e(text):
    return html.escape(str(text), quote=True)


def safe_href(href, where):
    if (href.startswith("/") and not href.startswith("//")) or href.startswith("https://"):
        return href
    fail(f"{where}: link must start with / or https:// ({href!r})")


def load_work():
    with open(WORK, encoding="utf-8") as f:
        entries = json.load(f)["entries"]
    seen = set()
    for item in entries:
        for key in ("id", "title", "year", "kind", "summary"):
            if not item.get(key):
                fail(f"entry {item.get('id', '?')}: missing {key}")
        if not ID_RE.match(item["id"]) or item["id"] in seen:
            fail(f"entry {item['id']}: bad or repeated id")
        seen.add(item["id"])
        if not isinstance(item["year"], int):
            fail(f"entry {item['id']}: year must be a number")
        if item.get("icon") and not os.path.isfile(os.path.join(ROOT, item["icon"].lstrip("/"))):
            fail(f"entry {item['id']}: icon {item['icon']} not found")
        if "repo" in item and not REPO_RE.match(item["repo"]):
            fail(f"entry {item['id']}: bad repo {item['repo']!r}")
        for link in item.get("links", []):
            safe_href(link["href"], f"entry {item['id']}")
    return entries


def latest_release(repo):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "morcatt-site"},
    )
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise
    version = str(data.get("tag_name", "")).removeprefix("v")
    date = str(data.get("published_at", ""))[:10]
    if not VERSION_RE.match(version) or not DATE_RE.match(date):
        return None
    return {"version": version, "date": date}


def refresh_releases(entries, offline):
    try:
        with open(RELEASES, encoding="utf-8") as f:
            cached = json.load(f)
    except FileNotFoundError:
        cached = {}
    releases = {}
    for item in entries:
        repo = item.get("repo")
        if not repo:
            continue
        found = cached.get(repo)
        if not offline:
            try:
                found = latest_release(repo)
            except (urllib.error.URLError, TimeoutError, ValueError) as err:
                print(f"{repo}: kept the saved release ({err})", file=sys.stderr)
        if found:
            releases[repo] = found
    return releases


def mark(item):
    if item.get("icon"):
        shape = " stamp" if item.get("icon_shape") == "stamp" else ""
        return f'<img class="mark{shape}" src="{e(item["icon"])}" alt="" width="44" height="44">'
    return f'<span class="mark letter" aria-hidden="true">{e(item["title"][0])}</span>'


def meta(item, releases):
    text = e(item["kind"])
    release = releases.get(item.get("repo", ""))
    if release:
        text += f' · <span title="Released {e(release["date"])}">{e(release["version"])}</span>'
    return text


def links(item):
    return "".join(
        f'<a href="{e(safe_href(link["href"], item["id"]))}">{e(link["label"])}</a>' for link in item.get("links", [])
    )


def render_featured(entries, releases):
    out = ['<ul class="cards">']
    for item in [i for i in entries if i.get("featured")]:
        first = (item.get("links") or [{"label": "Read more", "href": f"/work/#{item['id']}"}])[0]
        out += [
            '<li class="card">',
            mark(item),
            "<div>",
            f'<h3>{e(item["title"])}</h3>',
            f'<p class="meta">{meta(item, releases)}</p>',
            f'<p>{e(item["summary"])}</p>',
            f'<a href="{e(safe_href(first["href"], item["id"]))}">{e(first["label"])}</a>' if item.get("links") else "",
            "</div>",
            "</li>",
        ]
    out.append("</ul>")
    return "\n".join(line for line in out if line)


def render_work(entries, releases):
    out = []
    for year in sorted({i["year"] for i in entries}, reverse=True):
        out += [f'<section class="year" aria-labelledby="y{year}">', f'<h2 id="y{year}">{year}</h2>', '<ul class="entries">']
        for item in [i for i in entries if i["year"] == year]:
            row = [
                f'<li class="entry" id="{e(item["id"])}">',
                mark(item),
                "<div>",
                f'<h3>{e(item["title"])}</h3>',
                f'<p class="meta">{meta(item, releases)}</p>',
                f'<p>{e(item["summary"])}</p>',
            ]
            if item.get("links"):
                row.append(f'<div class="links">{links(item)}</div>')
            row += ["</div>", "</li>"]
            out += row
        out += ["</ul>", "</section>"]
    return "\n".join(out)


def replace_block(path, name, body):
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    with open(path, encoding="utf-8") as f:
        page = f.read()
    if page.count(start) != 1 or page.count(end) != 1:
        fail(f"{os.path.relpath(path, ROOT)} needs exactly one {start} and one {end}")
    head, rest = page.split(start)
    _, tail = rest.split(end)
    new_page = f"{head}{start}\n{body}\n{end}{tail}"
    if new_page != page:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_page)
        print(f"{os.path.relpath(path, ROOT)}: updated")


def main():
    entries = load_work()
    releases = refresh_releases(entries, "--offline" in sys.argv[1:])
    replace_block(HOME, "featured", render_featured(entries, releases))
    replace_block(WORK_PAGE, "work", render_work(entries, releases))
    with open(RELEASES, "w", encoding="utf-8") as f:
        json.dump(releases, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
