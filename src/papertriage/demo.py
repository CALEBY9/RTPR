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
            document.set_metadata({"title": title, "subject": "Synthetic PaperTriage example"})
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
        label, sentence = next((name, quote) for name, (label_title, quote) in CASES.items() if label_title == title)
        evidence = {
            "verbatim_quote": sentence,
            "pdf_page": 1,
            "locator_detail": "Abstract",
            "evidence_type": "observed",
            "inference_strength": "descriptive",
        }
        if stage == "screen":
            return schema.model_validate({
                "decision": "exclude" if label == "D" else "review",
                "rationale": "命中非环境任务排除规则。" if label == "D" else "需对照课题缺口进一步评估。",
                "exclusion_id": "E1" if label == "D" else None,
                "evidence": evidence if label == "D" else None,
            })
        if label == "pending":
            evidence["verbatim_quote"] = sentence.replace("82", "92")
            label = "C"
        method = {
            "minimal_unit": "按监测站点留出测试集",
            "target_vulnerability_id": "V1",
            "boundary_fit": "high",
            "gain_source": "evaluation",
            "validation_and_limits": "报告了未参与校准的站点评估，待复核区域覆盖。",
            "ab_test_proposal": "固定数据与模型，比较随机划分和按站点留出的平衡准确率。",
            "evidence": evidence,
        }
        perspective = {
            "kind": "limitation",
            "argument": "易到达岸线上的评估结果可能无法代表其余岸线。",
            "action": "在讨论中界定现有评估覆盖的岸线类型。",
            "draft_sentence": "现有岸线评估集中于便于到达的站点，偏远岸段的模型表现仍待检验。",
            "evidence": evidence,
        }
        citation = {
            "role": "method_legitimacy",
            "manuscript_section": "Methods",
            "draft_sentence": "我们用灵敏度与特异度的算术平均值计算平衡准确率。",
            "caveat_check": "该定义适用于当前二分类问题。",
            "evidence": evidence,
        }
        if title == CASES["pending"][0]:
            citation.update(
                role="comparison_target",
                manuscript_section="Discussion",
                draft_sentence="先核对原文覆盖率，再比较稀疏观测站点。",
                caveat_check="检查覆盖率的分母和区间定义。",
            )
        return schema.model_validate({
            "title": title,
            "year": None,
            "proposed_tier": label,
            "tier_rationale": {"A": "可补充站点外推验证。", "B": "明确了岸线覆盖边界。", "C": "可对照现有指标或结果。"}[label],
            "decision_evidence": evidence,
            "method_assessment": {"grade": "high" if label == "A" else "low", "rationale": "对照站点外推验证。"},
            "perspective_assessment": {"grade": "high" if label == "B" else "low", "rationale": "对照岸线覆盖边界。"},
            "citation_assessment": {"grade": "high" if label == "C" else "low", "rationale": "对照结果或指标定义。"},
            "method_transfers": [method] if label == "A" else [],
            "perspective": perspective if label == "B" else None,
            "citation_slot": citation if label == "C" else None,
        })
