from __future__ import annotations

from pathlib import Path

import pymupdf

from .models import ModelConfig, Routing, Stage, T


CASES = {
    "A": ("Spatial holdout", "We evaluated the classifier on stations excluded from calibration."),
    "B": ("Sampling coverage", "All evaluation stations were selected from accessible shorelines."),
    "C": ("Validation metric", "Balanced accuracy was the mean of sensitivity and specificity."),
    "D": ("Handwriting benchmark", "We studied only the recognition of handwritten digits."),
    "pending": ("Coverage mismatch", "Coverage was 82 percent at sparsely observed stations."),
}


def create_pdfs(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for label, (title, sentence) in CASES.items():
        path = folder / f"{label}.pdf"
        with pymupdf.open() as document:
            document.set_metadata({"title": title, "subject": "Synthetic RTPR example"})
            page = document.new_page()
            page.insert_text((60, 60), title, fontsize=16)
            page.insert_text((60, 105), "Abstract\n" + sentence, fontsize=11)
            content = document.tobytes(no_new_id=True)
        if not path.exists():
            with path.open("xb") as handle:
                handle.write(content)
        paths.append(path)
    return paths


class DemoRouter:
    settings = ModelConfig(model="synthetic-fixture", context_chars=7000)
    config = Routing(screen=settings, audit=settings)

    def ask(self, stage: Stage, prompt: str, payload: dict, schema: type[T]) -> T:
        title = payload["paper"]["title_hint"]
        label, sentence = next(
            (name, quote)
            for name, (label_title, quote) in CASES.items()
            if label_title == title
        )
        evidence = {
            "verbatim_quote": sentence,
            "pdf_page": 1,
            "locator_detail": "Abstract",
            "evidence_type": "observed",
            "inference_strength": "descriptive",
        }
        if stage == "screen":
            screen_data = {
                "decision": "exclude" if label == "D" else "review",
                "rationale": "命中非环境任务排除规则。" if label == "D" else "需对照课题缺口进一步评估。",
                "exclusion_id": "E1" if label == "D" else None,
                "evidence": evidence if label == "D" else None,
                "relevance_grade": {
                    "A": "high", "B": "medium", "C": "medium",
                    "D": "low", "pending": "unknown",
                }[label],
                "matched_vulnerability_ids": {
                    "A": ["V1"], "B": ["V2"], "C": [],
                    "D": [], "pending": [],
                }[label],
                "potential_relations": {
                    "A": ["transferable_method", "direct_gap_evidence"],
                    "B": ["counter_evidence"],
                    "C": ["citation_support"],
                    "D": ["irrelevant"],
                    "pending": ["uncertain"],
                }[label],
                "relevance_rationale": {
                    "A": "涉及未参与校准站点的验证，与 V1 直接相关。",
                    "B": "评估站点选择可能影响空间代表性，与 V2 有关。",
                    "C": "提供当前稿件使用的验证指标定义。",
                    "D": "研究对象为手写数字识别，与当前环境研究无关。",
                    "pending": "摘要信息不足，需要检查全文证据。",
                }[label],
            }
            return schema.model_validate(screen_data)

        if label == "pending":
            evidence["verbatim_quote"] = sentence.replace("82", "92")
            label = "C"

        method = {
            "minimal_unit": "按监测站点留出测试集",
            "target_vulnerability_id": "V1",
            "boundary_fit": "high",
            "gain_source": "evaluation",
            "validation_and_limits": "报告了未参与校准的站点评估，仍需核对空间覆盖和独立站点数量。",
            "ab_test_proposal": "固定数据与模型，比较随机划分和按站点留出的平衡准确率及区间覆盖率。",
            "evidence": evidence,
            "transferability": "adaptable",
            "source_context": "原研究按独立监测站点评估模型在未参与校准地点的表现。",
            "target_context_fit": "目标项目同样具有站点分组，但需要核对空间依赖、站点数量和目标外推尺度。",
            "required_adaptations": [
                "按完整站点分组，而非随机拆分同一站点的观测记录。",
                "根据目标应用范围确定空间留出尺度。",
            ],
            "failure_conditions": [
                "独立站点数量过少，导致评估不稳定。",
                "留出站点不能代表目标应用区域。",
            ],
            "expected_benefit": "更直接地检验模型在未参与校准站点上的泛化表现。",
        }
        perspective = {
            "kind": "limitation",
            "argument": "易到达岸线上的评估结果可能无法代表其余岸线。",
            "action": "在讨论中界定现有评估覆盖的岸线类型，并检查未覆盖岸段。",
            "draft_sentence": "现有岸线评估集中于便于到达的站点，偏远岸段的模型表现仍待检验。",
            "evidence": evidence,
        }
        citation = {
            "role": "method_legitimacy",
            "manuscript_section": "Methods",
            "draft_sentence": "我们用灵敏度与特异度的算术平均值计算平衡准确率。",
            "caveat_check": "该定义适用于当前二分类问题，需核对类别权重和计算实现。",
            "evidence": evidence,
        }
        if title == CASES["pending"][0]:
            citation.update(
                role="comparison_target",
                manuscript_section="Discussion",
                draft_sentence="先核对原文覆盖率，再比较稀疏观测站点。",
                caveat_check="检查覆盖率的分母、空间范围和区间定义。",
            )

        relevance = {
            "A": {
                "relation_types": ["direct_gap_evidence", "transferable_method"],
                "matched_vulnerability_ids": ["V1"],
                "problem_fit": "high",
                "context_fit": "high",
                "method_transferability": "high",
                "evidence_strength": "high",
                "actionability": "high",
                "incremental_value": "high",
                "rationale": "论文报告了未参与校准站点上的评估，可针对 V1 形成可检验的验证改进；目标项目仍需核对站点独立性和空间尺度。",
            },
            "B": {
                "relation_types": ["counter_evidence", "conceptual_framing"],
                "matched_vulnerability_ids": ["V2"],
                "problem_fit": "high",
                "context_fit": "medium",
                "method_transferability": "low",
                "evidence_strength": "medium",
                "actionability": "medium",
                "incremental_value": "high",
                "rationale": "评估站点集中于易到达岸线，提示现有覆盖可能存在选择性；需要结合目标项目的采样框判断偏差方向。",
            },
            "C": {
                "relation_types": ["citation_support"],
                "matched_vulnerability_ids": [],
                "problem_fit": "medium",
                "context_fit": "medium",
                "method_transferability": "low",
                "evidence_strength": "high",
                "actionability": "medium",
                "incremental_value": "medium",
                "rationale": "论文提供了平衡准确率的定义，可支持当前方法部分的指标说明，但不能据此推断模型表现改善。",
            },
        }[label]
        relevance["evidence"] = [evidence]

        return schema.model_validate({
            "title": title,
            "year": None,
            "proposed_tier": label,
            "tier_rationale": {
                "A": "可针对 V1 补充站点外推验证。",
                "B": "评估样本的空间覆盖可能改变结果解释。",
                "C": "可支持当前稿件的指标定义。",
            }[label],
            "decision_evidence": evidence,
            "method_assessment": {
                "grade": "high" if label == "A" else "low",
                "rationale": "对照站点外推验证。",
            },
            "perspective_assessment": {
                "grade": "high" if label == "B" else "low",
                "rationale": "对照岸线覆盖边界。",
            },
            "citation_assessment": {
                "grade": "high" if label == "C" else "low",
                "rationale": "对照结果或指标定义。",
            },
            "method_transfers": [method] if label == "A" else [],
            "perspective": perspective if label == "B" else None,
            "citation_slot": citation if label == "C" else None,
            "relevance": relevance,
        })
