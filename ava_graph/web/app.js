// AVA engineering workspace. Read-only; every value comes from the workspace API.
// Data is always written with textContent, never as HTML, because records, diffs and
// reports can hold any text.
"use strict";

let TOKEN = null;
let PROJECT = null;
let VIEW = null;
let TAB = "project";
let WORKFLOW = null;

const $ = (id) => document.getElementById(id);

function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const k of kids.flat()) {
    if (k === null || k === undefined || k === false) continue;
    n.appendChild(typeof k === "string" || typeof k === "number" ? document.createTextNode(String(k)) : k);
  }
  return n;
}

// a value that was never produced is shown as such, never as 0 or an empty list
function val(v) {
  if (v === null || v === undefined) return el("span", { class: "state" }, "not recorded");
  if (typeof v === "boolean") return String(v);
  if (typeof v === "object") return el("code", {}, JSON.stringify(v));
  return String(v);
}

function tag(s) { return el("span", { class: "tag s-" + String(s) }, String(s)); }

function state(node, kind, msg) {
  node.replaceChildren(el("div", { class: kind === "error" ? "state err" : "state" }, msg));
}

function table(rows, cols) {
  if (rows === null || rows === undefined) return el("p", { class: "state" }, "Not produced yet.");
  if (!rows.length) return el("p", { class: "state" }, "None (the stage ran and found nothing).");
  return el("table", {},
    el("thead", {}, el("tr", {}, cols.map(([h]) => el("th", {}, h)))),
    el("tbody", {}, rows.map((r) => el("tr", {}, cols.map(([, f]) => el("td", {}, f(r)))))));
}

function dl(pairs) { return el("dl", {}, pairs.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])); }

async function call(path, body) {
  const r = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json", "Authorization": "Bearer " + TOKEN },
    body: JSON.stringify(body),
  });
  const j = await r.json().catch(() => ({ ok: false, error: { message: "response was not JSON (" + r.status + ")" } }));
  if (!j.ok) throw new Error((j.error && j.error.message) || "request failed" + (j.request_id ? " (" + j.request_id + ")" : ""));
  return j.result;
}

async function loadProjects() {
  state($("projects"), "loading", "Loading…");
  state($("health"), "loading", "Loading…");
  try {
    const res = await call("/api/workspace", { op: "projects" });
    if (!res.projects.length) { state($("projects"), "empty", "No projects in this workspace. Run `workflow init-demo`."); }
    else {
      $("projects").replaceChildren(...res.projects.map((p) => el("button", {
        class: "proj" + (p.project_id === PROJECT ? " on" : ""), onclick: () => selectProject(p.project_id),
      }, p.project_id, " ", el("span", { class: "muted" }, "(" + (p.data_kind || "?") + ")"))));
    }
    $("whoami").textContent = "signed in";
  } catch (e) { state($("projects"), "error", "Could not load projects: " + e.message); }
  try {
    const h = await call("/api/workspace", { op: "health" });
    $("health").replaceChildren(el("div", {}, tag(h.status)),
      dl(Object.entries(h.components).map(([k, v]) => [k, String(v)])));
  } catch (e) { state($("health"), "error", "Health unavailable: " + e.message); }
}

async function selectProject(pid, wid) {
  PROJECT = pid; WORKFLOW = wid || null;
  for (const b of document.querySelectorAll(".proj")) b.classList.toggle("on", b.textContent.startsWith(pid + " "));
  state($("panel"), "loading", "Loading " + pid + "…");
  const args = { project: pid };
  if (WORKFLOW) args.workflow_id = WORKFLOW;
  try { VIEW = await call("/api/workspace", { op: "view", args }); render(); }
  catch (e) { VIEW = null; state($("panel"), "error", "Could not load the project: " + e.message); }
}

function banner() {
  const p = VIEW.project;
  if (p.data_kind === "synthetic") {
    return el("div", { class: "synthetic" }, "Synthetic demonstration data: ", p.name,
      ". The design and simulator are synthetic; runs are real processes with sealed records. ",
      "Nothing here is a Verilator, Spike, Vivado or hardware result.");
  }
  return el("div", { class: "genuine" }, "Project data: ", p.name, ". ", (p.notes || []).join(" "));
}

function stage(name) { return VIEW.workflow ? VIEW.workflow.stages.find((s) => s.stage === name) : null; }

function stageLine(name) {
  const s = stage(name);
  if (!s) return el("p", { class: "state" }, "No workflow has been started for this project.");
  const bits = [tag(s.status), " ", s.title];
  if (s.reason) bits.push(el("span", { class: "muted" }, " — " + s.reason));
  if (s.error) bits.push(el("span", { class: "err" }, " — " + s.error.error_class + ": " + s.error.message));
  return el("p", {}, ...bits);
}

const TABS = {
  project() {
    const p = VIEW.project, wf = VIEW.workflow;
    return [
      el("h3", {}, "Project"),
      dl([["id", p.project_id], ["repository", val(p.repo_url)], ["design", val(p.design)],
        ["verified revision", val(p.verified_revision)], ["graph", val(VIEW.graph)], ["runner", val(p.runner)]]),
      el("h3", {}, "Recent revisions"),
      table(VIEW.revisions, [["commit", (r) => r.commit.slice(0, 12)], ["time", (r) => r.time], ["subject", (r) => r.subject]]),
      el("h3", {}, "Workflows"),
      table(VIEW.workflows, [["workflow", (w) => el("button", { class: "proj" + (wf && w.workflow_id === wf.workflow_id ? " on" : ""),
        onclick: () => selectProject(PROJECT, w.workflow_id) }, w.workflow_id)], ["objective", (w) => val(w.objective)],
        ["injected", (w) => w.inject && w.inject.length ? w.inject.join(", ") : "none"], ["stages", (w) => Object.entries(w.status_counts || {}).map(([k, n]) => k + " " + n).join(", ")]]),
      el("h3", {}, "Workflow " + (wf ? wf.workflow_id : "")),
      wf ? el("p", {}, "Objective: ", wf.objective) : null,
      table(wf ? wf.stages : null, [["stage", (s) => s.stage], ["status", (s) => tag(s.status)],
        ["detail", (s) => s.error ? el("span", { class: "err" }, s.error.error_class + ": " + s.error.message) : (s.reason || "")],
        ["seconds", (s) => val(s.duration_s)]]),
    ];
  },
  verification() {
    const c = VIEW.campaign, ex = stage("execute");
    const out = [stageLine("execute")];
    if (!c) { out.push(el("p", { class: "state" }, "No campaign yet.")); return out; }
    if (c.error) { out.push(el("p", { class: "err" }, c.error)); return out; }
    const r = c.results;
    out.push(el("h3", {}, "Campaign ", c.campaign_id, " ", tag(c.state)));
    out.push(dl([["objective", val(VIEW.workflow && VIEW.workflow.objective)],
      ["runs", val(r && r.runs)], ["passed", val(r && r.passed)], ["failed", val(r && r.failed)],
      ["blocked", val(r && r.blocked)], ["failing tests", val(r && r.failing_tests)],
      ["measured wall time (s)", val(r && r.measured_wall_s)], ["audit chain", val(c.audit_chain && c.audit_chain.ok)]]));
    out.push(el("h3", {}, "Runs"));
    out.push(table(r && r.tasks ? r.tasks : (r && r.results) || null, [["execution", (t) => t.execution_id || t.execution],
      ["test", (t) => t.test], ["outcome", (t) => tag(t.outcome)], ["seconds", (t) => val(t.duration_s)], ["error class", (t) => val(t.error_class)]]));
    out.push(el("h3", {}, "Adaptive decisions"));
    out.push(table(r ? r.decisions : null, [["rule", (d) => val(d.rule)], ["trigger", (d) => val(d.new_information || d.trigger)],
      ["change", (d) => val(d.modification)], ["why", (d) => val(d.explanation)]]));
    out.push(el("h3", {}, "Provenance"), stageLine("provenance"));
    out.push(table(VIEW.provenance, [["execution", (p) => p.execution_id], ["test", (p) => val(p.test)],
      ["commit", (p) => val(p.commit)], ["dirty", (p) => val(p.dirty)], ["seed", (p) => val(p.seed)],
      ["tools", (p) => (p.tools || []).join(", ")], ["missing", (p) => p.missing.length ? p.missing.join(", ") : "none"]]));
    void ex;
    return out;
  },
  evidence() {
    return [stageLine("evidence"),
      table(VIEW.evidence, [["execution", (e) => e.execution_id], ["outcome", (e) => tag(e.outcome)],
        ["validation", (e) => tag(e.validation)], ["integrity", (e) => tag(e.integrity)], ["trust", (e) => tag(e.trust)],
        ["rule", (e) => e.rule], ["why", (e) => (e.reasons || []).join("; ")]]),
      el("p", { class: "muted" }, "Trust states come from ava_evidence.trust: VERIFIED needs a successful reproduction and an independent check; ",
        "SUPPORTED is an observed pass with complete evidence; a SHA-256 is an integrity check, not a signature."),
      el("h3", {}, "Graph ingest"), stageLine("graph")];
  },
  failures() {
    const reg = stage("regression");
    return [stageLine("regression"),
      el("h3", {}, "Regressions (pass → fail against a recorded passing baseline)"),
      table(VIEW.regressions, [["test", (e) => e.test], ["baseline", (e) => e.baseline], ["failing", (e) => e.failing],
        ["cause", (e) => tag(e.cause)], ["files changed", (e) => (e.repo_files_changed || []).join(", ")]]),
      reg && reg.summary && reg.summary.failures_without_passing_baseline && reg.summary.failures_without_passing_baseline.length
        ? el("p", { class: "err" }, "Failing with no passing baseline (not called a regression): " + reg.summary.failures_without_passing_baseline.join(", ")) : null,
      el("h3", {}, "Root-cause hypotheses"), stageLine("root_cause"),
      ...(VIEW.investigations || []).map(invBlock)];
  },
  investigation() {
    const out = [el("h3", {}, "Recommended diagnostic tests"), stageLine("recommend")];
    const rec = VIEW.recommendations;
    out.push(table(rec ? rec.recommendations : null, [["test", (r) => r.test], ["priority", (r) => tag(r.priority)],
      ["addresses", (r) => (r.addresses || []).join(", ")], ["why", (r) => val(r.diagnostic_value_why)]]));
    out.push(el("h3", {}, "Proposed patch"), stageLine("patch_propose"));
    const p = VIEW.patch;
    if (!p) { out.push(el("p", { class: "state" }, "No patch proposed.")); }
    else if (p.error) { out.push(el("p", { class: "err" }, p.error)); }
    else {
      out.push(dl([["patch", p.patch_id], ["state", tag(p.state)], ["origin", val(p.origin)], ["files", val(p.files)],
        ["hypothesis", val(p.hypothesis && p.hypothesis.statement)], ["audit chain", val(p.log_chain && p.log_chain.ok)]]));
      out.push(diffBlock(p.diff));
      out.push(el("h3", {}, "Validation"), stageLine("patch_validate"));
      const v = stage("patch_validate");
      if (v && v.summary) {
        out.push(dl([["status", tag(v.summary.status)], ["approved by", val(v.summary.approved_by)],
          ["hardware executed", val(v.summary.hardware_executed)], ["repository refs unchanged", val(v.summary.repository_refs_unchanged)],
          ["applies", val(v.summary.applies)], ["elaboration", val(v.summary.elaboration)], ["new failures", val(v.summary.new_failures)]]));
        out.push(table(v.summary.comparisons, [["test", (c) => c.test], ["group", (c) => c.group], ["control", (c) => tag(c.control)],
          ["patched", (c) => tag(c.patched)], ["result", (c) => tag(c.status)]]));
        out.push(el("p", { class: "muted" }, v.summary.note || ""));
      }
    }
    return out;
  },
  planning() {
    const r = VIEW.risk, p = VIEW.plan;
    const out = [stageLine("risk")];
    if (r) {
      out.push(dl([["overall risk", tag(r.overall)], ["interpretation", val(r.interpretation)],
        ["missing information", val(r.missing_information)]]));
      out.push(table(r.affected_modules, [["module", (m) => m.module], ["relation", (m) => m.relation], ["level", (m) => tag(m.level)],
        ["confidence", (m) => m.confidence], ["score", (m) => val(m.score)]]));
    }
    out.push(el("h3", {}, "Campaign plan"), stageLine("plan"));
    if (p) {
      out.push(table(p.selected_tests, [["test", (s) => s.test], ["priority", (s) => tag(s.priority)], ["stage", (s) => val(s.stage)],
        ["estimated s", (s) => val(s.estimated_s)], ["cost basis", (s) => val(s.cost && s.cost.basis)], ["why", (s) => (s.reasons || []).join("; ")]]));
      out.push(el("h3", {}, "Excluded"), table(p.excluded_tests, [["test", (s) => s.test], ["why", (s) => s.reason]]));
      out.push(el("h3", {}, "Budget"), dl([["budget (s)", val(p.budget.budget_s)], ["over budget", val(p.budget.over_budget)],
        ["trade-offs", val(p.budget.trade_offs)], ["estimated", val(p.estimated_duration)]]));
      const c = VIEW.campaign && VIEW.campaign.results;
      out.push(el("h3", {}, "Estimated versus measured"), dl([["estimated sequential (s)", val(c && c.estimated_sequential_s)],
        ["measured run sum (s)", val(c && c.measured_run_sum_s)], ["measured wall (s)", val(c && c.measured_wall_s)]]));
    }
    if (VIEW.plan_unbudgeted) out.push(el("p", { class: "muted" }, "Unbudgeted plan selected " + VIEW.plan_unbudgeted.selected_tests.length + " tests."));
    return out;
  },
  audit() {
    const c = VIEW.campaign;
    const out = [el("h3", {}, "Campaign audit log")];
    out.push(table(c && !c.error ? c.audit : null, [["time", (e) => val(e.at || e.time)], ["actor", (e) => val(e.actor)], ["action", (e) => e.action]]));
    out.push(el("h3", {}, "Stage failures and blockers"));
    const bad = VIEW.workflow ? VIEW.workflow.stages.filter((s) => ["failed", "blocked", "unavailable"].includes(s.status)) : null;
    out.push(table(bad, [["stage", (s) => s.stage], ["status", (s) => tag(s.status)],
      ["error class", (s) => val(s.error && s.error.error_class)], ["detail", (s) => (s.error && s.error.message) || s.reason || ""]]));
    out.push(el("h3", {}, "Approvals"), dl(Object.entries((VIEW.workflow && VIEW.workflow.approvals) || {}).map(([k, a]) => [k, a.by + " at " + a.time])));
    out.push(el("p", { class: "muted" }, "Ground-truth labels for the synthetic project are kept in labels/ and are never read by a stage or shown here."));
    return out;
  },
};

function invBlock(rep) {
  if (!rep) return el("p", { class: "state" }, "Report missing.");
  if (rep.error) return el("p", { class: "err" }, rep.error);
  const c = rep.conclusion, hyps = rep.steps["6_hypotheses"] || [], ev = rep.steps["7_evidence"] || [];
  return el("div", {},
    el("h3", {}, "Failure in ", rep.test, " (", rep.execution, ")"),
    dl([["conclusion", c.statement], ["tier", tag(c.tier)], ["is a verified fact", val(c.is_verified_fact)],
      ["missing evidence", val(c.missing_evidence)]]),
    table(hyps, [["id", (h) => h.id], ["kind", (h) => h.kind], ["tier", (h) => tag(h.tier)], ["suspected cause", (h) => h.suspected_cause],
      ["rests on", (h) => h.rests_on],
      ["supporting", (h) => String(((ev.find((e) => e.id === h.id) || {}).supporting || []).length)],
      ["contradicting", (h) => String(((ev.find((e) => e.id === h.id) || {}).contradicting || []).length)]]),
    el("h3", {}, "Test history"),
    table(rep.steps["5_history"].history.test_timeline, [["execution", (t) => t.execution], ["commit", (t) => t.commit],
      ["outcome", (t) => tag(t.outcome)], ["trust", (t) => tag(t.trust)]]));
}

function diffBlock(diff) {
  const pre = el("pre", {});
  for (const line of (diff || "").split("\n")) {
    pre.appendChild(el("span", { class: line.startsWith("+") && !line.startsWith("+++") ? "diff-add" : line.startsWith("-") && !line.startsWith("---") ? "diff-del" : "" }, line + "\n"));
  }
  return pre;
}

function render() {
  if (!VIEW) return;
  $("banner").replaceChildren(banner());
  try { $("panel").replaceChildren(...TABS[TAB]().filter(Boolean)); }
  catch (e) { state($("panel"), "error", "This panel could not be drawn from the data: " + e.message); }
}

$("tabs").addEventListener("click", (ev) => {
  const b = ev.target.closest("button"); if (!b) return;
  TAB = b.dataset.tab;
  for (const x of $("tabs").children) x.classList.toggle("on", x === b);
  render();
});

$("signin").addEventListener("submit", (ev) => {
  ev.preventDefault();
  TOKEN = $("token").value; $("token").value = "";
  loadProjects();
});
