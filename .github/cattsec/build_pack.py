"""Face pachetul CattSec: fișierele de date, indexul cu amprentele lor și semnătura indexului.

    python3 -I build_pack.py <folder-ieșire> [--cache <folder>] [--key <cheie-privată.pem>]

Telefonul ia întâi `index.json` și `index.sig`. Verifică semnătura cu cheia publică din aplicație
(ECDSA P-256, SHA-256), apoi amprenta fiecărui fișier. Un index mai vechi decât cel pe care îl are e refuzat.
Cheia privată nu stă niciodată în acest folder: vine din variabila CATTSEC_KEY (GitHub Actions) sau din --key.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import addresses  # noqa: E402
import advisories  # noqa: E402
import exploited  # noqa: E402

FORMAT = 1


def dump(obj):
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")


def sign(data, key_pem):
    """Semnătura DER (ECDSA P-256 + SHA-256), făcută cu openssl. Cheia se scrie doar într-un fișier temporar, apoi se șterge."""
    with tempfile.TemporaryDirectory() as tmp:
        key = os.path.join(tmp, "k.pem")
        with open(key, "w") as f:
            f.write(key_pem)
        os.chmod(key, 0o600)
        msg = os.path.join(tmp, "m")
        with open(msg, "wb") as f:
            f.write(data)
        return subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, msg], check=True, capture_output=True).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--cache", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache"))
    ap.add_argument("--key", help="cheia privată PEM; altfel din variabila CATTSEC_KEY")
    args = ap.parse_args()
    key = open(args.key).read() if args.key else os.environ.get("CATTSEC_KEY", "")
    if not key:
        # Un pachet nesemnat ar fi refuzat de telefon și ar strica perechea index/semnătură de pe site.
        sys.exit("Lipsește cheia (CATTSEC_KEY sau --key): nu scriu nimic.")

    adv, problems = advisories.build(args.cache)
    if problems:
        # Mai bine o zi fără actualizare decât o breșă citită greșit: pachetul vechi rămâne pe site.
        print("Avertismente pe care nu le-am putut citi:", *problems, sep="\n  ", file=sys.stderr)
        sys.exit(2)

    def previous(name):
        path = os.path.join(args.out, name)
        return open(path, "rb").read() if os.path.exists(path) else None

    old_adv = previous("advisories.json")
    try:
        yesterday = json.loads(old_adv)["advisories"] if old_adv else []
    except (ValueError, KeyError):
        yesterday = []
    exploited.annotate(adv, args.cache, yesterday)
    now = int(time.time())

    # Listele de adrese și țările: dacă o sursă nu răspunde azi, rămâne fișierul de ieri.
    extra, notes = {}, []
    for name, make in (("addresses.bin", addresses.addresses), ("countries.bin", addresses.countries)):
        try:
            extra[name], info = make(args.cache)
            notes.append(f"{name}: {info}")
        except Exception as e:  # noqa: BLE001
            old = previous(name)
            if old is None:
                sys.exit(f"{name}: {e}")
            print(f"{name}: păstrez fișierul de ieri ({e})", file=sys.stderr)
            extra[name] = old

    # Aceleași date ca în pachetul publicat: nu facem altul. Telefonul nu are ce lua nou, iar istoricul site-ului rămâne curat.
    same_adv = False
    if old_adv is not None:
        try:
            same_adv = json.loads(old_adv).get("advisories") == json.loads(dump(adv))
        except ValueError:
            pass
    if same_adv and all(previous(n) == d for n, d in extra.items()):
        print(f"{len(adv)} avertismente, nimic nou")
        return

    files = {"advisories.json": old_adv if same_adv else dump({"format": FORMAT, "generated": now, "advisories": adv}), **extra}
    index = dump({
        "format": FORMAT,
        # Crește la fiecare pachet: telefonul refuză un număr mai mic decât cel pe care îl are.
        "version": int(time.strftime("%Y%m%d%H%M", time.gmtime(now))),
        "generated": now,
        "files": {name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)} for name, data in files.items()},
    })

    # Semnătura se face înainte de a scrie ceva: dacă openssl pică, pe site rămâne pachetul vechi, întreg.
    signature = sign(index, key)
    os.makedirs(args.out, exist_ok=True)
    for name, data in [*files.items(), ("index.json", index), ("index.sig", signature)]:
        with open(os.path.join(args.out, name), "wb") as f:
            f.write(data)
    print(f"{len(adv)} avertismente, {sum(len(d) for d in files.values())} octeți;", *notes)


if __name__ == "__main__":
    main()
