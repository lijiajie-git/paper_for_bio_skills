#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
download_papers.py — batch-download academic paper PDFs.

Pipeline per item (stop on first hit):
  1. resolve DOI:  given DOI  ->  PMID via NCBI idconv  ->  Crossref title search
  2. open-access:  Europe PMC render (most reliable)  ->  Unpaywall PDF urls
  3. Sci-Hub fallback (cookie-primed, multi-mirror, retry) — only if a DOI exists
  4. validate (%PDF header + size), save, write manifest.md + _results.json

Dependencies: python3 (stdlib only) + curl.  NO pip packages required.

Usage:
  python3 download_papers.py INPUT [--out DIR] [--email you@example.com] [--workers 3]

INPUT may be:
  * a .json file: a JSON list of objects {title?, doi?, pmid?, pmcid?, authors?, year?}
  * a .txt / .md file: one item per line, each a DOI / PMID / PMCID / or a paper title
  * '-' to read such lines from stdin

Notes:
  * Keep --workers low (default 3). Sci-Hub's ddos-guard rate-limits parallel hits.
  * Failures (paywalled / not on Sci-Hub) are listed in manifest.md with links —
    feed _results.json to the paper-vpn-list skill to get a VPN one-click list.
"""
import json, re, os, sys, time, argparse, tempfile, subprocess, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
SCIHUB = ["https://sci-hub.st", "https://sci-hub.ru", "https://sci-hub.wf", "https://sci-hub.se"]

def ctext(u, t=40, e=None):
    try: return subprocess.run(["curl","-sL","--max-time",str(t),"-A",UA]+(e or [])+[u],
                               capture_output=True, timeout=t+10).stdout.decode("utf-8","replace")
    except Exception: return ""
def cbytes(u, t=90, e=None):
    try: return subprocess.run(["curl","-sL","--max-time",str(t),"-A",UA]+(e or [])+[u],
                               capture_output=True, timeout=t+15).stdout
    except Exception: return b""
def is_pdf(d): return d[:5] == b"%PDF-" and len(d) > 30000

# --- content verification: Sci-Hub sometimes serves a COMPLETELY DIFFERENT pdf
#     that still passes %PDF+size. Verify the text matches the expected title. ---
import shutil
_STOP = set("the a an of for and with via to in on from using based study novel effect "
            "effects toward characterization analysis properties improved enhanced application "
            "applications review their its by as is between treatment results method methods "
            "surface clinical patients tissue performance functional function approach".split())
def verify_ok(path, title):
    """Reject ONLY when clearly a different paper (zero distinctive title words present).
    Conservative on purpose — a false reject throws away a good download. With no
    pdftotext / no title / image-only PDF we cannot disprove it, so accept."""
    if not title or not shutil.which("pdftotext"): return True
    try:
        t = subprocess.run(["pdftotext","-l","4",path,"-"], capture_output=True, timeout=30
                          ).stdout.decode("utf-8","replace").lower()
    except Exception: return True
    if len(t.strip()) < 150: return True                       # scanned/image PDF — can't verify
    toks = [w for w in set(re.findall(r"[a-z]{6,}", title.lower())) if w not in _STOP]
    if len(toks) < 4: return True                              # too few distinctive words to judge
    return sum(1 for w in toks if w in t) >= 1                 # accept if ANY distinctive word appears
def crossref_title(doi):
    try: return (json.loads(ctext(f"https://api.crossref.org/works/{doi}", 25))["message"].get("title") or [""])[0]
    except Exception: return ""

def slug(s, n=44):
    s = re.sub(r"[^A-Za-z0-9 ]", " ", s or ""); s = re.sub(r"\s+", "-", s.strip())
    return s[:n].strip("-")
def fname(p):
    a = (p.get("authors") or "").split()[0] if p.get("authors") else ""
    a = re.sub(r"[^A-Za-z]", "", a)
    base = "_".join(x for x in [a, str(p.get("year") or ""), slug(p.get("title") or "")] if x)
    if not base: base = slug((p.get("doi") or "paper").replace("/", "-"), 60)
    return base + ".pdf"

# ---------- DOI / ID resolution ----------
def idconv(idv, email):
    try:
        d = json.loads(ctext(f"https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
                             f"?ids={urllib.parse.quote(idv)}&format=json&tool=paperdl&email={email}", 25))
        r = d.get("records", [{}])[0]
        return r.get("doi"), r.get("pmcid")
    except Exception: return None, None
def crossref(title, email):
    u = "https://api.crossref.org/works?" + urllib.parse.urlencode(
        {"query.bibliographic": title, "rows": 4, "mailto": email})
    try: items = json.loads(ctext(u, 30))["message"]["items"]
    except Exception: return None
    qs = set(re.findall(r"[a-z]{4,}", (title or "").lower())); best = None
    for it in items:
        t = (it.get("title") or [""])[0]; ts = set(re.findall(r"[a-z]{4,}", t.lower()))
        ov = len(qs & ts) / max(1, len(qs))
        if best is None or ov > best[0]: best = (ov, it.get("DOI"))
    return best[1] if best and best[0] >= 0.45 else None

def resolve(p, email):
    doi = (p.get("doi") or "").strip()
    pmcid = p.get("pmcid")
    if doi in ("", "-"): doi = ""
    if not doi and p.get("pmid"):
        d, pmc = idconv(str(p["pmid"]), email)
        if d: doi = d
        if pmc and not pmcid: pmcid = pmc
    if not doi and p.get("title"):
        doi = crossref(p["title"], email) or ""
    if doi and not pmcid:
        _, pmc = idconv(doi, email)
        pmcid = pmcid or pmc
    return doi, pmcid

# ---------- open access ----------
def europepmc(pmcid):
    if not pmcid: return None
    for u in [f"https://europepmc.org/articles/{pmcid}?pdf=render",
              f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextPDF"]:
        d = cbytes(u, 90)
        if is_pdf(d): return d, u
def unpaywall(doi, email):
    try: d = json.loads(ctext(f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}?email={email}", 25))
    except Exception: return []
    if not d.get("is_oa"): return []
    out = []
    for loc in [d.get("best_oa_location")] + (d.get("oa_locations") or []):
        if loc:
            for k in ("url_for_pdf", "url"):
                if loc.get(k) and loc[k] not in out: out.append(loc[k])
    return out
def pmc_from_urls(urls):
    out = []
    for u in urls or []:
        m = re.search(r"/articles/(?:PMC)?(\d{5,8})", u) or re.search(r"(?:^|[^0-9])PMC(\d{5,8})", u)
        if m:
            pid = "PMC" + m.group(1)
            if pid not in out: out.append(pid)
    return out

# ---------- Sci-Hub (cookie-primed) ----------
def scihub(doi):
    cj = tempfile.mktemp(suffix=".txt")
    for attempt in range(3):
        for b in SCIHUB:
            ctext(b + "/", 20, ["-c", cj])                       # prime ddos-guard cookie
            h = ctext(f"{b}/{doi}", 45, ["-b", cj, "-c", cj])
            if len(h) < 1500 or re.search(r"article not found|не найдена|not in our database", h, re.I):
                continue
            cand  = re.findall(r'location\.href\s*=\s*[\'"]([^\'"]+\.pdf[^\'"]*)', h, re.I)
            cand += re.findall(r'<(?:iframe|embed)[^>]+src\s*=\s*[\'"]([^\'"]+\.pdf[^\'"]*)', h, re.I)
            cand += re.findall(r'(?:src|href)\s*=\s*[\'"]([^\'"]+\.pdf(?:\?[^\'"]*)?)', h, re.I)
            cand += re.findall(r'(?:https?:)?//[^"\'\s<>]+\.pdf[^"\'\s<>]*', h, re.I)
            cand += re.findall(r'/storage/[^"\'\s<>]+\.pdf[^"\'\s<>]*', h, re.I)   # modern sci-hub layout
            seen = set()
            for c in cand:
                u = c.split("#")[0]
                if u in seen: continue
                seen.add(u)
                if u.startswith("//"): u = "https:" + u
                elif u.startswith("/"): u = b + u
                elif not u.startswith("http"): u = b + "/" + u
                d = cbytes(u, 90, ["-b", cj, "-e", f"{b}/{doi}"])
                if is_pdf(d): return d, f"{b}/{doi}"
        time.sleep(5)
    return None

# ---------- per-item ----------
def process(p, outdir, email):
    fn = fname(p); fp = os.path.join(outdir, fn)
    # fast skip if name is already specific and file present (no network)
    if not fn.startswith("paper.") and os.path.exists(fp) and open(fp, "rb").read(5) == b"%PDF-":
        return dict(p=p, fn=fn, status="ok", src="exists", doi=p.get("doi") or "", url="")
    doi, pmcid = resolve(p, email)
    if doi:                                   # write resolved DOI back so the filename is specific
        p = {**p, "doi": doi}; fn = fname(p); fp = os.path.join(outdir, fn)
    if doi and not (p.get("title") or "").strip():        # need a title to verify content later
        p = {**p, "title": crossref_title(doi)}
    if os.path.exists(fp) and open(fp, "rb").read(5) == b"%PDF-":
        return dict(p=p, fn=fn, status="ok", src="exists", doi=doi, url="")
    title = p.get("title")
    def accept(data, src, url):
        open(fp, "wb").write(data)
        if verify_ok(fp, title): return dict(p=p, fn=fn, status="ok", src=src, doi=doi, url=url)
        os.remove(fp); return None                        # wrong-content pdf — reject, keep trying
    oa = unpaywall(doi, email) if doi else []
    pmcids = []
    for pid in ([pmcid] if pmcid else []) + pmc_from_urls(oa):
        if pid and pid not in pmcids: pmcids.append(pid)
    for pid in pmcids:                                    # OA via Europe PMC (most reliable; article-keyed)
        r = europepmc(pid)
        if r: open(fp, "wb").write(r[0]); return dict(p=p, fn=fn, status="ok", src="EuropePMC", doi=doi, url=r[1])
    for u in oa:                                          # OA via Unpaywall direct PDF
        d = cbytes(u, 90)
        if is_pdf(d):
            res = accept(d, "OA", u)
            if res: return res
    if doi:                                               # paywalled fallback (verify — Sci-Hub mis-serves!)
        r = scihub(doi)
        if r:
            res = accept(r[0], "Sci-Hub", r[1])
            if res: return res
            return dict(p=p, fn="-", status="FAIL", src="scihub-wrong", doi=doi,
                        url=f"https://doi.org/{doi}")
    return dict(p=p, fn="-", status="FAIL", src="-", doi=doi,
                url=(f"https://doi.org/{doi}" if doi else ""))

# ---------- input parsing ----------
def parse_line(line):
    s = line.strip()
    if not s or s.startswith("#"): return None
    m = re.search(r"10\.\d{4,9}/[^\s\"'<>]+", s)
    if m: return {"doi": m.group(0).rstrip(".,;)")}
    if re.fullmatch(r"PMC\d+", s, re.I): return {"pmcid": s.upper()}
    if re.fullmatch(r"\d{6,9}", s): return {"pmid": s}
    return {"title": s}
def load_input(path):
    raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    raw = raw.strip()
    if raw[:1] in "[{":
        d = json.loads(raw); return d if isinstance(d, list) else [d]
    return [x for x in (parse_line(l) for l in raw.splitlines()) if x]

def write_manifest(res, outdir):
    ok = [r for r in res if r["status"] == "ok"]; fail = [r for r in res if r["status"] != "ok"]
    L = ["# 文献下载清单 manifest", "",
         f"**成功 {len(ok)} / {len(res)}；失败(仅链接) {len(fail)}**",
         "来源：EuropePMC/OA=开放获取，Sci-Hub=镜像，exists=已存在。", "",
         "## ✅ 已下载", "", "| 年 | 标题 | 来源 | 文件 |", "|---|---|---|---|"]
    for r in ok:
        p = r["p"]; L.append(f"| {p.get('year','')} | {(p.get('title') or r['doi'] or '')[:60]} | {r['src']} | {r['fn']} |")
    L += ["", "## ❌ 未获取（付费墙/未收录 → 仅链接）", "", "| 年 | 标题 | 链接 |", "|---|---|---|"]
    for r in fail:
        p = r["p"]; doi = (r.get("doi") or "").strip()
        link = f"https://doi.org/{doi}" if doi and doi != "-" else "（需题名检索）"
        L.append(f"| {p.get('year','')} | {(p.get('title') or '')[:60]} | {link} |")
    open(os.path.join(outdir, "manifest.md"), "w").write("\n".join(L) + "\n")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out", default=".")
    ap.add_argument("--email", default="research@example.com")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    items = load_input(a.input)
    print(f"{len(items)} items -> {a.out}  (workers={a.workers})", flush=True)
    res = [None] * len(items)
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        fut = {ex.submit(process, p, a.out, a.email): i for i, p in enumerate(items)}
        for f in as_completed(fut):
            i = fut[f]
            try: res[i] = f.result()
            except Exception as e: res[i] = dict(p=items[i], fn="-", status="FAIL", src="-", doi="", url="err:"+str(e))
            r = res[i]
            print(f"  {r['status']:4} {r['src']:10} {(r['p'].get('title') or r.get('doi') or '')[:54]}", flush=True)
    json.dump(res, open(os.path.join(a.out, "_results.json"), "w"), ensure_ascii=False, indent=1)
    write_manifest(res, a.out)
    ok = sum(1 for r in res if r["status"] == "ok")
    print(f"\nDONE {ok}/{len(res)} ok. manifest.md + _results.json written to {a.out}")
    print("Failures? -> run the paper-vpn-list skill on _results.json for a VPN one-click list.")

if __name__ == "__main__":
    main()
