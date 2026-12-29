"use strict";

const $ = id => document.getElementById(id);
const maxItems = 10, maxText = 20000, maxCombined = 80000;
const demo = [
  {transcript: "Monthly check-in. No fever.", summary: "Monthly check-in. Caller has fever."},
  {transcript: "Monthly check-in. Caller reports headache.", summary: "Monthly check-in. Caller reports headache."},
  {transcript: "Monthly check-in. Caller reports headache.", summary: "Monthly check-in. Caller reports headache and dizziness."}
];
let items = [], report = null, controller = null, generation = 0;
const chars = text => Array.from(text).length;
const label = text => String(text).replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
function element(tag, text = "", className = "") {
  const e = document.createElement(tag);
  e.textContent = text;
  if (className) e.className = className;
  return e;
}
function error(message = "") {
  $("batch-error").textContent = message;
  $("batch-error").hidden = !message;
}
function status(message) { $("batch-status").textContent = message; }
function reset(message = "Inputs changed. Verify the batch again.") {
  generation++;
  if (controller) controller.abort();
  controller = null;
  report = null;
  $("batch-results").hidden = true;
  $("batch-empty").hidden = false;
  $("batch-export").disabled = true;
  $("batch-run").disabled = false;
  $("batch-run").textContent = "Verify batch →";
  $("batch-time").textContent = "";
  $("batch-result-list").replaceChildren();
  error();
  status(message);
}
function updateCount() {
  const total = items.reduce((sum, item) => sum + chars(item.transcript) + chars(item.summary), 0);
  $("batch-count").textContent = items.length + " / 10 pairs · " + total.toLocaleString("en-US") + " / 80,000 characters";
  $("batch-add").disabled = items.length >= maxItems;
}
function renderItems() {
  const root = $("batch-items");
  root.replaceChildren();
  items.forEach((item, index) => {
    const section = element("section", "", "batch-pair");
    const heading = element("div", "", "batch-pair-heading");
    heading.append(element("h3", "Case " + (index + 1)));
    const remove = element("button", "Remove", "button subtle");
    remove.type = "button";
    remove.setAttribute("aria-label", "Remove case " + (index + 1));
    remove.disabled = items.length === 1;
    remove.addEventListener("click", () => {
      items.splice(index, 1);
      reset();
      renderItems();
      $("batch-add").focus();
    });
    heading.append(remove);
    const editors = element("div", "", "editors");
    for (const [field, title] of [["transcript", "Call transcript"], ["summary", "Generated summary"]]) {
      const wrapper = element("div", "", "editor");
      const fieldId = "batch-" + field + "-" + index;
      const caption = element("label", title, "editor-heading");
      caption.htmlFor = fieldId;
      const input = element("textarea");
      input.id = fieldId;
      input.spellcheck = false;
      input.value = item[field];
      input.setAttribute("aria-label", "Case " + (index + 1) + " " + title);
      const counter = element("div", chars(input.value).toLocaleString("en-US") + " / 20,000", "editor-footer");
      input.addEventListener("input", () => {
        item[field] = input.value;
        counter.textContent = chars(input.value).toLocaleString("en-US") + " / 20,000";
        reset();
        updateCount();
      });
      wrapper.append(caption, input, counter);
      editors.append(wrapper);
    }
    section.append(heading, editors);
    root.append(section);
  });
  updateCount();
}
function loadDemo() {
  reset("Demo loaded. Ready to verify.");
  items = demo.map(item => ({...item}));
  renderItems();
}
function validResult(data, input) {
  if (!data || data.mode !== input.mode || data.total !== input.items.length ||
      !Array.isArray(data.results) || data.results.length !== data.total) return false;
  const valid = data.results.every((entry, i) => entry && entry.index === i && entry.result &&
    typeof entry.result.review_required === "boolean" && Array.isArray(entry.result.review_reasons) &&
    entry.result.review_reasons.every(reason => typeof reason === "string") &&
    (input.mode !== "hybrid" || (entry.result.semantic && typeof entry.result.semantic.status === "string")));
  if (!valid) return false;
  const review = data.results.filter(entry => entry.result.review_required).length;
  const incomplete = data.results.filter(entry => input.mode === "hybrid" && entry.result.semantic.status !== "completed").length;
  return data.review_required === review && data.not_flagged === data.total - review && data.semantic_incomplete === incomplete;
}
function showReport() {
  if (!report) return;
  const data = report.verification;
  $("batch-total").textContent = data.total;
  $("batch-review").textContent = data.review_required;
  $("batch-unflagged").textContent = data.not_flagged;
  $("batch-incomplete").textContent = data.mode === "rules" ? "—" : data.semantic_incomplete;
  const root = $("batch-result-list");
  root.replaceChildren();
  const visible = data.results.filter(entry => !$("batch-only-review").checked || entry.result.review_required);
  $("batch-no-matches").hidden = visible.length > 0;
  for (const entry of visible) {
    const result = entry.result;
    const detail = element("details", "", "batch-case-result");
    const summary = element("summary");
    const title = element("span", "Case " + (entry.index + 1), "batch-case-title");
    const badge = element("span", result.review_required ? "Review required" : "No flags", "batch-badge " + (result.review_required ? "batch-flag" : "batch-clear"));
    summary.append(title, badge);
    detail.append(summary);
    const body = element("div", "", "batch-detail");
    body.append(element("h4", "Findings"));
    const list = element("ul", "", "batch-reasons");
    for (const reason of result.review_reasons) {
      const concepts = Array.isArray(result[reason]) ? result[reason].map(label).join(", ") : "";
      list.append(element("li", label(reason) + (concepts ? ": " + concepts : "")));
    }
    if (!list.children.length) list.append(element("li", "No review reason returned. Accuracy is not established."));
    body.append(list);
    if (result.semantic) body.append(element("p", "NLP status: " + label(result.semantic.status), "muted"));
    const comparison = element("div", "", "evidence-grid");
    const item = report.input.items[entry.index];
    for (const [key, title] of [["transcript", "Transcript"], ["summary", "Summary"]]) {
      const side = element("div");
      side.append(element("h4", title), element("div", item[key], "evidence-text"));
      comparison.append(side);
    }
    body.append(comparison);
    const raw = element("details", "", "raw");
    raw.append(element("summary", "Full API evidence and scores"), element("pre", JSON.stringify(result, null, 2)));
    body.append(raw);
    detail.append(body);
    root.append(detail);
  }
  $("batch-empty").hidden = true;
  $("batch-results").hidden = false;
  $("batch-export").disabled = false;
}
async function verify() {
  reset("Checking with the batch API…");
  const input = {mode: $("batch-mode").value, items: items.map(item => ({...item}))};
  const bad = input.items.findIndex(item => !item.transcript.trim() || !item.summary.trim() ||
      chars(item.transcript) > maxText || chars(item.summary) > maxText);
  if (bad !== -1) {
    error("Case " + (bad + 1) + ": enter both texts, up to 20,000 characters each.");
    status("Check your inputs.");
    $("batch-transcript-" + bad).focus();
    return;
  }
  if (input.items.reduce((total, item) => total + chars(item.transcript) + chars(item.summary), 0) > maxCombined) {
    error("The batch exceeds the 80,000-character limit."); status("Check your inputs."); return;
  }
  const id = generation, active = new AbortController();
  controller = active;
  $("batch-run").disabled = true;
  $("batch-run").textContent = "Verifying…";
  const timeout = setTimeout(() => active.abort(), 60000);
  try {
    const response = await fetch("/verify/batch", {method: "POST", headers: {"Content-Type": "application/json", "Accept": "application/json"},
      body: JSON.stringify(input), signal: active.signal, cache: "no-store"});
    if (id !== generation) return;
    if (!response.ok) throw new Error("Request failed");
    const data = await response.json();
    if (id !== generation) return;
    if (!validResult(data, input)) throw new Error("Invalid result");
    report = {prototype: "CareGuard AI", synthetic_data_only: true, verified_at: new Date().toISOString(),
      input, verification: data, limitation: "Not clinically validated. No flags do not establish accuracy."};
    $("batch-time").textContent = "Verified " + new Date(report.verified_at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    $("batch-only-review").checked = false;
    showReport();
    status("Batch verification complete.");
  } catch (err) {
    if (id !== generation) return;
    error(err.name === "AbortError" ? "The batch request timed out. Try a smaller batch." : "Batch verification failed. Check the API and try again.");
    status("Verification unavailable.");
  } finally {
    clearTimeout(timeout);
    if (id === generation) {
      controller = null;
      $("batch-run").disabled = false;
      $("batch-run").textContent = "Verify batch →";
    }
  }
}
$("batch-demo").addEventListener("click", loadDemo);
$("batch-add").addEventListener("click", () => {
  if (items.length >= maxItems) return;
  items.push({transcript: "", summary: ""});
  reset(); renderItems();
  $("batch-transcript-" + (items.length - 1)).focus();
});
$("batch-clear").addEventListener("click", () => {
  items = [{transcript: "", summary: ""}];
  reset("Ready to verify.");
  renderItems();
});
$("batch-mode").addEventListener("change", () => reset("Engine changed. Verify again."));
$("batch-run").addEventListener("click", verify);
$("batch-only-review").addEventListener("change", showReport);
$("batch-export").addEventListener("click", () => {
  if (!report) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  const link = element("a");
  link.href = url; link.download = "careguard-batch-report.json";
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
loadDemo();
