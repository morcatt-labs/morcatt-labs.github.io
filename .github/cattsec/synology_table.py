"""Citește tabelul „Affected Products” dintr-o pagină de avertisment Synology.

Pagina e HTML. Ne interesează doar trei coloane: produsul, gravitatea și ce actualizare repară.
Plus atenuarea („Mitigation”) și CVE-urile cu scorurile lor, din partea „Detail”.
"""
from html.parser import HTMLParser
import re


class _Cells(HTMLParser):
    """Strânge rândurile de tabel ca liste de celule (text curat)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.row, self.cell, self.depth = [], None, None, 0

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            self.tables.append([])
        elif tag == "tr" and self.depth:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append("\n")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            text = "".join(self.cell)
            text = "\n".join(re.sub(r"\s+", " ", x).strip() for x in text.split("\n"))
            self.row.append(text.strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.tables[-1].append(self.row)
            self.row = None
        elif tag == "table":
            self.depth -= 1

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def parse(html):
    """{"rows": [[produs, gravitate, reparat]], "mitigation": str, "cves": {cve: scor}}"""
    start = html.find("Affected Products")
    if start < 0:
        return None
    p = _Cells()
    p.feed(html[start:])
    rows = []
    for table in p.tables:
        for r in table:
            if len(r) >= 3 and r[0] != "Product":
                rows.append(r[:3])
        if rows:
            break
    mit = ""
    m = re.search(r"Mitigation(.*?)Detail", html[start:], re.S)
    if m:
        mit = _text(m.group(1))
    cves = {}
    for m in re.finditer(r"(CVE-\d{4}-\d{4,})(.{0,600}?)CVSS3 Base Score:\s*([\d.]+)", _text(html[start:])):
        cves[m.group(1)] = max(cves.get(m.group(1), 0.0), float(m.group(3)))
    if not cves:
        for c in re.findall(r"CVE-\d{4}-\d{4,}", _text(html[start:])):
            cves.setdefault(c, 0.0)
    return {"rows": rows, "mitigation": mit, "cves": cves}
