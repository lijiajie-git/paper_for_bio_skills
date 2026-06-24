#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_vpn_list.py — turn papers that couldn't be auto-downloaded into a
VPN / library one-click list: direct publisher links + suggested filenames,
grouped by publisher, with any free (OA/SSRN/PMC) link flagged.

Dependencies: python3 (stdlib) + curl. No pip packages.

Usage:
  python3 make_vpn_list.py INPUT [--out vpn_list.md] [--email you@example.com]

INPUT may be:
  * _results.json produced by download_papers.py  -> uses the FAILED entries
  * a .json list of {title?, doi?, pmid?, pmcid?, authors?, year?}
  * a .txt/.md file: one DOI / PMID / title per line
"""
import json, re, os, sys, argparse, urllib.parse, subprocess

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
PUB = {  # DOI registrant prefix -> (publisher, platform hint)
 "10.1016":("Elsevier","ScienceDirect"), "10.1021":("ACS","pubs.acs.org"),
 "10.1039":("RSC","pubs.rsc.org"), "10.1002":("Wiley","onlinelibrary.wiley.com"),
 "10.1007":("Springer","link.springer.com"), "10.1093":("OUP","academic.oup.com"),
 "10.1186":("BMC/Springer (常 OA)","biomedcentral"), "10.3390":("MDPI (OA)","mdpi.com"),
 "10.1161":("AHA","ahajournals.org"), "10.1126":("Science","science.org"),
 "10.1073":("PNAS","pnas.org"), "10.1098":("Royal Society","royalsocietypublishing.org"),
 "10.1089":("Mary Ann Liebert","liebertpub.com"), "10.1111":("Wiley","onlinelibrary.wiley.com"),
 "10.1038":("Nature/Springer","nature.com"), "10.1155":("Hindawi/Wiley (常 OA)","hindawi"),
}
def ctext(u, t=30):
    try: return subprocess.run(["curl","-sL","--max-time",str(t),"-A",UA,u],
                               capture_output=True, timeout=t+10).stdout.decode("utf-8","replace")
    except Exception: return ""
def slug(s, n=44):
    s = re.sub(r"[^A-Za-z0-9 ]", " ", s or ""); s = re.sub(r"\s+", "-", s.strip()); return s[:n].strip("-")
def fname(p):
    a = (p.get("authors") or "").split()[0] if p.get("authors") else ""
    a = re.sub(r"[^A-Za-z]", "", a)
    base = "_".join(x for x in [a, str(p.get("year") or ""), slug(p.get("title") or "")] if x)
    return (base or slug((p.get("doi") or "paper").replace("/","-"),60)) + ".pdf"

def idconv(idv, email):
    try:
        d = json.loads(ctext(f"https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?ids={urllib.parse.quote(idv)}&format=json&tool=vpnlist&email={email}"))
        r = d.get("records",[{}])[0]; return r.get("doi"), r.get("pmcid")
    except Exception: return None, None
def crossref_doi(title, email):
    try: items = json.loads(ctext("https://api.crossref.org/works?"+urllib.parse.urlencode({"query.bibliographic":title,"rows":4,"mailto":email})))["message"]["items"]
    except Exception: return None
    qs=set(re.findall(r"[a-z]{4,}",(title or "").lower())); best=None
    for it in items:
        t=(it.get("title") or [""])[0]; ts=set(re.findall(r"[a-z]{4,}",t.lower()))
        ov=len(qs&ts)/max(1,len(qs))
        if best is None or ov>best[0]: best=(ov,it.get("DOI"))
    return best[1] if best and best[0]>=0.45 else None
def crossref_meta(doi):
    try:
        m=json.loads(ctext(f"https://api.crossref.org/works/{doi}"))["message"]
        pii=next((a for a in m.get("alternative-id",[]) if re.fullmatch(r"S\d{4}.*",a)), None)
        return (m.get("container-title") or [""])[0], pii, (m.get("title") or [""])[0]
    except Exception: return "", None, ""
def unpaywall_free(doi, email):
    try: d=json.loads(ctext(f"https://api.unpaywall.org/v2/{urllib.parse.quote(doi)}?email={email}"))
    except Exception: return None
    if not d.get("is_oa"): return None
    loc=d.get("best_oa_location") or {}
    return loc.get("url_for_pdf") or loc.get("url")

def direct_link(doi, pii):
    pref=doi.split("/")[0] if doi else ""
    pub,_=PUB.get(pref,("",""));
    if pref=="10.1016" and pii:
        return f"https://www.sciencedirect.com/science/article/pii/{pii}", pub
    return f"https://doi.org/{doi}", (pub or "—")

def parse_line(s):
    s=s.strip()
    if not s or s.startswith("#"): return None
    m=re.search(r"10\.\d{4,9}/[^\s\"'<>]+", s)
    if m: return {"doi": m.group(0).rstrip(".,;)")}
    if re.fullmatch(r"\d{6,9}", s): return {"pmid": s}
    return {"title": s}
def load(path):
    raw=(sys.stdin.read() if path=="-" else open(path,encoding="utf-8").read()).strip()
    if raw[:1] in "[{":
        d=json.loads(raw)
        if isinstance(d,list) and d and isinstance(d[0],dict) and "status" in d[0]:
            return [r.get("p",r) for r in d if r.get("status")!="ok"]   # downloader _results.json -> failures
        return d if isinstance(d,list) else [d]
    return [x for x in (parse_line(l) for l in raw.splitlines()) if x]

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("input")
    ap.add_argument("--out", default="vpn_list.md"); ap.add_argument("--email", default="research@example.com")
    a=ap.parse_args()
    items=load(a.input)
    rows=[]
    for p in items:
        doi=(p.get("doi") or "").strip()
        if doi in ("","-"): doi=""
        if not doi and p.get("pmid"): doi=idconv(str(p["pmid"]),a.email)[0] or ""
        if not doi and p.get("title"): doi=crossref_doi(p["title"],a.email) or ""
        journal=p.get("journal") or ""; pii=None; title=p.get("title") or ""
        if doi:
            j,pii,t=crossref_meta(doi); journal=journal or j; title=title or t
        link,pub=direct_link(doi,pii) if doi else ("（题名检索）","—")
        free=unpaywall_free(doi,a.email) if doi else None
        rows.append(dict(title=title or doi, journal=journal, year=p.get("year") or "",
                         doi=doi, pub=pub, link=link, free=free, fn=fname({**p,"title":title,"doi":doi})))
    rows.sort(key=lambda r:(r["pub"], -int(bool(r["free"]))))
    L=["# 待下清单（学校 VPN / 图书馆）", "",
       f"共 {len(rows)} 篇。挂 VPN、在对应平台登录后点 **Download PDF**；下好按\"建议文件名\"命名归档。",
       "🔓 = 有免费版（OA/SSRN/PMC），浏览器直接可下，不必 VPN。", "",
       "| 出版商 | 年 | 标题 | 直链 | 建议文件名 |", "|---|---|---|---|---|"]
    for r in rows:
        link = r["link"] + (f"  🔓 free: {r['free']}" if r["free"] else "")
        L.append(f"| {r['pub']} | {r['year']} | {(r['title'] or '')[:55]} | {link} | `{r['fn']}` |")
    # group hint
    from collections import Counter
    cnt=Counter(r["pub"] for r in rows)
    L+=["", "## 按出版商分组（VPN 登录一次批量下）", ""]
    for pub,n in cnt.most_common():
        L.append(f"- **{pub}**: {n} 篇")
    open(a.out,"w").write("\n".join(L)+"\n")
    print(f"wrote {a.out}  ({len(rows)} papers; "+", ".join(f'{k}:{v}' for k,v in cnt.most_common())+")")

if __name__=="__main__":
    main()
