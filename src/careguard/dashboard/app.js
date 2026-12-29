"use strict";

const $ = (id) => document.getElementById(id);
const transcript = $("transcript");
const summary = $("summary");
const scenario = $("scenario");
const mode = $("mode");
const verifyButton = $("verify");
const exportButton = $("export");
const MAX_LENGTH = 20000;

const cases = {
  contradiction: {
    transcript: "Monthly wellness check-in. The caller denies having chest pain. The caller reports headache. No fever.",
    summary: "Monthly wellness check-in completed. The caller reported chest pain and headache. The caller has no fever."
  },
  unsupported: {
    transcript: "Monthly check-in. Caller reports headache. No other symptoms were mentioned.",
    summary: "Monthly check-in completed. Caller reports headache and dizziness."
  },
  ambiguous: {
    transcript: "Monthly check-in. Caller asks whether fever is possible. Caller denies chest pain.",
    summary: "Monthly check-in completed. Caller has fever and denies chest pain."
  },
  mismatch: {
    transcript: "Agency called about caregiver shift and staffing. The schedule needs confirmation.",
    summary: "Monthly check-in completed with the caller."
  },
  day_changed: {
    transcript: "Monthly check-in. The caller will visit on Tuesday, not Friday.",
    summary: "Monthly check-in. The caller will visit on Friday."
  },
  clean: {
    transcript: "Monthly check-in. The caller reports headache and denies fever.",
    summary: "Monthly check-in completed. The caller reports headache and denies fever."
  }
};
const categories = {
  monthly_check_in: "Monthly check-in", agency_call: "Agency call",
  patient_inquiry: "Patient inquiry", other: "Unclassified"
};
const statuses = {positive: "Affirmed", negative: "Negated", uncertain: "Uncertain"};
const reasons = {
  category_mismatch: ["Call category mismatch", "The two texts have different recognized call categories.", "critical"],
  contradicted_claims: ["Contradicted symptom mention", "The texts give conflicting heuristic polarity for:", "critical"],
  unsupported_claims: ["Unsupported symptom mention", "The following recognized mentions were not found in the transcript:", "critical"],
  ambiguous_claims: ["Ambiguous symptom mention", "The following mentions have uncertain or mixed polarity and need human interpretation:", "warning"],
  insufficient_evidence: ["Unclassified call category", "At least one call type could not be classified by the current category rules.", "warning"],
  semantic_contradiction: ["Semantic contradiction", "The NLI model flagged conflicting candidate evidence for at least one summary sentence.", "critical"],
  semantic_unverified: ["Semantic claim unverified", "Retrieved candidate evidence did not establish at least one summary sentence.", "warning"],
  semantic_uncertain: ["Semantic evidence uncertain", "A summary sentence had weak, missing, or conflicting semantic evidence.", "warning"],
  semantic_unavailable: ["Semantic analysis unavailable", "Hybrid verification could not complete; only rule checks ran. Human review is required.", "warning"]
};

let controller = null;
let requestId = 0;
let report = null;

function displayLabel(value) {
  return String(value).replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
}

function setStatus(message) {
  $("input-status").textContent = message;
}

function setError(message = "") {
  $("error").textContent = message;
  $("error").hidden = !message;
}

function counts() {
  [["transcript", transcript], ["summary", summary]].forEach(([name, field]) => {
    $(name + "-count").textContent = Array.from(field.value).length.toLocaleString("en-US") + " / 20,000";
  });
}

function resetResult(message = "Ready to verify.") {
  requestId++;
  if (controller) controller.abort();
  controller = null;
  report = null;
  exportButton.disabled = true;
  verifyButton.disabled = false;
  verifyButton.innerHTML = 'Verify summary <span aria-hidden="true">→</span>';
  $("result-content").hidden = true;
  // Remove old source text, evidence and scores from the hidden result tree,
  // rather than leaving stale DOM nodes accessible until the next response.
  for (const id of ["findings", "transcript-evidence", "summary-evidence",
    "transcript-mentions", "summary-mentions", "semantic-claims", "raw-json",
    "decision-title", "decision-text", "decision-badge", "semantic-status",
    "semantic-badge", "transcript-category", "summary-category"]) {
    $(id).replaceChildren();
  }
  $("semantic-panel").hidden = true;
  for (const id of ["count-contradicted", "count-unsupported", "count-ambiguous", "category-match"]) {
    $(id).textContent = "—";
    $(id).classList.remove("flagged");
  }
  $("empty").hidden = false;
  $("result-time").textContent = "";
  setError();
  setStatus(message);
}

function loadScenario(name) {
  resetResult();
  if (name !== "custom" && Object.hasOwn(cases, name)) {
    transcript.value = cases[name].transcript;
    summary.value = cases[name].summary;
    if (name === "day_changed") mode.value = "hybrid";
  }
  counts();
}

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = text;
  return element;
}

function finding(title, description, severity) {
  const row = textElement("div", "", "finding " + severity);
  const symbol = textElement("div", severity === "good" ? "✓" : "!", "finding-symbol");
  symbol.setAttribute("aria-hidden", "true");
  const body = document.createElement("div");
  body.append(textElement("h4", title), textElement("p", description));
  row.append(symbol, body);
  return row;
}

function evidenceClass(mention, data) {
  if (data.contradicted_claims.includes(mention.claim)) return "contradicted";
  if (data.unsupported_claims.includes(mention.claim)) return "unsupported";
  if (data.ambiguous_claims.includes(mention.claim)) return "ambiguous";
  return "matched";
}

function renderEvidence(name, source, evidence, data) {
  const container = $(name + "-evidence");
  const mentions = $(name + "-mentions");
  container.replaceChildren();
  mentions.replaceChildren();
  // Python string offsets are Unicode code points, not JavaScript UTF-16 units.
  const chars = Array.from(source);
  let cursor = 0;
  for (const mention of [...evidence].sort((a, b) => a.start - b.start)) {
    if (!Number.isInteger(mention.start) || !Number.isInteger(mention.end) ||
        mention.start < cursor || mention.end <= mention.start || mention.end > chars.length) continue;
    const matched = chars.slice(mention.start, mention.end).join("");
    if (matched !== mention.text) continue;
    const kind = evidenceClass(mention, data);
    const label = displayLabel(mention.claim) + " · " + (statuses[mention.status] || displayLabel(mention.status));
    container.append(document.createTextNode(chars.slice(cursor, mention.start).join("")));
    const mark = textElement("mark", matched, kind);
    mark.title = label;
    mark.setAttribute("aria-label", matched + " (" + label + ")");
    container.append(mark);
    mentions.append(textElement("li", label, kind));
    cursor = mention.end;
  }
  container.append(document.createTextNode(chars.slice(cursor).join("")));
  if (!mentions.children.length) mentions.append(textElement("li", "No recognized symptom mentions", "none"));
}

function renderSemantic(semantic) {
  $("semantic-panel").hidden = !semantic;
  if (!semantic) return;
  const list = $("semantic-claims");
  list.replaceChildren();
  $("semantic-badge").textContent = displayLabel(semantic.status);
  $("semantic-status").textContent = semantic.status === "completed"
    ? semantic.claims.length + " summary sentences checked · " + semantic.claims.filter(claim => claim.label !== "entailment").length + " semantic review flags."
    : (semantic.message || "Semantic analysis could not complete.");
  const labelClass = {entailment: "matched", contradiction: "contradicted", neutral: "unsupported", uncertain: "ambiguous"};
  for (const claim of semantic.claims || []) {
    const item = textElement("div", "", "semantic-claim");
    const top = textElement("div", "", "semantic-claim-top");
    top.append(textElement("p", claim.text, "semantic-claim-text"),
      textElement("span", displayLabel(claim.label), "semantic-label " + (labelClass[claim.label] || "ambiguous")));
    item.append(top);
    const evidence = textElement("div", "", "semantic-evidence");
    for (const candidate of claim.evidence || []) {
      const row = textElement("div", candidate.text, "semantic-candidate");
      row.append(textElement("span",
        displayLabel(candidate.label) + " · NLI score " + (candidate.score * 100).toFixed(1) + "% · Cosine " + candidate.similarity.toFixed(3),
        "semantic-scores"));
      evidence.append(row);
    }
    if (!evidence.children.length) evidence.append(textElement("p", "No candidate evidence above the retrieval threshold.", "semantic-empty"));
    item.append(evidence);
    list.append(item);
  }
}

function render(data, inputs, timestamp) {
  const review = data.review_required;
  $("empty").hidden = true;
  $("result-content").hidden = false;
  $("decision").classList.toggle("clear-result", !review);
  $("decision-icon").textContent = review ? "!" : "✓";
  $("decision-title").textContent = review ? "Human review required" : "No issues flagged";
  $("decision-text").textContent = review
    ? "The engine identified at least one reason to review the summary."
    : "The current rules did not detect an issue. This does not establish summary accuracy.";
  $("decision-badge").textContent = review ? "REVIEW" : "NO FLAGS";
  $("result-time").textContent = "Verified " + new Date(timestamp).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});

  for (const type of ["contradicted", "unsupported", "ambiguous"]) {
    const element = $("count-" + type);
    const count = data[type + "_claims"].length;
    element.textContent = count;
    element.classList.toggle("flagged", count > 0);
  }
  const categoryLabel = data.category_mismatch ? "Mismatch"
    : (data.transcript_category === "other" || data.summary_category === "other") ? "Unclear" : "Match";
  $("category-match").textContent = categoryLabel;
  $("category-match").classList.toggle("flagged", data.category_mismatch);
  $("transcript-category").textContent = categories[data.transcript_category] || displayLabel(data.transcript_category);
  $("summary-category").textContent = categories[data.summary_category] || displayLabel(data.summary_category);
  const findings = $("findings");
  findings.replaceChildren();
  for (const reason of data.review_reasons) {
    const meta = reasons[reason] || [displayLabel(reason), "This reason was returned by the API.", "warning"];
    const claims = Array.isArray(data[reason]) ? data[reason].map(displayLabel).join(", ") : "";
    findings.append(finding(meta[0], meta[1] + (claims ? " " + claims + "." : ""), meta[2]));
  }
  if (!data.review_reasons.length) {
    findings.append(finding("No rule-based flags", "No review reason was returned by the existing checks. A human can still review the summary.", "good"));
  }
  renderEvidence("transcript", inputs.transcript, data.claim_evidence.transcript, data);
  renderEvidence("summary", inputs.summary, data.claim_evidence.summary, data);
  renderSemantic(data.semantic);
  $("raw-json").textContent = JSON.stringify(data, null, 2);
  report = {
    prototype: "CareGuard AI",
    synthetic_data_only: true,
    verified_at: timestamp,
    input: inputs,
    verification: data,
    limitation: "Verification prototype; not clinically validated. No flags do not establish accuracy."
  };
  exportButton.disabled = false;
}

function isVerificationResponse(data) {
  return data && typeof data.review_required === "boolean" &&
    typeof data.category_mismatch === "boolean" &&
    typeof data.transcript_category === "string" && typeof data.summary_category === "string" &&
    ["review_reasons", "contradicted_claims", "unsupported_claims", "ambiguous_claims"]
      .every(name => Array.isArray(data[name]) && data[name].every(value => typeof value === "string")) &&
    data.claim_evidence && Array.isArray(data.claim_evidence.transcript) &&
    Array.isArray(data.claim_evidence.summary);
}

async function runVerification() {
  resetResult();
  const inputs = {transcript: transcript.value, summary: summary.value, mode: mode.value};
  if (!inputs.transcript.trim() || !inputs.summary.trim()) {
    setError("Enter both a synthetic transcript and summary before verifying.");
    setStatus("Input required.");
    (!inputs.transcript.trim() ? transcript : summary).focus();
    return;
  }
  if ([inputs.transcript, inputs.summary].some(value => Array.from(value).length > MAX_LENGTH)) {
    setError("Each input must be 20,000 characters or fewer.");
    setStatus("Input too long.");
    return;
  }
  const id = requestId;
  const active = new AbortController();
  controller = active;
  verifyButton.disabled = true;
  verifyButton.textContent = "Verifying…";
  setStatus("Checking with the verification API…");
  const timeout = setTimeout(() => active.abort(), 30000);
  try {
    const response = await fetch("/verify", {
      method: "POST",
      headers: {"Content-Type": "application/json", "Accept": "application/json"},
      body: JSON.stringify(inputs),
      signal: active.signal,
      cache: "no-store"
    });
    if (id !== requestId) return;
    if (!response.ok) throw new Error("HTTP " + response.status);
    const data = await response.json();
    if (id !== requestId) return;
    if (!isVerificationResponse(data) || (inputs.mode === "hybrid" &&
        (!data.semantic || typeof data.semantic.status !== "string" || !Array.isArray(data.semantic.claims))))
      throw new Error("Unexpected verification response");
    render(data, inputs, new Date().toISOString());
    setStatus("Verification complete.");
  } catch (error) {
    if (id !== requestId) return;
    setError(error.name === "AbortError" ? "The verification request timed out. Please try again." : "Verification failed. Check that the API is running, then try again.");
    setStatus("Verification unavailable.");
  } finally {
    clearTimeout(timeout);
    if (id === requestId) {
      controller = null;
      verifyButton.disabled = false;
      verifyButton.innerHTML = 'Verify summary <span aria-hidden="true">→</span>';
    }
  }
}

for (const field of [transcript, summary]) {
  field.addEventListener("input", () => {
    scenario.value = "custom";
    resetResult("Inputs changed. Run verification again.");
    counts();
  });
}
scenario.addEventListener("change", () => loadScenario(scenario.value));
mode.addEventListener("change", () => resetResult("Engine changed. Run verification again."));
$("clear").addEventListener("click", () => {
  transcript.value = "";
  summary.value = "";
  scenario.value = "custom";
  resetResult("Inputs cleared.");
  counts();
  transcript.focus();
});
verifyButton.addEventListener("click", runVerification);
exportButton.addEventListener("click", () => {
  if (!report) return;
  const blob = new Blob([JSON.stringify(report, null, 2)], {type: "application/json"});
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "careguard-verification.json";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

loadScenario(scenario.value);
fetch("/semantic/status", {cache: "no-store"})
  .then(response => response.ok ? response.json() : null)
  .then(status => {
    if (status && status.enabled === false) {
      mode.querySelector('option[value="hybrid"]').textContent = "Hybrid NLP (disabled)";
    }
  }).catch(() => {});
runVerification();
