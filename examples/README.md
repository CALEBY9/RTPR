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
