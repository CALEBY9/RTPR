const form = document.getElementById("analysis-form");
const targetInput = document.getElementById("target-pdf");
const anchorInput = document.getElementById("anchor-file");
const localInput = document.getElementById("local-files");
const folderInput = document.getElementById("folder-files");
const submitButton = document.getElementById("submit-button");
const formStatus = document.getElementById("form-status");
const errorPanel = document.getElementById("error-panel");
const resultPanel = document.getElementById("result-panel");
let latestMarkdown = "";
let latestAnchor = null;

const byId = (id) => document.getElementById(id);

function setText(element, value) {
  element.textContent = value == null ? "" : String(value);
}

function clearChildren(element) {
  while (element.firstChild) element.removeChild(element.firstChild);
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function renderFileNames() {
  const target = targetInput.files[0];
  setText(byId("target-file-name"), target ? target.name : "尚未选择论文");
  const anchor = anchorInput.files[0];
  setText(byId("anchor-file-name"), anchor ? anchor.name : "未提供 Anchor Card");
  const files = [...localInput.files, ...folderInput.files];
  const unique = new Map();
  for (const file of files) unique.set(file.name + ":" + file.size, file);
  setText(
    byId("local-file-list"),
    unique.size ? [...unique.values()].map(file => file.name).join("、") : "尚未选择本地材料"
  );
}

targetInput.addEventListener("change", renderFileNames);
anchorInput.addEventListener("change", renderFileNames);
localInput.addEventListener("change", renderFileNames);
folderInput.addEventListener("change", renderFileNames);

function showError(error, statusCode) {
  resultPanel.classList.add("hidden");
  errorPanel.classList.remove("hidden");
  setText(byId("error-title"), "分析未能完成" + (statusCode ? " · HTTP " + statusCode : ""));
  setText(byId("error-message"), error?.message || "发生未知错误。");
  setText(byId("error-code"), error?.code || "");
}

function hideError() {
  errorPanel.classList.add("hidden");
}

function renderDimension(elementId, title, dimension) {
  const element = byId(elementId);
  clearChildren(element);
  element.appendChild(node("h3", "", title));
  element.appendChild(node("span", "dimension-status", dimension.status));
  element.appendChild(node("h4", "", "论文中的内容"));
  element.appendChild(node("p", "", dimension.paper_summary));
  element.appendChild(node("h4", "", "本地研究现状"));
  element.appendChild(node("p", "", dimension.project_summary));
  element.appendChild(node("h4", "", "差异与项目意义"));
  element.appendChild(node("p", "", dimension.difference));
  element.appendChild(node("p", "implication", dimension.project_implication));
  for (const evidence of dimension.paper_evidence || []) {
    const item = node("div", "evidence-item");
    item.appendChild(node("p", "evidence-quote", "“" + evidence.verbatim_quote + "”"));
    item.appendChild(node("small", "evidence-source", "论文 PDF 第 " + evidence.pdf_page + " 页 · " + (evidence.locator_detail || evidence.evidence_type)));
    element.appendChild(item);
  }
  for (const evidence of dimension.local_evidence || []) {
    const item = node("div", "evidence-item");
    item.appendChild(node("p", "evidence-quote", "“" + evidence.quote + "”"));
    item.appendChild(node("small", "evidence-source", evidence.source_name + " · " + evidence.locator));
    element.appendChild(item);
  }
}

function renderInsight(insight, index) {
  const card = node("article", "insight-card");
  const heading = node("div", "insight-heading");
  heading.appendChild(node("h4", "", (index + 1) + ". " + insight.title));
  heading.appendChild(node("span", "priority priority-" + insight.priority, insight.priority + " · " + insight.transferability));
  card.appendChild(heading);
  card.appendChild(node("p", "insight-value", insight.relevance_to_project));
  card.appendChild(node("p", "", "论文贡献：" + insight.paper_contribution));
  card.appendChild(node("p", "", "对应缺口/决策：" + insight.target_gap_or_decision));
  card.appendChild(node("p", "", "Anchor Card 编号：缺口 " + (insight.target_gap_ids || []).join("、") + "；开放决策 " + (insight.target_decision_ids || []).join("、")));
  card.appendChild(node("p", "", "预期价值：" + insight.expected_project_value));

  const groups = [
    ["适用条件", insight.applicability_conditions],
    ["局限与失效条件", insight.limitations_and_failure_conditions],
    ["落地步骤", insight.implementation_steps],
  ];
  for (const [title, values] of groups) {
    card.appendChild(node("h5", "", title));
    const list = node("ul", "");
    for (const value of values || []) list.appendChild(node("li", "", value));
    card.appendChild(list);
  }
  card.appendChild(node("p", "", "最小验证：" + insight.minimum_validation));
  card.appendChild(node("p", "success-criteria", "成功判据：" + insight.success_criteria));
  for (const evidence of insight.paper_evidence || []) {
    const item = node("div", "evidence-item");
    item.appendChild(node("p", "evidence-quote", "“" + evidence.verbatim_quote + "”"));
    item.appendChild(node("small", "evidence-source", "论文 PDF 第 " + evidence.pdf_page + " 页"));
    card.appendChild(item);
  }
  for (const evidence of insight.local_evidence || []) {
    const item = node("div", "evidence-item");
    item.appendChild(node("p", "evidence-quote", "“" + evidence.quote + "”"));
    item.appendChild(node("small", "evidence-source", evidence.source_name + " · " + evidence.locator));
    card.appendChild(item);
  }
  return card;
}

function renderResult(data) {
  resultPanel.classList.remove("hidden");
  hideError();
  const target = data.instruction.analysis_target;
  setText(byId("result-title"), target);
  setText(byId("result-subtitle"), data.instruction.repository + " · " + data.repository.default_branch + " · " + data.repository.commit_sha.slice(0, 12));

  const status = byId("result-status");
  clearChildren(status);
  status.appendChild(node("span", "status-pill " + (data.status === "completed" ? "good" : "warning"),
    data.status === "completed" ? "证据核验通过" : "部分内容需要人工复核"));
  if (!data.anchor_confirmed) {
    status.appendChild(node("span", "status-pill warning", "Anchor Card 草稿待确认"));
  }
  if (data.triage.target_pdf_identity !== "matched") {
    status.appendChild(node("span", "status-pill warning", "目标 PDF 身份待核对"));
  }

  const repo = byId("repo-card");
  clearChildren(repo);
  repo.appendChild(node("h3", "", "调用的 RTPR 项目功能"));
  repo.appendChild(node("p", "", data.repository.full_name + " · 远程版本 " + data.repository.remote_version));
  repo.appendChild(node("p", "", "本地执行版本：" + data.repository.local_runtime_version + "。运行方式：" + data.repository.execution_mode));
  const capabilities = node("div", "capability-list");
  for (const item of data.repository.capabilities) capabilities.appendChild(node("span", "capability", item));
  repo.appendChild(capabilities);

  const triage = byId("triage-card");
  clearChildren(triage);
  triage.appendChild(node("h3", "", "RTPR 文献分诊"));
  triage.appendChild(node("strong", "tier-value", data.triage.tier));
  triage.appendChild(node("p", "", "PDF 标题：" + (data.triage.source_title || "未知")));
  triage.appendChild(node("p", "", "分析对象核对：" + data.triage.target_pdf_identity));
  triage.appendChild(node("p", "", data.triage.rationale || ""));
  for (const note of data.triage.notes || []) triage.appendChild(node("p", "hint", note));

  latestAnchor = data.anchor;
  const anchorCard = byId("anchor-card");
  clearChildren(anchorCard);
  anchorCard.appendChild(node("h3", "", "本地研究 Anchor Card"));
  anchorCard.appendChild(node("span", "dimension-status", data.anchor_confirmed ? "研究者提供" : "自动生成草稿，待确认"));
  anchorCard.appendChild(node("h4", "", "核心科学问题"));
  anchorCard.appendChild(node("p", "", data.anchor.core_research_question));
  anchorCard.appendChild(node("h4", "", "当前研究流程"));
  anchorCard.appendChild(node("p", "", [
    data.anchor.current_pipeline.data_granularity,
    data.anchor.current_pipeline.target_variable,
    data.anchor.current_pipeline.core_method,
    (data.anchor.current_pipeline.key_metrics || []).join("、"),
  ].join(" · ")));
  anchorCard.appendChild(node("h4", "", "主要研究缺口"));
  const gapList = node("ul", "");
  for (const gap of data.anchor.top_vulnerabilities || []) {
    gapList.appendChild(node("li", "", gap.id + " · " + gap.description));
  }
  anchorCard.appendChild(gapList);
  anchorCard.appendChild(node("h4", "", "开放决策"));
  const decisionList = node("ul", "");
  for (const decision of data.anchor.open_decisions || []) {
    decisionList.appendChild(node("li", "", decision.id + " · " + decision.description));
  }
  if (!(data.anchor.open_decisions || []).length) {
    decisionList.appendChild(node("li", "", "当前 Anchor Card 未记录开放决策。"));
  }
  anchorCard.appendChild(decisionList);

  const comparison = data.comparison;
  renderDimension("innovation-card", "创新性与研究贡献", comparison.innovation);
  renderDimension("data-card", "数据与研究材料", comparison.data);
  renderDimension("methods-card", "研究方法与验证", comparison.methods);

  const insights = byId("insights-list");
  clearChildren(insights);
  if (!comparison.borrowable_insights.length) {
    insights.appendChild(node("p", "empty-state", "当前没有同时通过论文和本地研究证据核验的可借鉴经验。"));
  } else {
    comparison.borrowable_insights.forEach((item, index) => insights.appendChild(renderInsight(item, index)));
  }

  const evidence = byId("evidence-card");
  clearChildren(evidence);
  const check = data.evidence_validation;
  evidence.appendChild(node("p", "", "证据定位：" + check.status + " · 通过 " + check.passed + "/" + check.total + " · 未通过 " + check.failed));
  const targetValidation = data.target_validation;
  if (targetValidation) evidence.appendChild(node("p", "", "缺口/决策编号核验：" + targetValidation.status + " · 有效缺口 " + targetValidation.valid_gap_ids.join("、") + " · 有效决策 " + targetValidation.valid_decision_ids.join("、")));
  const coverage = data.local_material_coverage;
  if (coverage) {
    evidence.appendChild(node(
      "p",
      "",
      "本地材料上下文：" + coverage.included_chars + "/" + coverage.available_chars
      + " 字符" + ((coverage.context_truncated || coverage.source_extraction_truncated) ? " · 存在截断，未出现的内容不能视为不存在" : " · 已完整纳入可解析片段")
    ));
  }
  if (check.failures?.length) {
    const list = node("ul", "");
    for (const failure of check.failures) {
      list.appendChild(node("li", "", failure.path + "：" + failure.source + " / " + failure.status));
    }
    evidence.appendChild(list);
  }

  const unknowns = byId("uncertainty-list");
  clearChildren(unknowns);
  const allUnknowns = [...(comparison.uncertainties || []), ...(data.warnings || [])];
  for (const item of allUnknowns) unknowns.appendChild(node("li", "", item));
  if (!allUnknowns.length) unknowns.appendChild(node("li", "", "暂无额外不确定性说明。"));

  latestMarkdown = data.markdown || "";
  setText(byId("markdown-report"), latestMarkdown);
  resultPanel.scrollIntoView({behavior: "smooth", block: "start"});
}

async function loadServerFiles() {
  const section = byId("server-files-section");
  const list = byId("server-file-list");
  try {
    const response = await fetch("/api/local-files");
    if (!response.ok) {
      section.classList.add("hidden");
      return;
    }
    const data = await response.json();
    clearChildren(list);
    for (const file of data.files || []) {
      const label = node("label", "server-file");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = file.path;
      label.appendChild(checkbox);
      label.appendChild(node("span", "", file.path));
      list.appendChild(label);
    }
    section.classList.toggle("hidden", !(data.files || []).length);
  } catch {
    section.classList.add("hidden");
  }
}

byId("refresh-local-files").addEventListener("click", loadServerFiles);
loadServerFiles();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideError();
  resultPanel.classList.add("hidden");

  const target = targetInput.files[0];
  if (!target) return showError({code: "target_pdf_missing", message: "请先选择待分析论文 PDF。"});
  const uploaded = [...localInput.files, ...folderInput.files];
  const unique = new Map();
  for (const file of uploaded) unique.set(file.name + ":" + file.size, file);
  const localFiles = [...unique.values()];
  const selectedPaths = [...document.querySelectorAll("#server-file-list input:checked")].map(item => item.value);
  if (!localFiles.length && !selectedPaths.length && !anchorInput.files[0]) {
    return showError({code: "local_research_unavailable", message: "请至少上传一份本地研究材料或选择已配置研究目录中的文件。"});
  }

  const formData = new FormData();
  formData.append("instruction", byId("instruction").value);
  formData.append("target_pdf", target, target.name);
  for (const file of localFiles) formData.append("local_files", file, file.webkitRelativePath || file.name);
  if (anchorInput.files[0]) formData.append("anchor_file", anchorInput.files[0], anchorInput.files[0].name);
  formData.append("local_paths", JSON.stringify(selectedPaths));

  submitButton.disabled = true;
  formStatus.textContent = "正在解析指令、核验 GitHub 项目、读取材料并运行 RTPR……";
  submitButton.textContent = "分析中…";
  try {
    const response = await fetch("/api/analyze", {method: "POST", body: formData});
    const data = await response.json();
    if (!response.ok) {
      showError(data.error || {code: "analysis_failed", message: "分析请求失败。"}, response.status);
    } else {
      renderResult(data);
      formStatus.textContent = "分析完成";
    }
  } catch (error) {
    showError({code: "network_error", message: "无法连接本地 RTPR 服务。请确认终端中的 Web 服务仍在运行。"});
    formStatus.textContent = "请求失败";
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "调用 RTPR 开始分析";
  }
});

byId("download-report").addEventListener("click", () => {
  if (!latestMarkdown) return;
  const blob = new Blob([latestMarkdown], {type: "text/markdown;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "rtpr-research-comparison.md";
  link.click();
  URL.revokeObjectURL(url);
});


byId("download-anchor").addEventListener("click", () => {
  if (!latestAnchor) return;
  const blob = new Blob([JSON.stringify(latestAnchor, null, 2)], {type: "application/yaml;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "rtpr-anchor-draft.yaml";
  link.click();
  URL.revokeObjectURL(url);
});
