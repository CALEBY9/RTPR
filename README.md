# Reverse Triage of Prior Research (RTPR)

RTPR 是一个**在研项目驱动的文献分诊与科研经验迁移工具**。研究者提供当前项目的 Anchor Card 和新论文 PDF，RTPR 判断论文与项目的实质关系，提炼值得借鉴的研究经验，评估迁移条件，并提出可以验证的项目改进建议。

RTPR 的核心问题是：**这篇新论文能为当前项目带来什么增量价值？为什么值得借鉴？需要满足什么条件？下一步可以做什么？**

当前版本不包含自动文献发现、期刊监控或通用批量科研数据提取。论文由研究者提供，系统专注于项目相关性、经验提炼、迁移评估和证据核验。

## 30 秒快速开始

使用 Python 3.11 或更新版本。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\triage demo
.\.venv\Scripts\triage digest --anchor workspace/demo/anchor.yaml --workspace workspace/demo
```

macOS 或 Linux 可将 `.\.venv\Scripts\` 换成 `.venv/bin/`。演示会生成 5 篇合成论文，并使用预设模型响应，不会调用外部 LLM。

## 分析真实论文

安装模型依赖：

```powershell
.\.venv\Scripts\python -m pip install -e ".[models]"
```

创建项目锚点：

```powershell
.\.venv\Scripts\triage init --project marine_systems
```

编辑 `anchors/marine_systems.yaml` 和 `config/models.yaml`，然后运行：

```powershell
.\.venv\Scripts\triage run ./papers --anchor ./anchors/marine_systems.yaml
.\.venv\Scripts\triage digest --anchor ./anchors/marine_systems.yaml
```

`run` 接受单篇 PDF 或一个文件夹中的 PDF。默认使用 [Ollama 双模型配置](config/models.yaml)，需要启动对应模型服务。可用 `--models` 指定 LiteLLM 路由配置。使用远程模型时，Anchor Card 和选取的 PDF 文本会发送到所配置的端点；请先核对数据使用权限。

## 核心工作流

```mermaid
flowchart TD
    A["Anchor Card：在研项目、缺口、待决策事项"] --> B["提供新论文 PDF"]
    B --> C["Screen：初步相关性与明确排除规则"]
    C -->|明确命中排除规则且原文核验通过| D["D：归档备查"]
    C -->|其他情况| E["Audit：项目相关性深审"]
    E --> F["科研经验提炼"]
    F --> G["迁移条件与适用边界评估"]
    G --> H["Evidence：原文与页码核验"]
    H -->|证据和项目匹配通过| I["A / B / C 建议"]
    H -->|证据或迁移判断不足| J["Pending：人工复核"]
    I --> K["研究者决定采纳、调整、验证或拒绝"]
```

### 1. Anchor Card：让系统理解当前项目

`init` 创建可编辑的[项目锚点示例](src/papertriage/resources/anchor.yaml)。核心内容包括：

- `core_research_question`：当前项目的科学问题。
- `hypothesis`：研究假设。
- `current_pipeline`：数据粒度、目标变量、核心方法、评价指标和约束。
- `top_vulnerabilities`：1 至 3 个最需要解决的研究缺口，使用稳定 ID。
- `open_decisions`：当前尚未决定的方法、验证设计或论证问题。
- `project_stage`：项目所处阶段。
- `transfer_context`：判断经验迁移时必须考虑的研究对象、尺度、数据和资源条件。
- `exclusion_rules`：有明确依据的排除规则。

Anchor Card 应描述当前真实项目。不要把宽泛的学科关键词当成研究缺口。

### 2. 项目相关性识别

RTPR 不以关键词相似度直接决定论文价值。深度审查会判断论文与项目之间的关系：

| 关系 | 含义 |
| --- | --- |
| direct_gap_evidence | 直接回应一个已定义的项目缺口 |
| transferable_method | 提供可能迁移的方法或验证设计 |
| counter_evidence | 挑战项目假设或现有解释 |
| conceptual_framing | 提供有用的理论、机制或研究视角 |
| citation_support | 支持当前手稿中的具体论点或方法 |
| contextual_background | 提供背景信息，但不直接改变项目 |
| irrelevant | 与当前项目没有实质关联 |
| uncertain | 现有证据不足以判断 |

同时评价六个维度：问题匹配、研究情境匹配、方法可迁移性、证据强度、可执行性和增量价值。每个判断都应给出理由和原文证据。

### 3. 科研经验提炼与迁移评估

方法经验需要明确回答：

1. 原论文试图解决什么问题，采用了什么具体方法组件？
2. 原论文的数据、对象、空间和时间尺度是什么？
3. 它对应当前项目的哪个具体缺口？
4. 为什么可能改善当前项目？
5. 需要做哪些调整？什么条件下会失效？
6. 如何设计一个最小对照或验证实验？

迁移类型包括：

- `direct`：目标项目条件与原研究接近，可以直接借鉴。
- `adaptable`：经过明确调整后可以借鉴。
- `mechanism_only`：具体方法不适用，但底层机制或设计原则值得借鉴。
- `non_transferable`：关键条件差异过大，不建议迁移。
- `unknown`：证据不足。

模型不能因为某个方法新颖或在原论文中有效，就自动认定它适合当前项目。

### 4. A/B/C/D 分流

| 分流 | 对项目的意义 | 主要产出 |
| --- | --- | --- |
| A | 有方法或验证经验可以改善明确的项目缺口 | 迁移条件、必要调整、失效条件和最小验证方案 |
| B | 新视角、局限或冲突证据可能改变研究解释 | 论证调整和讨论建议 |
| C | 论文支持当前手稿中的具体论点 | 一个主引用位、待复核落句和适用条件 |
| D | 有具体依据表明研究范围或贡献不匹配 | 排除规则和原文证据 |
| Pending | 证据、相关性或迁移条件不足 | 待人工复核事项 |

A 类必须对应 Anchor Card 中真实存在的缺口，且方法有可行的迁移路径和最小验证方案。B 类必须能改变或限定当前论证。C 类必须支持具体论点，不能仅凭主题相似推荐引用。

### 5. 证据核验

RTPR 保留文档解析与证据门控能力：

- PDF SHA-256、物理页码和解析器版本。
- 文本块 ID、阅读顺序和 bbox 坐标。
- 可识别表格的行列与单元格定位。
- 原文引文与模型实际接收片段核验。
- 数值、负号、小数、单位和比较符号的保留。

查看 PDF 解析结构：

```powershell
.\.venv\Scripts\triage inspect paper.pdf --out document.json
```

核验网页分析草稿中的引文：

```powershell
.\.venv\Scripts\triage verify paper.pdf quotes.json
```

指定页的精确文本命中，只能证明引用文字存在于该位置。它不能单独证明模型对研究结果的解释正确，也不能证明该经验适用于当前项目。研究者仍需检查图表、方法假设、证据类型、因果强度和迁移边界。

扫描 PDF 需要先做 OCR。复杂双栏、公式、图件和难以恢复的表格仍需检查原始页面。

### 6. 报告与行动汇总

单篇报告输出 Markdown 和 JSON，包含项目相关性、方法经验、迁移判断、视角、引用位、证据核验和待复核事项。

`digest` 汇总当前 Anchor Card 下最新的 A/B 候选行动：

```powershell
.\.venv\Scripts\triage digest --anchor ./anchors/marine_systems.yaml --workspace ./workspace --out ./workspace/project_actions.md
```

Digest 是候选行动清单，研究者需要决定采纳、调整、开展验证或拒绝。人工决策不应覆盖原始模型输出。

## 文档解析架构

v0.2 的 `DocumentModel` 和 Parser Adapter 为证据定位服务。当前内置 PyMuPDF 适配器，保留页面、文本块、坐标、表格单元格、图注和页面解析质量信息。

Parser Registry 为未来替换或扩展解析后端提供接口。当前版本不内置 MinerU、GROBID、Docling 或 OCR 服务。应先通过真实论文样本比较解析质量，再决定是否增加额外依赖。

## 开发与测试

```powershell
.\.venv\Scripts\python -m pip install -e ".[test,dev]"
.\.venv\Scripts\ruff check src/papertriage tests
.\.venv\Scripts\python -m pytest
```

架构说明见 [ARCHITECTURE](docs/ARCHITECTURE.md)，经验卡与迁移规则见 [RESEARCH_EXPERIENCE](docs/RESEARCH_EXPERIENCE.md)，证据边界见 [EVIDENCE_POLICY](docs/EVIDENCE_POLICY.md)。

## 当前版本范围

v0.2 聚焦项目驱动的文献分诊、相关性识别、科研经验提炼、迁移评估和证据定位。当前不包含自动文献发现、期刊监控、自动抓取或通用批量数据提取。后续功能必须证明能提升项目相关性判断或经验迁移质量，才应进入核心工作流。

项目源码使用 [MIT](LICENSE)。PDF 解析依赖的许可见 [PyMuPDF 许可说明](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)。
