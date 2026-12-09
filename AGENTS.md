# RTPR 工作约定

## Research workflow
- 使用 `triage init` 创建锚点卡，先检查已有卡片与资料版本。只在项目范围已明确时运行分诊。
- `triage run` 接受单篇 PDF 或目录。用 `triage demo` 在本地复验原有分流。选用远程模型时，先核对端点和输入资料的使用权限。
- 用 `triage verify` 为网页分诊草稿回查原文。修改报告正文时保留机器生成的 JSON、原始 PDF 和核验规则版本。
- `triage inspect` 用于检查统一文档模型；`triage validate` 用于验证 ExtractionBundle、领域 Profile 和字段证据。
- 引文回查失败时，先读原 PDF 指定页并检查抽取顺序。若需重新请求模型，使用 `--refresh` 生成新报告。

## Data integrity
- 不得把 `not_reported`、`unreadable`、`not_applicable`、`ambiguous` 和 `conflicting` 合并为一个空值。
- 不得覆盖模型原始输出；人工修订必须保留为独立版本和审核记录。
- 字段值必须关联原文 EvidenceSpan。精确字符串命中仅证明文本定位，不代表语义主张已经成立。
- 单位不一致应显式报告。没有经过定义和测试的转换规则时，不得自动换算。
- Parser Adapter 必须输出稳定的 DocumentModel，并保留物理页码、块 ID 和可用坐标。
- 变更 Schema、证据门控、缓存指纹或旧 triage 行为时，必须增加回归测试。

## Engineering
- 先在 feature branch 开发，禁止直接向 main 推送未经测试的重构。
- 发布前运行 Pytest、Ruff，并检查 README、Profile 和 Schema 文档。
- 原始 PDF、真实课题卡、报告和凭据保留在本地工作区，不提交到 Git。
- 模型标签、分流及落稿句都属于待复核草稿。提交到知识库前要核对原页、适用边界及论证含义。
