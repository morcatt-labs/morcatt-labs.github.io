"""Breșele Synology, ca listă pe care telefonul o poate compara cu DSM-ul și pachetele lui.

Sursa: fluxul RSS cu avertismentele și pagina fiecărui avertisment (tabelul „Affected Products”).
Telefonul nu citește niciodată HTML: citim noi aici, o dată pe zi, și publicăm rezultatul semnat.

Orice rând pe care nu-l înțelegem oprește generarea: mai bine o zi fără actualizare decât o breșă citită greșit.
"""
import json
import os
import re
import subprocess
import sys
import time
from email.utils import parsedate_to_datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import synology_table  # noqa: E402

RSS = "https://www.synology.com/api/rssfeed/security/en-global"
PAGE = "https://www.synology.com/en-global/security/advisory/{slug}"
HERE = os.path.dirname(os.path.abspath(__file__))
SEVERITY = {"critical": "critical", "important": "important", "moderate": "moderate", "low": "low"}


def fetch(url, path, max_age=None):
    """Descarcă o dată și ține minte. `max_age` în secunde: fluxul RSS se ia din nou zilnic, paginile nu se schimbă."""
    if os.path.exists(path) and os.path.getsize(path) > 0:
        if max_age is None or time.time() - os.path.getmtime(path) < max_age:
            return open(path, encoding="utf-8").read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run(["curl", "-sS", "-L", "-f", "-m", "60", "--retry", "3", "--retry-delay", "15", "--retry-all-errors", "-A", "Mozilla/5.0 (Morcatt Labs pack builder)", "-o", path, url], check=True)
    time.sleep(1)  # politicos cu serverul Synology
    return open(path, encoding="utf-8").read()


def rss_items(xml, since_year):
    out = []
    for it in re.findall(r"<item>(.*?)</item>", xml, re.S):
        title = re.search(r"<title>(.*?)</title>", it, re.S).group(1).strip()
        link = re.search(r"<link>(.*?)</link>", it).group(1).strip()
        date = parsedate_to_datetime(re.search(r"<pubDate>(.*?)</pubDate>", it).group(1))
        if date.year >= since_year:
            out.append({"slug": link.rsplit("/", 1)[1], "title": title, "date": date.date().isoformat()})
    return out


VERSION = r"(\d[\w.]*-\d[\w-]*|\d+(?:\.\d+)+|\d{6,})"


def dsm_range(text):
    """„(DSM 7.2 or above)” → {"from": "7.2"}; „(DSM 7.0 – 7.1)” → {"from": "7.0", "to": "7.1"}; „(DSM 6.2)” → {"from": "6.2", "to": "6.2"}."""
    t = text.strip().strip("()").strip()
    if not t:
        return {}
    m = re.fullmatch(r"DSM (\d+(?:\.\d+)*) or above", t)
    if m:
        return {"from": m.group(1)}
    m = re.fullmatch(r"DSM (\d+(?:\.\d+)*)\s*[–-]\s*(\d+(?:\.\d+)*)", t)
    if m:
        return {"from": m.group(1), "to": m.group(2)}
    m = re.fullmatch(r"DSM (\d+(?:\.\d+)*)", t)
    if m:
        return {"from": m.group(1), "to": m.group(1)}
    if t.startswith("Upgrading to"):
        return {}  # doar o recomandare spre o ramură mai nouă, nu o condiție
    if t.startswith("DSM Enterprise"):
        return None  # nu e pentru un NAS obișnuit
    raise ValueError(f"interval DSM necunoscut: {text!r}")


def fixes(text):
    """Coloana „Fixed Release Availability” → [(versiune, interval DSM)] sau un cuvânt: wontfix / open / none."""
    t = text.strip()
    low = t.lower()
    if t in ("N/A", ""):
        return "none"
    if low.startswith("will not fix") or low.startswith("no fix will be provided"):
        return "wontfix"
    if low in ("pending", "ongoing"):
        return "open"
    out = []
    # „Upgrade to X or above.”, „Upgrade to X or Y or above.”, „Upgrade DSM 6.2 to X or above.”, urmate de „(DSM …)”.
    for m in re.finditer(r"Upgrade (?:DSM [\d.]+ |SRM [\d.]+ |SRM )?to\s*" + VERSION + r"(?:\s+or\s+" + VERSION + r")?\s+or above\.?\s*(\([^)]*\))?", t):
        rng = dsm_range(m.group(3) or "")
        if rng is None:
            continue
        for v in (m.group(1), m.group(2)):
            if v:
                out.append((v, rng))
    rest = re.sub(r"Upgrad\w+ (?:DSM [\d.]+ |SRM [\d.]+ |SRM )?to.*?or above\.?(\s*\([^)]*\))?", "", t).strip(" .\n")
    if not out or rest:
        raise ValueError(f"reparație necunoscută: {text!r}")
    return out


def product(name, products):
    """„Synology Calendar for DSM 7.4” → ("package", "Calendar", {"from": "7.4", "to": "7.4"}); „DSM 7.2.2” → ("dsm", "7.2.2", {})."""
    n = name.strip()
    for prefix in products["ignore"]:
        if n == prefix or n.startswith(prefix + " ") or n.startswith(prefix + "("):
            return None
    if re.search(r" for SRM\b", n):
        return None
    m = re.fullmatch(r"(.+?) for DSM (\d+(?:\.\d+)*)", n)
    base, rng = (m.group(1), {"from": m.group(2), "to": m.group(2)}) if m else (n, {})
    m = re.fullmatch(r"(DSM|DSM UC|DSMUC) (\d+(?:\.\d+)*)", base)
    if m:
        return None if m.group(1) != "DSM" else ("dsm", m.group(2), {})
    if base in products["packages"]:
        return ("package", products["packages"][base], rng)
    raise ValueError(f"produs necunoscut: {name!r}")


def build(cache, since_year=2021):
    products = json.load(open(os.path.join(HERE, "products.json"), encoding="utf-8"))
    xml = fetch(RSS, os.path.join(cache, "rss.xml"), max_age=6 * 3600)
    problems, advisories = [], []
    for item in rss_items(xml, since_year):
        html = fetch(PAGE.format(slug=item["slug"]), os.path.join(cache, "pages", item["slug"] + ".html"))
        table = synology_table.parse(html)
        if table is None:
            problems.append(f"{item['slug']}: fără tabel")
            continue
        affected, worst = [], None
        for name, severity, fixed in table["rows"]:
            if not name and not fixed:
                continue
            if severity.lower().startswith("not affected"):
                continue
            try:
                what = product(name, products)
                if what is None:
                    continue
                f = fixes(fixed)
            except ValueError as e:
                problems.append(f"{item['slug']}: {e}")
                continue
            if f == "none" or severity.lower().startswith("not affected"):
                continue
            sev = SEVERITY.get(severity.lower())
            if sev is None:
                problems.append(f"{item['slug']}: gravitate necunoscută {severity!r}")
                continue
            order = list(SEVERITY)
            worst = sev if worst is None or order.index(sev) < order.index(worst) else worst
            kind, key, rng = what
            base = {"dsm": key} if kind == "dsm" else {"package": key, **({"on": rng} if rng else {})}
            if isinstance(f, str):
                affected.append({**base, "severity": sev, "status": f})
            else:
                for version, frange in f:
                    on = frange or rng
                    entry = {**base, "severity": sev, "fixed": version}
                    if kind == "package" and on:
                        entry["on"] = on
                    affected.append(entry)
        if not affected:
            continue
        mitigation = table["mitigation"].strip()
        advisories.append({
            "id": item["title"].split(" ", 1)[0],
            "title": item["title"].split(" ", 1)[1] if " " in item["title"] else item["title"],
            "date": item["date"],
            "url": PAGE.format(slug=item["slug"]),
            "severity": worst,
            "cves": sorted(table["cves"]),
            "cvss": max(table["cves"].values(), default=0.0),
            **({"mitigation": mitigation} if mitigation and mitigation.lower() != "none" else {}),
            "affected": affected,
        })
    return advisories, problems


if __name__ == "__main__":
    cache = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, ".cache")
    adv, problems = build(cache)
    print(json.dumps({"count": len(adv), "problems": problems}, ensure_ascii=False, indent=1))
