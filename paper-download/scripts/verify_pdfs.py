#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_pdfs.py — audit a folder of downloaded paper PDFs for integrity.
Catches the failure modes that a %PDF+size check misses:
  * WRONG-CONTENT : Sci-Hub served a different paper (text doesn't match filename title)
  * DUP           : byte-identical duplicates (same paper, two filenames)
  * NO-TEXT       : no extractable text layer (scanned/image PDF — verify manually)

Needs: python3 + pdftotext (poppler).  Read-only by default; --delete-dups removes
redundant duplicate copies (keeps the longest filename).

Usage:
  python3 verify_pdfs.py FOLDER [--delete-dups]
Filenames are assumed to encode the title, e.g. Author_Year_Title-slug.pdf
"""
import os, re, sys, subprocess, hashlib, argparse
from collections import defaultdict

_STOP = set("the a an of for and with via to in on from using based study novel effect "
            "effects toward characterization analysis properties improved enhanced application "
            "applications review their its by as is between treatment results method methods "
            "surface clinical patients tissue performance functional function approach".split())
def text(f, pages=3):
    try: return subprocess.run(["pdftotext","-l",str(pages),f,"-"], capture_output=True, timeout=30
                              ).stdout.decode("utf-8","replace")
    except Exception: return ""
def title_from_name(f):
    b = re.sub(r"^([A-Za-z一-鿿]+_)?\d{4}_", "", f[:-4])   # drop Author_Year_
    b = re.sub(r"^\d{4}_", "", b)
    return b.replace("-", " ")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("folder"); ap.add_argument("--delete-dups", action="store_true")
    a = ap.parse_args()
    os.chdir(a.folder)
    files = sorted(f for f in os.listdir(".") if f.lower().endswith(".pdf"))
    if not files: print("no PDFs in", a.folder); return
    byhash = defaultdict(list)
    for f in files: byhash[hashlib.md5(open(f,"rb").read()).hexdigest()].append(f)

    wrong, review, notext, dups = [], [], [], []
    for f in files:
        t = text(f).lower(); tl = len(t.strip())
        if 'nomes de lugar' in t or 'revista de letras' in t: wrong.append((f, "JSTOR-garbage")); continue
        if tl < 150: notext.append(f); continue
        toks = [w for w in set(re.findall(r"[a-z]{6,}", title_from_name(f).lower())) if w not in _STOP]
        if len(toks) >= 4:
            hits = sum(1 for w in toks if w in t)
            if hits < max(2, int(len(toks)*0.34)):
                real = next((ln.strip() for ln in text(f).splitlines()
                             if len(ln.strip())>14 and not re.match(r'(accepted|available|www|doi|type |published|contents|journal|elsevier|received|cardiovascular$)', ln.strip(), re.I)), "?")
                (wrong if hits == 0 else review).append((f, f"{hits}/{len(toks)} title words; looks like: {real[:55]}"))
    delete = set()
    for h, g in byhash.items():
        if len(g) > 1:
            keep = sorted(g, key=len)[-1]; rm = [x for x in g if x != keep]
            dups.append((keep, rm))
            delete.update(rm)

    print(f"=== {len(files)} PDFs in {a.folder} ===")
    print(f"\n❌ WRONG-CONTENT ({len(wrong)}) — 0 title words in text; delete & re-fetch (Sci-Hub mis-serve):")
    for f, why in wrong: print(f"   {f}\n      -> {why}")
    print(f"\n🔎 REVIEW ({len(review)}) — low title match; probably fine, glance to confirm:")
    for f, why in review: print(f"   {f}\n      -> {why}")
    print(f"\n⚠️  NO-TEXT / unverifiable ({len(notext)}) — open & check manually (may be valid scans):")
    for f in notext: print(f"   {f}")
    print(f"\n♻️  DUPLICATE groups ({len(dups)}):")
    for keep, rm in dups: print(f"   keep {keep}\n      dup {', '.join(rm)}")
    if a.delete_dups and delete:
        for f in delete: os.remove(f)
        print(f"\ndeleted {len(delete)} duplicate copies.")
    elif delete:
        print(f"\n(run with --delete-dups to remove {len(delete)} duplicate copies)")

if __name__ == "__main__":
    main()
