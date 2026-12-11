"""Adresele rău-famate și țările, ca fișiere mici pe care telefonul le caută singur.

- IPsum (stamparm): adrese văzute în mai multe liste publice de atacatori; păstrăm doar cele din cel puțin 2 liste.
- FireHOL level2: rețele care au atacat în ultimele zile (blocklist.de, DShield, GreenSnow și altele).
- Tor: adresele de ieșire ale rețelei Tor (copia FireHOL a listei Tor Project; Tor Project direct, dacă aceea lipsește).
- DB-IP Lite: țara fiecărei adrese IPv4 (CC BY 4.0, „IP Geolocation by DB-IP”).

Telefonul nu întreabă pe nimeni despre adresele din jurnalul NAS-ului: le caută în aceste fișiere, pe telefon.
Fișierele sunt comprimate (deflate fără antet) și au formatul descris la `addresses()` și `countries()`.
"""
import datetime
import gzip
import ipaddress
import os
import struct
import subprocess
import zlib

IPSUM = "https://raw.githubusercontent.com/stamparm/ipsum/master/ipsum.txt"
FIREHOL = "https://raw.githubusercontent.com/firehol/blocklist-ipsets/master/firehol_level2.netset"
# Tor Project nu răspunde de pe serverele GitHub Actions; copia FireHOL e pe aceeași gazdă ca restul listelor.
TOR = ["https://raw.githubusercontent.com/firehol/blocklist-ipsets/master/tor_exits.ipset",
       "https://check.torproject.org/torbulkexitlist"]
DBIP = "https://download.db-ip.com/free/dbip-country-lite-{month}.csv.gz"

# O rețea mai mare de atât într-o listă e mai degrabă o greșeală decât un atacator: o aruncăm.
WIDEST = 1 << 16


def _get(url, path, max_age=6 * 3600):
    import time
    if not (os.path.exists(path) and os.path.getsize(path) > 0 and time.time() - os.path.getmtime(path) < max_age):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        subprocess.run(["curl", "-s", "-L", "-f", "-m", "120", "--retry", "3", "--retry-delay", "5", "-A", "Mozilla/5.0 (Morcatt Labs pack builder)", "-o", path, url], check=True)
    return path


def _public(start, end):
    """Rețeaua e în întregime publică: fără adrese locale, rezervate sau de multicast."""
    for ip in (start, end):
        a = ipaddress.IPv4Address(ip)
        if not a.is_global or a.is_multicast:
            return False
    return True


def _deflate(data):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()


def addresses(cache):
    """`addresses.bin`: „CSA1”, apoi trei liste, fiecare cu numărul de rânduri (u32, big-endian) în față:
    IPsum: [adresă u32, în câte liste u8]; Tor: [adresă u32]; FireHOL: [început u32, sfârșit u32]. Toate sortate."""
    ipsum = {}
    for line in open(_get(IPSUM, os.path.join(cache, "ipsum.txt")), encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        ip, count = line.split()
        n = int(ipaddress.IPv4Address(ip))
        if int(count) >= 2 and _public(n, n):
            ipsum[n] = min(int(count), 255)
    tor = set()
    path = None
    for i, url in enumerate(TOR):
        try:
            path = _get(url, os.path.join(cache, f"tor{i}.txt"))
            break
        except subprocess.CalledProcessError:
            continue
    if path is None:
        raise ValueError("Tor: nicio sursă nu răspunde")
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and ":" not in line:
            n = int(ipaddress.IPv4Address(line))
            if _public(n, n):
                tor.add(n)
    nets = []
    for line in open(_get(FIREHOL, os.path.join(cache, "firehol2.netset")), encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        net = ipaddress.IPv4Network(line, strict=False)
        start, end = int(net.network_address), int(net.broadcast_address)
        if end - start + 1 <= WIDEST and _public(start, end):
            nets.append((start, end))
    nets.sort()
    merged = []
    for s, e in nets:
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out = bytearray(b"CSA1")
    out += struct.pack(">I", len(ipsum)) + b"".join(struct.pack(">IB", n, ipsum[n]) for n in sorted(ipsum))
    out += struct.pack(">I", len(tor)) + b"".join(struct.pack(">I", n) for n in sorted(tor))
    out += struct.pack(">I", len(merged)) + b"".join(struct.pack(">II", s, e) for s, e in merged)
    if len(ipsum) < 1000 or len(tor) < 100 or len(merged) < 1000:
        raise ValueError(f"liste prea mici: IPsum {len(ipsum)}, Tor {len(tor)}, FireHOL {len(merged)}")
    return _deflate(bytes(out)), {"ipsum": len(ipsum), "tor": len(tor), "firehol": len(merged)}


def countries(cache, today=None):
    """`countries.bin`: „CSC1”, numărul de țări (u8) și codurile lor (câte 2 litere), apoi numărul de rânduri (u32)
    și rândurile [prima adresă a intervalului u32, indicele țării u8]. Intervalele se țin unul după altul, fără goluri."""
    today = today or datetime.date.today()
    first = today.replace(day=1)
    months = [first.strftime("%Y-%m"), (first - datetime.timedelta(days=1)).strftime("%Y-%m")]
    path = None
    for month in months:
        try:
            path = _get(DBIP.format(month=month), os.path.join(cache, f"dbip-{month}.csv.gz"), max_age=7 * 86400)
            break
        except subprocess.CalledProcessError:
            continue
    if path is None:
        raise ValueError("DB-IP: nicio bază pentru luna aceasta sau cea trecută")
    rows = []
    for line in gzip.open(path, "rt", encoding="utf-8"):
        a, b, code = line.strip().split(",")
        if ":" in a:
            continue
        rows.append((int(ipaddress.IPv4Address(a)), int(ipaddress.IPv4Address(b)), code))
    rows.sort()
    merged = []
    for s, e, c in rows:
        if merged and merged[-1][2] == c and merged[-1][1] + 1 == s:
            merged[-1][1] = e
        else:
            merged.append([s, e, c])
    for i in range(1, len(merged)):
        if merged[i][0] != merged[i - 1][1] + 1:
            raise ValueError("DB-IP: goluri între intervale")
    codes = sorted({c for _, _, c in merged})
    if len(codes) > 255 or any(len(c) != 2 for c in codes) or len(merged) < 100000:
        raise ValueError(f"DB-IP: formă neașteptată ({len(codes)} țări, {len(merged)} rânduri)")
    index = {c: i for i, c in enumerate(codes)}
    out = bytearray(b"CSC1") + bytes([len(codes)]) + "".join(codes).encode("ascii")
    out += struct.pack(">I", len(merged)) + b"".join(struct.pack(">IB", s, index[c]) for s, _, c in merged)
    return _deflate(bytes(out)), {"countries": len(codes), "ranges": len(merged)}
