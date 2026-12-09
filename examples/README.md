# RTPR 合成课题示例

[示例 Anchor Card](../src/papertriage/resources/anchor.yaml)研究沿海栖息地模型在未参与校准的监测站点上的表现。`triage demo` 生成 5 篇合成 PDF，并使用预设模型响应测试项目相关性、经验迁移、证据门控和 A/B/C/D 分流。

| 论文 | 关系判断 | 建议 |
| --- | --- | --- |
| Spatial holdout | 可迁移验证方法，直接对应 V1 | A：比较随机划分与完整站点留出 |
| Sampling coverage | 反面证据，提示 V2 的空间代表性问题 | B：重新界定评估覆盖范围 |
| Validation metric | 支持当前稿件的指标定义 | C：作为方法部分的主引用候选 |
| Handwriting benchmark | 明确命中 E1 排除规则 | D：记录排除依据 |
| Coverage mismatch | 关键数字被模型改写，证据未通过 | Pending：人工核对原文 |

以上全部为软件测试样例，不是真实论文的科学结论。

## 网页版 ChatGPT 分析示例

附上项目 Anchor Card 和新论文 PDF，使用以下提示词：

> 请按照 RTPR 的项目驱动文献分诊逻辑分析这篇论文。先判断论文与 Anchor Card 的实质关系，不能只依据关键词相似度。明确列出对应的项目缺口 ID，并分别评价问题匹配、研究情境匹配、方法可迁移性、证据强度、可执行性和增量价值。
>
> 对值得借鉴的方法，提炼最小可复现组件，说明原研究情境、目标项目匹配情况、迁移类型、必要调整、失效条件、预期收益和最小验证实验。区分原论文实际发现与对当前项目的建议。
>
> 同时检查可能改变当前论证的视角、局限或反面证据。最多推荐一个主引用位，并说明该引用实际支持的具体论点和适用条件。
>
> 最后给出 A/B/C/D 或 Pending。A 必须对应明确的项目缺口并有可执行验证方案；B 必须能改变或限定论证；C 必须支持具体论点；D 必须有明确范围不匹配依据。证据不足时使用 Pending。每条关键判断都要提供原文连续引文和 PDF 物理页码，不得虚构方法细节、结果或迁移收益。

如需本地核验网页分析输出，将引文按顺序保存为 `quotes.json`，结构如下：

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

运行：

```powershell
triage verify paper.pdf quotes.json
```

本地精确匹配确认引文位置，不替代科学解释、迁移边界和项目行动的人工审查。
