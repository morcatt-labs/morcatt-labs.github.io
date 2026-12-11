"""Ce e nou la Synology de ieri: breșe noi în listă și ghidurile de urgență schimbate.

Scrie pe primul rând titlul unui issue și dedesubt textul lui; nimic, dacă nu e nimic nou.
Ghidul „Ce faci dacă cineva a intrat” din Cattdeck e scris după paginile din PAGES: când Synology
le schimbă, textul din aplicație trebuie recitit.

Folosire: watch.py advisories-vechi.json advisories-noi.json watch.json
"""

import json
import re
import sys
import urllib.request

PAGES = {
    "Ransomware: verificare și recuperare":
        "https://kb.synology.com/en-global/DSM/tutorial/How_to_check_recover_protect_external_drives_after_ransomware_attack",
    "Ransomware: prevenire și pașii de urgență":
        "https://kb.synology.com/en-global/DSM/tutorial/How_can_I_prevent_ransomeware_attacks_on_my_Synology_device",
}


def advisories(path):
    try:
        with open(path) as f:
            return {a["id"]: a for a in json.load(f)["advisories"]}
    except (OSError, ValueError, KeyError):
        return None


def page_date(url):
    """Data ultimei schimbări, din câmpul doc_date al paginii (secunde). None dacă pagina nu răspunde."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Morcatt Labs CattSec)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read().decode("utf-8", "replace")
    except OSError as e:
        print(f"{url}: {e}", file=sys.stderr)
        return None
    m = re.search(r'"doc_date"\s*:\s*(\d{9,11})', html)
    return int(m.group(1)) if m else None


def main():
    old_path, new_path, state_path = sys.argv[1:4]
    old, new = advisories(old_path), advisories(new_path)
    lines, titles = [], []

    # Fără lista de ieri nu știm ce e nou: mai bine tăcere decât 80 de alarme.
    if old is not None and new is not None:
        fresh = [new[i] for i in new if i not in old]
        for a in fresh:
            sev = a.get("severity") or "?"
            lines.append(f"- **{a['id']}** ({sev}): {a.get('title', '')}\n  {a.get('url', '')}")
        if fresh:
            titles.append("breșă nouă " + ", ".join(a["id"].replace("Synology-", "") for a in fresh))

    try:
        with open(state_path) as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    changed = []
    for name, url in PAGES.items():
        date = page_date(url)
        if date is None:
            continue
        known = state.get(url)
        if known is not None and date != known:
            changed.append(f"- {name}\n  {url}")
        state[url] = date
    with open(state_path, "w") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.write("\n")
    if changed:
        titles.append("ghid de urgență schimbat")
        lines.append(("\n" if lines else "") + "Synology a schimbat un ghid după care e scris „Ce faci dacă cineva a intrat” din Cattdeck. "
                     "De recitit și de pus la zi textul din aplicație, dacă s-au schimbat pașii:")
        lines.extend(changed)

    if titles:
        print("Synology: " + "; ".join(titles))
        print("\n".join(lines))


if __name__ == "__main__":
    main()
