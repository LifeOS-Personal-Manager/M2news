"""把某一天的资讯 MD 渲染成适合手机阅读的单页 HTML。

用法:
    python render_news.py <日报根目录> <日期 YYYY-MM-DD> <输出 html 路径>

日报目录约定（<日报根目录>/<日期>/）:
    01_每日要闻.md      必需
    16_产业要闻.md      必需
    晚间更新.md          可选，存在时置顶显示
    B线/*.md             可选，折叠在“板块详情”里
"""

from __future__ import annotations

import html
import re
import sys
from datetime import datetime
from pathlib import Path


def _inline(text: str) -> str:
    """转义 HTML 并处理行内 Markdown：链接、加粗、行内代码。

    指向本地 .md 文件的链接只保留文字（网页里打不开本地文件）。
    """
    out = html.escape(text, quote=False)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)

    def link(m: re.Match[str]) -> str:
        label, url = m.group(1), m.group(2)
        if not url.startswith(("http://", "https://")):
            return label
        return f'<a href="{html.escape(url, quote=True)}">{label}</a>'

    out = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    return out


def _cells(line: str) -> list[str]:
    """拆分表格行为单元格列表。"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def md_to_html(md: str, heading_shift: int = 0) -> str:
    """把受限子集的 Markdown 转成 HTML。

    支持：标题、引用、表格、无序/有序列表、代码块、分隔线、段落。
    heading_shift 用于整体降低标题层级，避免和页面主标题冲突。
    """
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        if s.startswith("```"):
            buf = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append("<pre>" + html.escape("\n".join(buf)) + "</pre>")
            continue
        if re.fullmatch(r"-{3,}", s):
            out.append("<hr>")
            i += 1
            continue
        m = re.match(r"(#{1,6})\s+(.*)", s)
        if m:
            level = min(6, len(m.group(1)) + heading_shift)
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            i += 1
            continue
        if s.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(
                "<blockquote>"
                + "<br>".join(_inline(b) for b in buf if b)
                + "</blockquote>"
            )
            continue
        if (
            s.startswith("|")
            and i + 1 < n
            and re.fullmatch(r"\|?[\s:|-]+\|?", lines[i + 1].strip())
        ):
            head = _cells(s)
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_cells(lines[i]))
                i += 1
            th = "".join(f"<th>{_inline(c)}</th>" for c in head)
            body = "".join(
                "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>"
                for r in rows
            )
            cls = "stack" if len(head) > 4 else ""
            out.append(
                f'<div class="scroll"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'
            )
            continue
        if re.match(r"([-*]|\d+\.)\s+", s):
            ordered = bool(re.match(r"\d+\.", s))
            items = []
            while i < n:
                t = lines[i]
                ts = t.strip()
                mm = re.match(r"([-*]|\d+\.)\s+(.*)", ts)
                indented = t.startswith("  ")
                if mm and not indented:
                    items.append(mm.group(2))
                elif ts and items and indented:
                    items[-1] += "\x00" + (mm.group(2) if mm else ts)
                else:
                    break
                i += 1
            tag = "ol" if ordered else "ul"
            lis = []
            for it in items:
                parts = it.split("\x00")
                first = _inline(parts[0])
                rest = "".join(
                    f"<br><span class=sub>{_inline(p)}</span>" for p in parts[1:]
                )
                lis.append(f"<li>{first}{rest}</li>")
            out.append(f"<{tag}>{''.join(lis)}</{tag}>")
            continue
        buf = [s]
        i += 1
        while (
            i < n
            and lines[i].strip()
            and not re.match(r"(#|>|\||```|[-*]\s|\d+\.\s|-{3,})", lines[i].strip())
        ):
            buf.append(lines[i].strip())
            i += 1
        out.append("<p>" + _inline(" ".join(buf)) + "</p>")
    return "\n".join(out)


def _strip_title(md: str) -> tuple[str, str]:
    """取出首个一级标题作为副标题，返回 (标题, 余下内容)。"""
    m = re.search(r"^#\s+(.*)$", md, flags=re.M)
    if not m:
        return "", md
    return m.group(1).strip(), md[: m.start()] + md[m.end() :]


def _split_brief(md: str) -> tuple[str, str]:
    """把“速览 + 今日结论”与其余正文拆开：返回 (摘要部分, 正文部分)。"""
    m = re.search(r"^##\s*三、", md, flags=re.M)
    if not m:
        return md, ""
    return md[: m.start()], md[m.start() :]


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#0e0e0e);--ink:light-dark(#111111,#ededed);--mute:light-dark(#5c5c5c,#a3a3a3);--line:light-dark(#d9d9d9,#2c2c2c);--red:light-dark(#d1001f,#ff4d5e);--soft:light-dark(#f4f4f4,#181818)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:64px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 "Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;overflow-x:clip}
header{border-top:6px solid var(--ink);padding:18px max(16px,4vw) 8px}
header h1{font:800 clamp(32px,8vw,48px)/1.05 "Noto Serif SC","Songti SC",serif;margin:0}
header p{margin:6px 0 0;color:var(--mute);font-size:14px}
nav{position:sticky;top:0;z-index:2;background:var(--bg);display:flex;gap:4px;padding:8px max(16px,4vw);border-bottom:1px solid var(--line)}
nav a{flex:1;text-align:center;padding:11px 8px;font-weight:700;color:var(--mute);text-decoration:none;border-bottom:3px solid transparent;min-height:44px}
nav a[aria-current=page]{color:var(--ink);border-color:var(--red)}
main{padding:0 max(16px,4vw) 48px;max-width:1240px;margin:auto}
section[hidden]{display:none}
.brief{border-left:4px solid var(--red);padding:2px 0 2px 14px;margin:18px 0}
.eve{background:var(--soft);padding:12px 14px;margin:18px 0}
.eve>h2:first-child{margin-top:4px}
h2{font:800 22px/1.25 "Noto Serif SC",serif;margin:28px 0 8px;padding-top:10px;border-top:2px solid var(--ink)}
h3{font-size:18px;margin:22px 0 6px}
h4,h5,h6{font-size:16px;margin:18px 0 6px;color:var(--red)}
p,li{max-width:70ch}
li{margin:4px 0}
.sub{color:var(--mute);font-size:15px}
a{color:var(--red);overflow-wrap:anywhere}
blockquote{margin:12px 0;padding:8px 12px;background:var(--soft);color:var(--mute);font-size:14px}
hr{border:0;border-top:1px solid var(--line);margin:24px 0}
pre,.scroll{overflow-x:auto}
pre{background:var(--soft);padding:10px;font-size:13px}
code{overflow-wrap:anywhere}
table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0}
th,td{border-bottom:1px solid var(--line);padding:7px 6px;text-align:left;vertical-align:top}
th{font-size:13px;color:var(--mute);white-space:nowrap}
details{border-top:1px solid var(--line);padding:6px 0}
summary{cursor:pointer;font-weight:700;padding:10px 0;min-height:44px}
details.full{border:0;padding:0;margin:20px 0}
details.full>summary{list-style:none;text-align:center;background:var(--ink);color:var(--bg);padding:12px;border-radius:6px}
details.full>summary::-webkit-details-marker{display:none}
details.full[open]>summary{background:var(--soft);color:var(--ink)}
details.full[open]>summary::after{content:"（点击收起）";font-weight:400}
footer{color:var(--mute);font-size:13px;padding:24px max(16px,4vw);border-top:1px solid var(--line)}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:10px;border-bottom:1px solid var(--line)}.stack td{display:flow-root;border:0;padding:3px 0;padding-inline-start:5.5em;text-align:start}.stack td::before{content:attr(data-l);float:inline-start;width:5em;margin-inline-start:-5.5em;color:var(--mute);font-size:12px;white-space:normal}.stack td:empty{display:none}}
"""

LABELER = """<script>new MutationObserver(()=>{for(const c of document.querySelectorAll('.stack td:not([data-l])')){let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}).observe(document,{childList:true,subtree:true})</script>"""

TABS = """<script>{const ids=['daily','industry','detail'];const show=()=>{const h=location.hash.slice(1);const cur=ids.includes(h)?h:'daily';for(const id of ids){document.getElementById(id).hidden=id!==cur;const a=document.querySelector('nav a[href="#'+id+'"]');if(a){if(id===cur)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')}}};addEventListener('hashchange',()=>{show();scrollTo(0,0)});show()}</script>"""


def build(day_dir: Path, date: str) -> str:
    """读取一天的 MD 文件并拼成完整 HTML 文档。"""
    daily_md = (day_dir / "01_每日要闻.md").read_text(encoding="utf-8")
    ind_md = (day_dir / "16_产业要闻.md").read_text(encoding="utf-8")
    eve_path = day_dir / "晚间更新.md"
    b_dir = day_dir / "B线"

    def section(md: str) -> str:
        _, body = _strip_title(md)
        brief, rest = _split_brief(body)
        head = f'<div class="brief">{md_to_html(brief)}</div>'
        if not rest.strip():
            return head
        # 详版（三、详版 → 待跟踪 → 自检）默认折叠，点击后整段展开
        return (
            f'{head}<details class="full"><summary>展开详版（含待跟踪、自检）</summary>'
            f"{md_to_html(rest)}</details>"
        )

    eve_html = ""
    if eve_path.exists():
        _, eve_body = _strip_title(eve_path.read_text(encoding="utf-8"))
        eve_html = f'<div class="eve"><h2>晚间更新</h2>{md_to_html(eve_body, 1)}</div>'

    details = []
    if b_dir.exists():
        for f in sorted(b_dir.glob("*.md")):
            title, body = _strip_title(f.read_text(encoding="utf-8"))
            short = (title or f.stem).split("｜")[0].strip()
            details.append(
                f"<details><summary>{html.escape(short)}</summary>{md_to_html(body, 1)}</details>"
            )
    detail_html = "".join(details) or "<p>今天没有板块详情。</p>"

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>晨夕简报</title>
<meta name="claude:search" content="晨夕简报：每天早晚两次更新的中文资讯简报，分每日要闻和产业要闻两个标签页。每页先给速览和今日结论，再给按栏目分节的详版表格，手机上表格会变成卡片。类似报纸头版或晨报、晚报。">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;700&family=Noto+Serif+SC:wght@800&display=swap" rel="stylesheet">
<style>{CSS}</style>{LABELER}</head><body>
<header><h1>晨夕简报｜{html.escape(date)}</h1><p>更新于 {stamp}｜每日 06:00 全量、19:00 增量｜仅供内部参考，不作诊疗建议</p></header>
<nav><a href="#daily">每日要闻</a><a href="#industry">产业要闻</a><a href="#detail">板块详情</a></nav>
<main>
{eve_html}
<section id="daily">{section(daily_md)}</section>
<section id="industry" hidden>{section(ind_md)}</section>
<section id="detail" hidden><h2>B 线各板块</h2>{detail_html}</section>
</main>
<footer>信源等级：【一手】官方机构、期刊、公司公告原文；【权威】权威媒体原文；【二手·待核实】转载或聚合。由晨夕简报（chenxi-brief）自动生成。</footer>
{TABS}
</body></html>"""


def main(argv: list[str]) -> int:
    """命令行入口。"""
    if len(argv) != 4:
        print(__doc__)
        return 2
    root, date, out = Path(argv[1]), argv[2], Path(argv[3])
    day_dir = root / date
    for need in ("01_每日要闻.md", "16_产业要闻.md"):
        if not (day_dir / need).exists():
            print(f"缺少文件: {day_dir / need}", file=sys.stderr)
            return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(day_dir, date), encoding="utf-8")
    print(f"已生成: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
