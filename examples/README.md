# RTPR 合成课题分诊示例

[示例锚点卡](../src/papertriage/resources/anchor.yaml)研究沿海栖息地模型在未参与校准的监测站点上的表现。`triage demo` 生成对应 PDF，使用预设模型返回值并运行与正式分诊相同的证据门控。

| 论文 | 课题价值 | 输出动作 |
| --- | --- | --- |
| Spatial holdout | A · 评估样本来自校准阶段留出的站点 | 固定数据与模型，比较随机划分与按站点留出 |
| Sampling coverage | B · 评估站点集中在易到达的岸线 | 在讨论中界定评估覆盖的岸线类型 |
| Validation metric | C · 给出平衡准确率的计算定义 | 在方法中说明灵敏度与特异度如何汇总 |
| Handwriting benchmark | D · 仅研究手写数字识别，命中 E1 | 记录排除规则和 PDF 第 1 页的原文 |
| Coverage mismatch | 待复核 · 模型把原文的 82 改为 92 | 保留相似匹配提示，暂停定级 |

这些数据是软件测试样例。实际报告会附上 PDF 文件哈希、物理页码、引用文本、门控状态及待复核落句。

## 网页版 ChatGPT 示例

附上课题锚点卡和新论文 PDF，发送以下提示词。

> 用 RTPR 分诊这篇论文。以锚点卡中的具体缺口为准，给出 A（方法或补实验）、B（重审论证）、C（精准引用）、D（归档）或待复核。分别提取最小可迁移方法、能改变论证的视角、一个主引用位。方法需说明数据、尺度、变量和适用条件，B/C 类给 1–2 句待复核落稿句。每条关键引文须为原文连续短句，附从 1 开始的 PDF 物理页码。上限为 25 个非汉字词及 40 个汉字。资料不足时标待复核。另生成 `quotes.json`，其 `quotes` 数组依照报告中的引文顺序排列。填写引用原文、页码、定位细节、证据类型和推论强度。无定位细节时用 `null`，不确定的类型用 `unknown`。

用以下结构保存引文。证据类型允许 `observed`、`simulated`、`cited_secondary`、`theoretical` 或 `unknown`。推论强度允许 `causal`、`correlational`、`descriptive` 或 `unknown`。

```json
{
  "quotes": [
    {
      "verbatim_quote": "We evaluated the classifier on stations excluded from calibration.",
      "pdf_page": 1,
      "locator_detail": "Abstract",
      "evidence_type": "observed",
      "inference_strength": "descriptive"
    }
  ]
}
```

此 JSON 可直接用 `triage verify workspace/demo/inbox/A.pdf quotes.json` 核验，前提是已运行 `triage demo` 并将 JSON 保存为 `quotes.json`。
