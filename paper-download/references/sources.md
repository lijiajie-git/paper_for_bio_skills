# 下载文献：来源、流程、排坑（reference）

## 决策树（命中即停）
```
有 DOI? ──no──> 有 PMID/PMCID? ──no──> 只有标题? ──> Crossref 题名检索拿 DOI
  │                   │                              （阈值: 词重叠≥0.45，否则放弃，防抓错文）
  │                   └─ NCBI idconv: PMID/PMCID <-> DOI
  ▼
1. 开放获取(OA) 优先（合法、最稳）
   ├─ 有 PMCID → Europe PMC render（最可靠；NCBI 自家 /pdf/ 现在反爬，别直连）
   └─ Unpaywall(DOI) → best_oa_location.url_for_pdf（回退 .url）
2. 付费 → Sci-Hub（仅 DOI；多镜像；见排坑）
3. 仍失败 → 写进 manifest 的"仅链接"，转 VPN 清单（paper-vpn-list 技能）
```

## 关键来源 / API（都不需要 API key，只要带 email）
| 用途 | 端点 | 备注 |
|---|---|---|
| OA 全文 PDF | `https://europepmc.org/articles/{PMCID}?pdf=render` | **OA 首选**，直接返回 PDF |
| OA 备用 | `https://www.ebi.ac.uk/europepmc/webservices/rest/{PMCID}/fullTextPDF` | Europe PMC REST |
| OA 探测 | `https://api.unpaywall.org/v2/{DOI}?email=...` | `is_oa` + 各 OA 位置 |
| ID 互转 | `https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?ids={ID}&format=json&tool=x&email=...` | DOI↔PMID↔PMCID |
| 题名→DOI | `https://api.crossref.org/works?query.bibliographic=...&rows=4&mailto=...` | 用作者/年份/词重叠核验 |
| 付费回退 | `https://sci-hub.st` `.ru` `.wf` `.se` | 见下方排坑 |
| 预印本(免费) | SSRN `papers.ssrn.com/sol3/papers.cfm?abstract_id=...`、bioRxiv、ChemRxiv | 新论文常有免费预印本 |
| 国产组找 PDF | X-MOL `x-mol.com`、ResearchGate | 多有 CAPTCHA，curl 难，浏览器可 |

## Sci-Hub 排坑（实测）
- **只有老论文**：Sci-Hub 自 ~2021 起基本停收新内容。**2022+ 付费文章基本拿不到** → 直接转 VPN。
- **ddos-guard 限流**：并发一高 / 短时请求一多，返回**截断的 ~900 字节页**（不是完整文章页）。
  - 对策：①`--workers` 调到 **3 或更低**；②**先访问镜像首页拿 cookie**，再用同一 cookie jar 取文章页（脚本已内置 priming）；③带 `-b cookiejar -e refererURL` 下 PDF；④失败 `sleep` 后重试，轮换镜像。
  - 被限流时换 IP / 过几小时再试，或直接走 VPN。
- **PDF 链接位置**：现代 Sci-Hub 把 PDF 放在 `/storage/.../xxx.pdf`（相对路径，**不在** src/href 属性里），需专门正则；协议相对 `//...pdf` 也要处理。
- **DOI 必须准**：错 DOI 会从 Sci-Hub 抓到**完全不相干的论文**。题名检索后务必核验（年份/刊名/首页标题）。

## 其它反爬经验
- **NCBI PMC** 直连 `/pmc/articles/PMCxxx/pdf/` 现在返回反爬 HTML（~21KB）→ 用 **Europe PMC** 代替。
- **出版商 PDF**（ahajournals / Wiley pdfdirect / OUP）常 **403 拦 bot** → 优先走 PMC/EuropePMC 的 OA 副本。
- **ScienceDirect** 挡 bot，PII→DOI 直接抓页面取不到 → 用 **Crossref `alternative-id`** 拿 PII。
- 校验：下完必须确认是真 PDF（`%PDF-` 头 + 体积 >30KB），否则是登录页/错误页。

## 本领域（生物材料 / 心脏瓣膜）特别提示
- 核心刊几乎全是 **Elsevier**（Acta Biomater / Biomaterials / IJBM / CEJ / Composites Part B）+ ACS/RSC/Wiley → **付费且新 → Sci-Hub 拿不到 → 必须 VPN**。
- OA 友好的刊：Frontiers、Regen Biomater(OUP)、Mater Today Bio、Adv Sci、Bioactive Materials、JAHA、Collagen & Leather → 走 Europe PMC/Unpaywall 基本都能下。
- 四川大学/华科等国产组的付费文，X-MOL 常有；个别有 SSRN 预印本。
