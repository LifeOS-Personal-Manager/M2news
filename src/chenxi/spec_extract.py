"""Extract board inputs from the versioned instruction module."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "资讯指令模块_v1.4.1.md"
GROUPS = {
    "A0": ["01"],
    "A1": ["2", "3"],
    "A2": ["5", "4"],
    "B0": ["16"],
    "B1": ["7"],
    "B2": ["12", "13", "11"],
    "B3": ["15", "14"],
    "B4": ["8", "9", "10"],
}
NAMES = {
    "7": "07_慢病防治进展",
    "12": "12_B端企业需求",
    "13": "13_D端医生需求",
    "11": "11_C端患者需求",
    "15": "15_BD业务",
    "14": "14_自媒体运营",
}


def extract(root: Path = ROOT) -> dict[str, dict]:
    """Refresh from the master if present, otherwise use the vendored copy."""
    spec = root / "spec"
    prompts = spec / "prompts"
    prompts.mkdir(parents=True, exist_ok=True)
    (root / "config").mkdir(exist_ok=True)
    master = root.parent / SOURCE
    source = spec / SOURCE
    if master.is_file():
        source.write_bytes(master.read_bytes())
    text = source.read_text(encoding="utf-8-sig")
    start = text.index("## 二、统一规范")
    end = text.index("### 2.5 ", start)
    unified = text[start:end].rstrip() + "\n"
    (spec / "unified.md").write_text(unified, encoding="utf-8", newline="\n")
    table = text[end : text.index("## 三、", end)]
    boards = {}
    for group, ids in GROUPS.items():
        for key in ids:
            row = re.search(rf"(?m)^\| {key} .+\|$", table)[0]
            label, coverage, whitelist, terms = map(str.strip, row[1:-1].split("|"))
            name = label.split(" ", 1)[1]
            section = re.split(rf"(?m)^#### {key} ", text, maxsplit=1)[1]
            prompt = re.search(r"(?ms)^```text\n(.*?)^```", section)[1]
            (prompts / f"{key}.md").write_text(prompt, encoding="utf-8", newline="\n")
            filename = f"{key}_{name.replace(' ', '')}.md"
            if group == "B4":
                filename = "B线/B4_三赛道_{date}.md"
            elif key in NAMES:
                filename = f"B线/{NAMES[key]}_{{date}}.md"
            if key == "01":
                terms = "、".join(
                    line.split("|")[-2].strip()
                    for line in section.split("### A1")[0].splitlines()
                    if line.startswith("| ")
                    and line.count("|") == 5
                    and not line.startswith("| 部分")
                )
            boards[key] = {
                "id": key,
                "name": name,
                "line": group[0],
                "group": group,
                "coverage": coverage,
                "whitelist": whitelist,
                "keywords": [
                    term.strip()
                    for term in re.split("[、；/]", re.sub("[^、；]*：", "", terms))
                    if term.strip() not in ("", "—")
                ],
                "row": row,
                "filename": filename,
            }
    config = json.dumps(boards, ensure_ascii=False, indent=2) + "\n"
    (root / "config/chenxi_boards.json").write_text(
        config, encoding="utf-8", newline="\n"
    )
    return boards


if __name__ == "__main__":
    extract()
