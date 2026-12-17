# 晨夕简报（云端版）

每天北京时间 06:00（全量）和 19:00（增量）由 GitHub Actions 自动运行：三层采集资讯 → 按《资讯指令模块》规范逐板块生成“每日要闻”和“产业要闻” → 程序校验引用和信源占比 → 渲染成手机网页并存档到本仓库。

完整说明见工作台里的《晨夕简报说明书》（第 10 章：云端版）。本仓库只放程序和规范，原始采集结果不入库。

## 流程

```text
采集  python -m src.chenxi.collect   L1 官网/RSS/开放 API + L2 搜索 API + L3 行业媒体/热榜
生成  python -m src.chenxi.generate  按 spec/ 中的统一规范和板块提示词，只允许引用采集到的条目
校验  src/chenxi/validate.py         删除非采集来源的链接，由程序计算一手/权威占比并写入自检表
渲染  python -m src.chenxi.render    → site/index.html
一键  python -m src.chenxi.run --mode full|evening [--date YYYY-MM-DD]
```

产物：`日报/<日期>/01_每日要闻.md`、`16_产业要闻.md`、`B线/*.md`、`晚间更新.md`、`日报/运行记录.md`、`site/index.html`。

## 配置

| 位置 | 内容 |
|---|---|
| `config/chenxi_sources.json` | 信源清单（层级、类型、板块、等级、是否启用、实测备注） |
| `config/source_levels.json` | 域名 → 信源等级，用于搜索结果定级 |
| `config/chenxi_queries.json` | 各板块补充检索词 |
| `config/chenxi_boards.json`、`spec/` | 由 `python -m src.chenxi.spec_extract` 从规范生成，规范升级后重跑 |

GitHub 仓库设置（Settings → Secrets and variables → Actions）：

| 类型 | 名称 | 说明 |
|---|---|---|
| Secret | `OPENAI_API_KEY` | 大模型 API 密钥（OpenAI 兼容接口，如 DeepSeek） |
| Variable | `OPENAI_BASE_URL`、`OPENAI_MODEL` | 如 `https://api.deepseek.com/v1`、`deepseek-chat` |
| Secret | `TAVILY_API_KEY` / `BRAVE_API_KEY` / `SERPER_API_KEY` / `BOCHA_API_KEY` | 搜索 API，配哪个启用哪个 |
| Variable | `CHENXI_SEARCH_PROVIDERS` | 逗号分隔，如 `bocha,tavily` |
| Variable | `CHENXI_MAX_LLM_CALLS` | 每次运行的大模型调用上限，默认 20 |

可选环境变量：`CHENXI_SEARCH_MAX_CALLS`（默认 60）、`CHENXI_WORKERS`（并发站点数，默认 8）。

## 本地开发

```powershell
uv run --no-project --with-requirements requirements.txt python -m pytest -q
$env:CHENXI_LLM_FAKE = "1"   # 假模型，离线跑通全流程
uv run --no-project --with-requirements requirements.txt python -m src.chenxi.run --mode full --offline-fixture
uv run --no-project --with-requirements requirements.txt python -m src.chenxi.probe   # 联网探测信源
```

## 约定

- 优先 RSS 和官方 API；遵守 robots.txt（4xx 视为允许，5xx 或无法访问视为禁止）；不做登录、验证码或反爬绕过。
- 只引用采集到的条目，绝不编造；没有材料时写“暂无可核实信息”。
- 医疗内容仅供内部参考，不作诊疗建议。
