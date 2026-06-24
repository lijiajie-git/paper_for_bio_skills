# paper_for_bio_skills

两个 **Claude Code / Codex 技能（skill）**，用来批量下载学术文献 PDF，下不到的一键整理成校园 VPN 待下清单。
为生物材料 / 心血管 / 生物瓣膜方向做的，但**任何领域都能用**。

| 技能 | 干什么 |
|---|---|
| **`paper-download`** | 给一堆 DOI / PMID / 标题 / 阅读清单 → 自动走开放获取(Unpaywall + Europe PMC) → Sci-Hub 兜底 → **校验正文** → 写下载清单 |
| **`paper-vpn-list`** | 把下不到的（付费墙）整理成出版商直链清单：Elsevier 给 ScienceDirect 直链、标注 🔓 免费版、配好建议文件名 |

下载流程（命中即停）：
```
DOI解析(给定 / PMID→NCBI / 标题→Crossref)
   → ① Europe PMC (开放获取，最稳)
   → ② Unpaywall (开放获取)
   → ③ Sci-Hub (仅 ≤2021 老论文，cookie预热+多镜像)
   → 校验正文标题(防串文) → 失败的转 VPN 清单
```

---

## 依赖（极少，不用装 pip 包）
- **python3**（只用标准库）
- **curl**
- **pdftotext**（poppler，可选；用来校验下到的 PDF 是不是目标论文）

先查一下依赖齐不齐：
```bash
bash paper-download/scripts/setup_check.sh
```
缺什么它会按 macOS(`brew`) / Ubuntu(`apt`) / Fedora(`dnf`) 给出安装命令。

---

## 用法一：作为 Claude Code 技能（推荐）
把两个技能装进 Claude Code 的技能目录：
```bash
git clone https://github.com/lijiajie-git/paper_for_bio_skills.git
mkdir -p ~/.claude/skills
cp -r paper_for_bio_skills/paper-download paper_for_bio_skills/paper-vpn-list ~/.claude/skills/
```
然后在 Claude Code 里直接说人话就会触发：
- 「把这些文献下载了」+ 贴上 DOI/标题/清单 → 触发 **paper-download**
- 「下不到的整理成 VPN 清单」 → 触发 **paper-vpn-list**

（Codex / Cursor 等没有"技能"机制的，看下面用法二，让你的 AI 直接跑脚本。）

---

## 用法二：直接命令行（任何环境，不依赖 Claude Code）
```bash
# 1) 准备输入 my_list.txt：每行一个 DOI / PMID / 标题（# 开头的行忽略）
#    10.1016/j.actbio.2023.02.002
#    35721165
#    Fucoidan VEGF surface modification decellularized pulmonary heart valve

# 2) 下载（--workers 保持 3，Sci-Hub 并发高会被限流）
python3 paper-download/scripts/download_papers.py my_list.txt --out ./pdfs --email you@example.com --workers 3

# 3) 审计：揪出串文(下错论文)/重复/无文字层
python3 paper-download/scripts/verify_pdfs.py ./pdfs

# 4) 没下到的 → VPN 直链清单
python3 paper-vpn-list/scripts/make_vpn_list.py ./pdfs/_results.json --out ./pdfs/vpn_list.md --email you@example.com
```
输入也支持 `.json`：`[{"title":"...","doi":"...","year":2024,"authors":"Wang"}, ...]`（字段都可选）。

产出：`pdfs/` 里是 `作者_年_标题.pdf`，外加 `manifest.md`（成功+失败）、`_results.json`、`vpn_list.md`。

---

## 给 AI 助手看 · For AI assistants

If you are an AI assistant (Claude Code, Codex, Cursor, Cline, etc.) helping a user download papers, **do this**:

1. **Read the skill first** — open `paper-download/SKILL.md` and `paper-download/references/sources.md` before acting. They encode the working pipeline and every gotcha.
2. **Run the bundled scripts; don't reinvent them.**
   - `python3 paper-download/scripts/download_papers.py INPUT --out DIR --email X --workers 3`
     INPUT = a `.txt` (one DOI/PMID/title per line), a `.json` list, or `-` (stdin).
   - `python3 paper-download/scripts/verify_pdfs.py DIR` — **always run after downloading**; delete `WRONG-CONTENT` files and re-fetch them.
   - `python3 paper-vpn-list/scripts/make_vpn_list.py DIR/_results.json --out vpn_list.md` — for the paywalled failures.
3. **Pipeline (stop on first hit):** resolve DOI (given → PMID via NCBI idconv → Crossref title search) → Open Access (Europe PMC render, then Unpaywall) → Sci-Hub (cookie-primed, ≤2021 only) → **verify the PDF text matches the title**.
4. **Hard-won facts — do NOT relearn these the hard way:**
   - **Sci-Hub silently serves WRONG papers** that still pass a `%PDF`+size check. You MUST content-verify (the script does this with `pdftotext`). Never trust size alone.
   - **Sci-Hub has almost nothing after ~2021.** Recent paywalled papers → they need the user's **institutional VPN/library** → produce a `vpn_list.md` with `paper-vpn-list`.
   - **Keep `--workers` ≤ 3.** Sci-Hub's ddos-guard rate-limits parallel hits and returns truncated ~900-byte pages.
   - **NCBI PMC direct `/pdf/` is bot-blocked** → use **Europe PMC** (`europepmc.org/articles/{PMCID}?pdf=render`).
   - **A correct DOI matters** — a wrong DOI fetches a wrong paper. Verify title/year after resolving.
   - In biomaterials/biomedical fields the core journals are **Elsevier** (Acta Biomater, Biomaterials, IJBM, CEJ, Composites Part B) — paywalled — so most recent papers end up on the VPN list, that's expected.
5. **When the user has a literature review / a `map.md` / a reference list:** extract the papers (title or DOI, one per line) into a `.txt`, confirm scope/count with the user, then run the pipeline.

---

## 输出文件
| 文件 | 内容 |
|---|---|
| `作者_年_标题.pdf` | 下到的论文 |
| `manifest.md` | ✅已下 + ❌仅链接 两张表 |
| `_results.json` | 机读结果（喂给 make_vpn_list） |
| `vpn_list.md` | 付费墙论文的出版商直链 + 🔓免费版 + 建议文件名 |

## 合规说明
工具在合法开放获取拿不到时**才**回退 Sci-Hub。是否使用 Sci-Hub 由使用者自行判断与承担——建议优先用开放获取和所在机构的正版订阅（VPN / 图书馆）。本仓库不托管任何论文 PDF，只是下载流程的脚本。

## License
MIT
