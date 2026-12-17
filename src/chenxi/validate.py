"""Validate citations against the evidence supplied to one board."""

import re
from collections import Counter
from dataclasses import dataclass, field

from .models import LEVELS

CITE = re.compile(r"\[#([^\]\n]+)\]")
URL = re.compile(r"""https?://[^\s<>"'()\[\]【】。，；、！？）]+""", re.I)
CHECK = re.compile(r"(?m)^#{1,6}\s*(?:五[、.]\s*)?自检.*$")


@dataclass
class Audit:
    """Unique cited items and rejected references."""

    cited: dict[str, dict] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    def ratios(self) -> dict[str, float]:
        """Return shares of distinct cited IDs, using zero for empty reports."""
        counts = Counter(i["level"] for i in self.cited.values())
        return {k: counts[k] / max(1, len(self.cited)) for k in LEVELS}

    def quality(self) -> float:
        """Return the combined first-party and authoritative share."""
        shares = self.ratios()
        return shares["一手"] + shares["权威"]


def validate(text: str, items: list[dict]) -> tuple[str, Audit]:
    """Drop unlisted URLs, expand citations and rebuild the numeric self-check."""
    audit = Audit()
    by_id = {i["item_id"]: i for i in items}
    by_url = {i["url"]: i for i in items}

    def check_url(match: re.Match) -> str:
        url = match[0]
        if url in by_url:
            item = by_url[url]
            audit.cited[item["item_id"]] = item
            return url
        audit.removed.append(url)
        return ""

    def cite(match: re.Match) -> str:
        key = match[1]
        if key not in by_id:
            audit.unknown.append(key)
            return "暂无可核实信息"
        item = by_id[key]
        audit.cited[key] = item
        name = item["source_name"].replace("]", "］")
        return f'[{name}]({item["url"]})【{item["level"]}】'

    clean = URL.sub(check_url, text)
    clean = re.sub(r"\[([^\]]*)\]\(\)", r"\1", clean)
    clean = CITE.sub(cite, clean)
    body, *checks = CHECK.split(clean, maxsplit=1)
    check = checks[0] if checks else ""
    coverage = "未填写"
    extra = []
    for line in check.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if "全面性" in line or "覆盖" in line:
            coverage = " / ".join(cells[2:] if len(cells) >= 3 else cells)
        elif len(cells) == 4 and cells[0] in ("及时性", "合规"):
            extra.append(line)
    rates = " / ".join(f"{v:.1%}" for v in audit.ratios().values())
    table = [
        "## 五、自检",
        "",
        "| 维度 | 指标 | 结果 | 说明 |",
        "|---|---|---|---|",
        *extra,
        f"| 准确性 | 一手 / 权威 / 二手 | {rates} | 占比由程序计算 |",
        f"| 准确性 | 一手+权威占比 | {audit.quality():.1%} | 占比由程序计算 |",
        f"| 条目数 | 本板块引用去重 | {len(audit.cited)} | 程序计算 |",
        f"| 全面性 | 覆盖清单完成情况 | {coverage} | 模型自报 |",
    ]
    return body.rstrip() + "\n\n" + "\n".join(table) + "\n", audit
