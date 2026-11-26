# Reverse Triage of Prior Research (RTPR)

用在研课题的具体缺口筛选新论文，找出可验证的方法组件、能改变论证的视角和一个主引用位。输入是 YAML 锚点卡和 PDF，输出是可编辑的 Markdown 与结构化 JSON 分诊草稿。

## 30 秒看懂输出

在仓库根目录使用 Python 3.11 或更新版本。

如果之前安装过 `papertriage`，请使用新的虚拟环境安装 `rtpr`，以免两个安装包共用同一个 `triage` 命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\triage demo
.\.venv\Scripts\triage digest --anchor workspace/demo/anchor.yaml --workspace workspace/demo
```

macOS 或 Linux 可将 `.\.venv\Scripts\` 换成 `.venv/bin/`。演示在本地生成 5 份合成 PDF，并使用预设模型返回值。待复核样例故意将原文覆盖率的 82 改为 92，用于检查相似文字是否被误放行。[快速阅读输出样例](examples/README.md)

## 分诊实际论文

```powershell
.\.venv\Scripts\python -m pip install -e ".[models]"
.\.venv\Scripts\triage init --project coastal_monitoring
# 编辑 anchors/coastal_monitoring.yaml 和 config/models.yaml
.\.venv\Scripts\triage run ./workspace/inbox_pdfs --anchor ./anchors/coastal_monitoring.yaml
.\.venv\Scripts\triage digest --anchor ./anchors/coastal_monitoring.yaml --since 2026-11-01
```

`init` 复制可编辑的[合成课题锚点卡](src/papertriage/resources/anchor.yaml)。填入科学问题、可检验假设、数据与指标口径、稿件论证要求，以及 1–3 个最需要补足的缺口。排除规则使用独立编号。已有锚点卡会保留。

`run` 接受单篇 PDF 或一个文件夹，按文件逐篇处理。默认使用 [Ollama 双模型配置](config/models.yaml)，需要启动相应模型服务。可用 `--models` 指定另一个 LiteLLM 路由配置，每个阶段单独设置模型、`response_mode` 和输入字符预算。兼容模式为 `schema`、`json` 和 `prompt`，三种模式均在本地校验返回结构。凭据通过 provider 的环境变量或配置中的 `api_key_env` 读取。使用远程模型时，锚点卡和选取的 PDF 文本会发送到所配端点。[LiteLLM 结构化输出文档](https://docs.litellm.ai/docs/completion/json_mode)

可用 `--prompts DIR` 指定自定义的 `screen.md` 和 `audit.md`。默认提示词见 [初筛](src/papertriage/resources/screen.md)和 [深审](src/papertriage/resources/audit.md)。

## 网页版 ChatGPT 草稿与本地核验

将填好的锚点卡和论文 PDF 附到 ChatGPT 对话，使用[分诊提示词](examples/README.md#网页版-chatgpt-示例)。如工作区支持 Skills，可将提示词保存为 RTPR Skill。网页分析给出分诊草稿及 `quotes.json`，可用同一份 PDF 离线核对原文和页码。[ChatGPT Skills 说明](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)

```powershell
.\.venv\Scripts\triage verify paper.pdf quotes.json
```

`verify` 输出 PDF 的 SHA-256、核验规则版本和每条引文的状态。全部精确命中时返回退出码 0，有任何引文未通过时返回 2，输入或读取失败时返回 1。证据类型、科学推论和分流适用性仍需人工复核。

## 分流与证据

```mermaid
flowchart LR
    A["锚点卡与本地 PDF"] --> S["两级模型初筛"]
    S -->|规则编号有效且引文命中指定页及初筛片段| D["D 归档备查"]
    S -->|其余| T["方法、视角、引用三维深审"]
    T --> V["Schema 校验与逐页回查"]
    V -->|定级引文和主资产通过| R["A / B / C / D 报告草稿"]
    V -->|关键证据不足| P["待复核报告"]
    R --> G["汇总 A/B 候选动作"]
```

| 分流 | 对课题的操作 |
| --- | --- |
| A | 指向锚点卡内的缺口，提出最小方法组件或验证对照 |
| B | 提取立意、局限或冲突，起草引言或讨论改写 |
| C | 指定一个主引用位，提供待复核落句与适用条件 |
| D | 记录排除规则或贡献不匹配的依据 |
| 待复核 | 补查关键引文、指定页或课题缺口编号 |

- 引文限 25 个非汉字词和 40 个汉字。页码按 PDF 文件物理顺序从 1 开始。精确核验要求引文出现在指定页的单个文本块内，并保留数值的负号、小数、阈值比较符或科学记数法。允许空白和常见排版连字归一化。
- `run` 的引文还必须出现在相应模型阶段收到的片段内。指定页有原文但超出模型输入时保留提示。初筛转入深审，深审的主证据则进入待复核。
- 模型标注实测、模拟、二手转引、理论或未知，并给出推论强度。人工复核包括图表细节、量值口径、证据类型、因果强度和引文是否支持所写主张。
- 当前版本提取 PDF 文本与可识别的图表标题。扫描件需要先做 OCR。复杂双栏、图表与公式仍需看原页，报告会列出无可提取文本的页。
- `run` 末行的 `exact_quote_checks` 以本次输出或复用的报告内的引文检查条目为分母。同一引文用于定级和资产时计两条。批次遇到读取或模型错误会继续处理其他文件，并返回非零退出码。
- 通过证据门控且所有引文精确命中的报告可复用。缓存身份包含 PDF 内容、锚点卡、模型配置、提示词和引擎版本。`--refresh` 重新请求模型并写出新报告。改变模型别名背后的版本时也可用该选项。
- `digest` 按当前锚点版本和 PDF 内容汇总最新报告。`--since` 使用运行日期（UTC）。输出包含 A/B 候选动作，可用 `--out` 写到新 Markdown 文件。早于 v0.1.2 的报告保留在原处，在汇总中计入待复核。

## 开发与版本范围

```powershell
.\.venv\Scripts\python -m pip install -e ".[test]"
.\.venv\Scripts\python -m pytest
```

v0.1 提供单机 PDF 分诊、分页引文门控、报告复用和 A/B 行动汇总。后续版本计划加入高保真解析、知识库去重、Zotero 桥接及定期追踪。真实性能验收需要按课题维护的真实 PDF、人工分流基准和固定模型配置。

项目源码使用 [MIT](LICENSE)。PDF 解析依赖的发布许可见 [PyMuPDF 许可说明](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)。
