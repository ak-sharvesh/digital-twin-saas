"use strict";

(() => {
  const TOKEN_KEY = "foundry_twin_session";
  const state = { user: null, lines: [], selectedLineId: null, status: null, reports: [], disruptions: [], keys: [], usage: null };
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  class ApiError extends Error {
    constructor(message, status) { super(message); this.status = status; }
  }

  function errorMessage(payload, fallback) {
    const detail = payload && payload.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((item) => item.msg || "Invalid input").join(". ");
    if (payload && typeof payload.message === "string") return payload.message;
    return fallback;
  }

  const api = {
    async request(path, options = {}) {
      const headers = new Headers(options.headers || {});
      const token = sessionStorage.getItem(TOKEN_KEY);
      if (options.auth !== false && token) headers.set("Authorization", `Bearer ${token}`);
      if (options.apiKey) headers.set("x-api-key", options.apiKey);
      let body = options.body;
      if (body && !(body instanceof FormData) && !(body instanceof URLSearchParams)) {
        headers.set("Content-Type", "application/json");
        body = JSON.stringify(body);
      }
      let response;
      try {
        response = await fetch(path, { method: options.method || "GET", headers, body, credentials: "same-origin" });
      } catch (_error) {
        throw new ApiError("Could not reach the service. Check your connection and try again.", 0);
      }
      let payload = null;
      const contentType = response.headers.get("content-type") || "";
      if (response.status !== 204) {
        if (contentType.includes("application/json")) {
          try { payload = await response.json(); } catch (_error) { payload = null; }
        } else {
          try { payload = { message: (await response.text()).slice(0, 500) }; } catch (_error) { payload = null; }
        }
      }
      if (!response.ok) {
        if (response.status === 401 && options.auth !== false && token) expireSession();
        throw new ApiError(errorMessage(payload, `Request failed (${response.status}).`), response.status);
      }
      return payload;
    },
  };

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null) element.textContent = String(text);
    return element;
  }

  function showToast(message, kind = "success") {
    const region = $("#toast-region");
    const toast = node("div", `toast ${kind}`, message);
    region.append(toast);
    window.setTimeout(() => toast.remove(), 4200);
  }

  function setAuthMessage(message, kind = "error") {
    const target = $("#auth-message");
    target.textContent = message || "";
    target.style.color = kind === "success" ? "var(--green)" : "var(--red)";
  }

  function showAuth() {
    $("#auth-screen").classList.remove("hidden");
    $("#app-shell").classList.add("hidden");
  }

  function showApp() {
    $("#auth-screen").classList.add("hidden");
    $("#app-shell").classList.remove("hidden");
  }

  function expireSession() {
    sessionStorage.removeItem(TOKEN_KEY);
    state.user = null;
    showAuth();
    setAuthMessage("Your session expired. Sign in again to continue.");
  }

  async function withBusy(button, action, label = "Working…") {
    if (!button || button.disabled) return;
    const original = button.textContent;
    button.disabled = true;
    button.textContent = label;
    try { await action(); }
    catch (error) { showToast(error.message || "Something went wrong.", "error"); }
    finally { button.disabled = false; button.textContent = original; }
  }

  function setUser(user) {
    state.user = user;
    const email = user.email || "Operator";
    const plan = (user.plan || "free").toUpperCase();
    $("#top-user-email").textContent = email;
    $("#account-email").textContent = email;
    $("#account-plan").textContent = plan.charAt(0) + plan.slice(1).toLowerCase();
    $("#plan-pill").textContent = `${plan} PLAN`;
    const initials = email.split("@")[0].split(/[._-]/).filter(Boolean).slice(0, 2).map((part) => part[0].toUpperCase()).join("") || "FT";
    $("#user-avatar").textContent = initials;
    $("#account-avatar").textContent = initials;
  }

  async function authenticate(token) {
    sessionStorage.setItem(TOKEN_KEY, token);
    try {
      const user = await api.request("/auth/me");
      setUser(user);
      showApp();
      await Promise.all([loadLines(), loadUsage(), loadKeys()]);
      return true;
    } catch (error) {
      sessionStorage.removeItem(TOKEN_KEY);
      if (error.status !== 401) setAuthMessage(error.message);
      showAuth();
      return false;
    }
  }

  async function login(email, password) {
    const form = new URLSearchParams({ username: email, password });
    const result = await api.request("/auth/login", { method: "POST", body: form, auth: false });
    return authenticate(result.access_token);
  }

  function setAuthMode(mode) {
    const signupMode = mode === "signup";
    $("#login-form").classList.toggle("hidden", signupMode);
    $("#signup-form").classList.toggle("hidden", !signupMode);
    $("#show-login").classList.toggle("active", !signupMode);
    $("#show-signup").classList.toggle("active", signupMode);
    $("#show-login").setAttribute("aria-selected", String(!signupMode));
    $("#show-signup").setAttribute("aria-selected", String(signupMode));
    $("#auth-title").textContent = signupMode ? "Create your workspace" : "Welcome back";
    $("#auth-subtitle").textContent = signupMode ? "Start modeling your production operation." : "Sign in to your operations workspace.";
    setAuthMessage("");
  }

  function showView(viewName) {
    $$(".page-view").forEach((view) => view.classList.toggle("hidden", view.id !== `view-${viewName}`));
    $$(".nav-item[data-view]").forEach((button) => button.classList.toggle("active", button.dataset.view === viewName));
    const active = $(`.nav-item[data-view="${viewName}"]`);
    $("#page-crumb").textContent = active ? active.textContent.trim() : "Overview";
    $("#sidebar").classList.remove("open");
    if (viewName === "agents") refreshReports().catch((error) => showToast(error.message, "error"));
    if (viewName === "keys") loadKeys().catch((error) => showToast(error.message, "error"));
    if (viewName === "usage") loadUsage().catch((error) => showToast(error.message, "error"));
  }

  function clearSelectedLine() {
    state.selectedLineId = null;
    state.status = null;
    state.reports = [];
    state.disruptions = [];
    renderSelectedLine();
  }

  async function loadLines() {
    state.lines = await api.request("/lines");
    const select = $("#overview-line-select");
    const previous = state.selectedLineId;
    select.replaceChildren();
    if (!state.lines.length) {
      const option = node("option", "", "No factory lines"); option.value = ""; select.append(option);
      clearSelectedLine();
    } else {
      for (const line of state.lines) {
        const option = node("option", "", line.name); option.value = String(line.id); select.append(option);
      }
      const hasPrevious = state.lines.some((line) => String(line.id) === String(previous));
      state.selectedLineId = hasPrevious ? Number(previous) : state.lines[0].id;
      select.value = String(state.selectedLineId);
    }
    $("#line-count-label").textContent = String(state.lines.length);
    renderLineList();
    await refreshSelectedLine();
  }

  function renderLineList() {
    const list = $("#line-list");
    list.replaceChildren();
    if (!state.lines.length) {
      list.className = "line-list empty-note";
      list.textContent = "No factory lines yet. Create one to get started.";
      return;
    }
    list.className = "line-list";
    for (const line of state.lines) {
      const row = node("div", `line-row${Number(line.id) === Number(state.selectedLineId) ? " selected" : ""}`);
      const details = node("div", "report-main");
      const choose = node("button", "line-select-button", line.name); choose.type = "button"; choose.dataset.selectLine = String(line.id);
      const summary = node("small", "", `${line.stations.length} station${line.stations.length === 1 ? "" : "s"} · Created ${formatDate(line.created_at)}`);
      details.append(choose, summary); row.append(details);
      if (Number(line.id) === Number(state.selectedLineId)) row.append(node("span", "status-badge active", "SELECTED"));
      list.append(row);
    }
  }

  function renderLineDetail() {
    const line = state.lines.find((item) => Number(item.id) === Number(state.selectedLineId));
    const target = $("#line-detail");
    target.replaceChildren();
    if (!line) {
      $("#line-detail-title").textContent = "Select a line";
      target.className = "empty-note";
      target.textContent = "Choose one of your lines to inspect its configured stations.";
      return;
    }
    $("#line-detail-title").textContent = line.name;
    target.className = "line-detail-stations";
    for (const station of line.stations) {
      const card = node("div", "detail-station");
      card.append(node("strong", "", station.name));
      card.append(node("span", "", `Base rate · ${formatNumber(station.base_rate)} units/tick`));
      card.append(node("span", "", `Base defect · ${Number(station.base_defect_rate).toFixed(3)} fraction`));
      target.append(card);
    }
  }

  async function refreshSelectedLine() {
    renderSelectedLine();
    if (!state.selectedLineId) return;
    const id = state.selectedLineId;
    const results = await Promise.allSettled([
      api.request(`/lines/${id}/status`),
      api.request(`/lines/${id}/disruptions`),
      api.request(`/lines/${id}/agents/reports?limit=20`),
    ]);
    if (Number(id) !== Number(state.selectedLineId)) return;
    state.status = results[0].status === "fulfilled" ? results[0].value : null;
    state.disruptions = results[1].status === "fulfilled" ? results[1].value : [];
    state.reports = results[2].status === "fulfilled" ? results[2].value : [];
    if (results.some((result) => result.status === "rejected" && result.reason.status !== 404)) {
      const failure = results.find((result) => result.status === "rejected");
      if (failure) showToast(failure.reason.message, "error");
    }
    renderSelectedLine();
  }

  function renderSelectedLine() {
    renderLineList(); renderLineDetail(); renderMetrics(); renderStationSummary(); renderSimulationSummary(); renderDisruptions(); renderReports(); renderAgentHistory();
  }

  async function loadUsage() {
    state.usage = await api.request("/usage");
    renderUsage();
  }

  function renderMetrics() {
    const usage = state.usage;
    const status = state.status;
    $("#metric-produced").textContent = status ? formatNumber(status.recent_units_produced) : "—";
    $("#metric-defects").textContent = status ? formatNumber(status.recent_defective_units) : "—";
    $("#metric-ticks").textContent = status ? `${status.ticks_considered} recent tick${status.ticks_considered === 1 ? "" : "s"} · latest #${status.latest_tick}` : "No ticks yet";
    $("#metric-defect-rate").textContent = status ? `Defect rate ${Number(status.recent_defect_rate).toFixed(3)} fraction` : "Defect rate —";
    $("#metric-lines").replaceChildren(document.createTextNode(String(usage ? usage.factory_lines_used : state.lines.length)), node("small", "", ` / ${usage ? usage.factory_line_limit : 1}`));
    $("#metric-agents").replaceChildren(document.createTextNode(String(usage ? usage.agent_runs_today : 0)), node("small", "", ` / ${usage ? usage.daily_agent_run_limit : 10}`));
    $("#metric-plan-foot").textContent = usage ? `${capitalize(usage.plan)} plan capacity` : "Free plan";
    $("#metric-agent-foot").textContent = usage ? `${Math.max(0, usage.daily_agent_run_limit - usage.agent_runs_today)} runs remaining today` : "AI crew standing by";
    if (usage) $("#line-limit-note").textContent = `${capitalize(usage.plan)} plan: ${formatNumber(usage.factory_line_limit)} factory line${usage.factory_line_limit === 1 ? "" : "s"} maximum · ${usage.factory_lines_used} used.`;
  }

  function renderStationSummary() {
    const target = $("#overview-stations"); target.replaceChildren();
    const line = state.lines.find((item) => Number(item.id) === Number(state.selectedLineId));
    if (!line || !state.status || !state.status.ticks_considered) {
      target.className = "station-list empty-note";
      target.textContent = line ? "No production data yet. Run a simulation tick to populate this view." : "Select a line with production data to see station output.";
      return;
    }
    target.className = "station-list";
    // Display agent-provided numerical summaries when available. If no agent
    // summary exists, the status totals remain authoritative; no metrics are invented.
    const latest = state.reports.find((report) => Array.isArray(report.based_on.station_totals));
    if (!latest) {
      target.textContent = "Run a Scheduler or Quality agent to see station-level numerical summaries here.";
      target.className = "station-list empty-note";
      return;
    }
    for (const item of latest.based_on.station_totals) {
      const row = node("div", "station-row");
      row.append(node("span", "station-name", item.station));
      const units = node("span", "station-value", formatNumber(item.units_produced)); units.append(node("small", "", "Units"));
      const defects = node("span", "station-value", formatNumber(item.defective_units)); defects.append(node("small", "", "Defects"));
      const rate = node("span", "station-value", `${Number(item.defect_rate).toFixed(3)}`); rate.append(node("small", "", "Defect fraction"));
      row.append(units, defects, rate); target.append(row);
    }
  }

  function renderSimulationSummary() {
    const status = state.status;
    $("#simulation-latest-tick").textContent = status ? String(status.latest_tick) : "—";
    $("#simulation-ticks-considered").textContent = status ? String(status.ticks_considered) : "—";
    $("#simulation-defect-rate").textContent = status ? Number(status.recent_defect_rate).toFixed(3) : "—";
    const line = state.lines.find((item) => Number(item.id) === Number(state.selectedLineId));
    $("#simulation-line-label").textContent = line ? line.name : "No line selected";
  }

  function renderSimulationEvents(events) {
    const target = $("#simulation-results"); target.replaceChildren(); target.className = "table-wrap";
    if (!events || !events.length) { target.className = "table-wrap empty-note"; target.textContent = "No events were returned."; return; }
    const table = node("table");
    const head = node("thead"); const headerRow = node("tr");
    for (const label of ["Tick", "Station", "Units produced", "Defective units"]) headerRow.append(node("th", "", label));
    head.append(headerRow); table.append(head);
    const body = node("tbody");
    for (const event of events) {
      const row = node("tr");
      for (const value of [event.tick_number, event.station_name, formatNumber(event.units_produced), formatNumber(event.defective_units)]) row.append(node("td", "", value));
      body.append(row);
    }
    table.append(body); target.append(table);
  }

  function renderDisruptions() {
    const target = $("#disruption-list"); target.replaceChildren();
    if (!state.selectedLineId) { target.className = "disruption-list empty-note"; target.textContent = "Select a factory line to view disruption history."; return; }
    if (!state.disruptions.length) { target.className = "disruption-list empty-note"; target.textContent = "No disruptions recorded for this line."; return; }
    target.className = "disruption-list";
    for (const disruption of state.disruptions.slice().reverse()) {
      const row = node("div", "disruption-row"); const textWrap = node("div", "report-main");
      textWrap.append(node("span", "disruption-type", prettyAgent(disruption.disruption_type)));
      textWrap.append(node("small", "", `Severity ${Number(disruption.severity).toFixed(2)} · ${disruption.duration_ticks} ticks · starts at #${disruption.started_at_tick}`));
      if (disruption.is_active && disruption.remaining_ticks > 0) textWrap.append(node("small", "", `${disruption.remaining_ticks} tick${disruption.remaining_ticks === 1 ? "" : "s"} remaining`));
      row.append(textWrap, node("span", `status-badge ${disruption.is_active ? "active" : "inactive"}`, disruption.is_active ? "ACTIVE" : "ENDED")); target.append(row);
    }
  }

  function compactBasedOn(data) {
    if (!data) return "";
    const parts = [];
    if (Number.isFinite(data.latest_tick)) parts.push(`latest tick ${data.latest_tick}`);
    if (Number.isFinite(data.ticks_considered)) parts.push(`${data.ticks_considered} ticks considered`);
    if (Array.isArray(data.stations_above_threshold)) parts.push(`${data.stations_above_threshold.length} quality flags`);
    if (Array.isArray(data.stations_at_or_above_threshold)) parts.push(`${data.stations_at_or_above_threshold.length} maintenance flags`);
    if (Array.isArray(data.station_totals)) parts.push(`${data.station_totals.length} stations measured`);
    return parts.join(" · ");
  }

  function renderAgentReport(target, result) {
    target.replaceChildren(); target.className = "agent-report";
    if (!result) { target.className = "agent-report empty-note"; target.textContent = "No report yet."; return; }
    target.append(node("p", "report-text", result.report));
    const basedOn = compactBasedOn(result.based_on);
    if (basedOn) target.append(node("div", "based-on", `Based on: ${basedOn}`));
    const details = node("details", "based-on-details");
    details.append(node("summary", "", "View exact source data"));
    details.append(node("pre", "based-on-data", JSON.stringify(result.based_on, null, 2)));
    target.append(details);
  }

  function renderAgentHistory() {
    const target = $("#agent-history"); target.replaceChildren();
    if (!state.selectedLineId || !state.reports.length) { target.className = "report-list empty-note"; target.textContent = state.selectedLineId ? "No reports for this line yet." : "Select a line to view its reports."; return; }
    target.className = "report-list";
    for (const report of state.reports) {
      const item = node("div", "agent-history-item");
      const head = node("div", "agent-history-head"); head.append(node("span", "agent-chip", prettyAgent(report.agent_type)), node("small", "muted", formatDate(report.created_at)));
      item.append(head, node("p", "report-text", report.report));
      const details = compactBasedOn(report.based_on); if (details) item.append(node("div", "based-on", `Based on: ${details}`));
      const source = node("details", "based-on-details"); source.append(node("summary", "", "View exact source data"));
      source.append(node("pre", "based-on-data", JSON.stringify(report.based_on, null, 2))); item.append(source);
      target.append(item);
    }
  }

  function renderReports() {
    const target = $("#overview-reports"); target.replaceChildren();
    if (!state.selectedLineId || !state.reports.length) { target.className = "report-list empty-note"; target.textContent = state.selectedLineId ? "Agent reports will appear here after your first run." : "Select a factory line to view reports."; return; }
    target.className = "report-list";
    for (const report of state.reports.slice(0, 3)) {
      const row = node("div", "report-row"); const main = node("div", "report-main");
      main.append(node("strong", "", prettyAgent(report.agent_type)), node("small", "", formatDate(report.created_at)), node("p", "report-text", report.report));
      row.append(main); target.append(row);
    }
  }

  async function refreshReports() {
    if (!state.selectedLineId) { renderAgentHistory(); return; }
    state.reports = await api.request(`/lines/${state.selectedLineId}/agents/reports?limit=50`);
    renderReports(); renderAgentHistory(); renderStationSummary();
  }

  async function runAgent(agentName, button) {
    if (!state.selectedLineId) throw new ApiError("Create or select a factory line first.", 400);
    const endpoint = agentName === "run-all" ? "run-all" : agentName;
    await withBusy(button, async () => {
      const result = await api.request(`/lines/${state.selectedLineId}/agents/${endpoint}`, { method: "POST" });
      if (agentName === "run-all") {
        for (const name of ["scheduler", "quality", "maintenance"]) renderAgentReport($(`#agent-${name}`), result.specialists[name]);
        renderAgentReport($("#agent-coordinator"), result.coordinator);
      } else {
        renderAgentReport($(`#agent-${agentName}`), result);
      }
      await Promise.all([refreshReports(), loadUsage()]);
      showToast(agentName === "run-all" ? "Full crew report is ready." : `${prettyAgent(agentName)} report is ready.`);
    }, "Running agent…");
  }

  async function loadKeys() {
    state.keys = await api.request("/api-keys");
    renderKeys();
  }

  function renderKeys() {
    const target = $("#api-key-list"); target.replaceChildren();
    if (!state.keys.length) { target.className = "key-list empty-note"; target.textContent = "No API keys created yet."; return; }
    target.className = "key-list";
    for (const key of state.keys) {
      const row = node("div", "key-row"); const main = node("div", "key-main");
      main.append(node("code", "key-prefix", key.key_prefix || "Legacy key"));
      const detail = node("div", "report-main"); detail.append(node("strong", "", key.name), node("small", "", `Created ${formatDate(key.created_at)} · ${key.is_active ? "Active" : "Revoked"}`));
      main.append(detail); row.append(main);
      if (key.is_active) {
        const revoke = node("button", "key-revoke", "Revoke"); revoke.type = "button"; revoke.dataset.revokeKey = String(key.id);
        row.append(revoke);
      } else row.append(node("span", "status-badge inactive", "REVOKED"));
      target.append(row);
    }
  }

  function setProgress(barSelector, value, limit) {
    const percentage = limit > 0 ? Math.min(100, Math.max(0, (value / limit) * 100)) : 0;
    $(barSelector).style.width = `${percentage}%`;
  }

  function renderUsage() {
    if (!state.usage) return;
    const usage = state.usage;
    const plan = capitalize(usage.plan);
    $("#usage-plan-title").textContent = `${plan} plan`;
    $("#usage-plan-mark").textContent = plan.toUpperCase();
    $("#usage-reset-label").textContent = `UTC usage date · ${usage.last_reset_date}`;
    $("#usage-lines-value").textContent = formatNumber(usage.factory_lines_used);
    $("#usage-lines-limit").textContent = ` / ${formatNumber(usage.factory_line_limit)}`;
    $("#usage-agents-value").textContent = formatNumber(usage.agent_runs_today);
    $("#usage-agents-limit").textContent = ` / ${formatNumber(usage.daily_agent_run_limit)}`;
    $("#usage-api-value").textContent = formatNumber(usage.api_calls_today);
    $("#usage-api-limit").textContent = ` / ${formatNumber(usage.daily_api_call_limit)}`;
    setProgress("#usage-lines-bar", usage.factory_lines_used, usage.factory_line_limit);
    setProgress("#usage-agents-bar", usage.agent_runs_today, usage.daily_agent_run_limit);
    setProgress("#usage-api-bar", usage.api_calls_today, usage.daily_api_call_limit);
    renderMetrics();
  }

  function addStationRow(defaults = {}) {
    const editor = $("#station-editor");
    const row = node("div", "station-config");
    const fields = [
      ["Station name", "name", defaults.name || "", "text", "e.g. Assembly"],
      ["Base rate", "base_rate", defaults.base_rate || "", "number", "Units/tick"],
      ["Defect rate", "base_defect_rate", defaults.base_defect_rate ?? "", "number", "0–1"],
    ];
    for (const [labelText, name, value, type, placeholder] of fields) {
      const label = node("label", "", labelText);
      const input = node("input"); input.name = name; input.type = type; input.required = true; input.placeholder = placeholder;
      if (type === "number") { input.step = name === "base_rate" ? "any" : "0.01"; input.min = name === "base_rate" ? "0.000001" : "0"; if (name === "base_defect_rate") input.max = "1"; }
      input.value = value; label.append(input); row.append(label);
    }
    const remove = node("button", "remove-station", "×"); remove.type = "button"; remove.setAttribute("aria-label", "Remove station");
    remove.addEventListener("click", () => { if (editor.children.length > 1) row.remove(); else showToast("A factory line needs at least one station.", "error"); });
    row.append(remove); editor.append(row);
  }

  async function refreshLineData() {
    await Promise.all([refreshSelectedLine(), loadUsage()]);
  }

  function formatNumber(value) { return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(Number(value) || 0); }
  function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
  }
  function capitalize(value) { const text = String(value || "free"); return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase(); }
  function prettyAgent(value) { return String(value || "agent").replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase()); }

  function logout() {
    sessionStorage.removeItem(TOKEN_KEY);
    state.user = null; state.lines = []; state.selectedLineId = null; state.usage = null;
    $("#new-key-value").textContent = ""; $("#new-key-reveal").classList.add("hidden");
    showAuth(); setAuthMode("login"); setAuthMessage("You have signed out.", "success");
  }

  function bindEvents() {
    $("#show-login").addEventListener("click", () => setAuthMode("login"));
    $("#show-signup").addEventListener("click", () => setAuthMode("signup"));
    $("#login-form").addEventListener("submit", async (event) => {
      event.preventDefault(); const button = $("button[type='submit']", event.currentTarget); const form = new FormData(event.currentTarget);
      await withBusy(button, async () => {
        setAuthMessage("");
        const success = await login(String(form.get("email")).trim().toLowerCase(), String(form.get("password")));
        if (success) event.currentTarget.reset();
      }, "Signing in…");
      if (!$("#auth-screen").classList.contains("hidden")) setAuthMessage("Unable to sign in. Check your email and password.");
    });
    $("#signup-form").addEventListener("submit", async (event) => {
      event.preventDefault(); const button = $("button[type='submit']", event.currentTarget); const form = new FormData(event.currentTarget);
      await withBusy(button, async () => {
        setAuthMessage("");
        const email = String(form.get("email")).trim().toLowerCase(); const password = String(form.get("password"));
        await api.request("/auth/register", { method: "POST", body: { email, password }, auth: false });
        setAuthMessage("Account created. Signing you in…", "success");
        await login(email, password);
      }, "Creating account…");
    });
    $$(".nav-item[data-view]").forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
    $$('[data-go]').forEach((button) => button.addEventListener("click", () => showView(button.dataset.go)));
    $("#menu-toggle").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
    $("#sidebar-logout").addEventListener("click", logout); $("#account-logout").addEventListener("click", logout);
    $("#overview-line-select").addEventListener("change", async (event) => {
      state.selectedLineId = event.target.value ? Number(event.target.value) : null;
      await refreshSelectedLine();
    });
    $("#line-list").addEventListener("click", async (event) => {
      const button = event.target.closest("[data-select-line]"); if (!button) return;
      state.selectedLineId = Number(button.dataset.selectLine); $("#overview-line-select").value = String(state.selectedLineId);
      await refreshSelectedLine();
    });
    $("#refresh-lines").addEventListener("click", (event) => withBusy(event.currentTarget, loadLines, "Refreshing…"));
    $("#add-station").addEventListener("click", () => addStationRow());
    $("#create-line-form").addEventListener("submit", async (event) => {
      event.preventDefault(); const form = event.currentTarget; const button = $("button[type='submit']", form);
      await withBusy(button, async () => {
        const name = String(new FormData(form).get("name")).trim();
        const stations = $$(".station-config", $("#station-editor")).map((row) => ({
          name: $("[name='name']", row).value.trim(),
          base_rate: Number($("[name='base_rate']", row).value),
          base_defect_rate: Number($("[name='base_defect_rate']", row).value),
        }));
        if (!name || !stations.length || stations.some((station) => !station.name || !Number.isFinite(station.base_rate) || station.base_rate <= 0 || !Number.isFinite(station.base_defect_rate) || station.base_defect_rate < 0 || station.base_defect_rate > 1)) throw new ApiError("Enter a line name and valid station rates. Defect rates must be from 0 to 1.", 400);
        const created = await api.request("/lines", { method: "POST", body: { name, stations } });
        form.reset(); $("#station-editor").replaceChildren(); addStationRow();
        state.selectedLineId = created.id; await loadLines(); showToast("Factory line created.");
      }, "Creating line…");
    });
    $("#simulation-form").addEventListener("submit", async (event) => {
      event.preventDefault(); const button = $("button[type='submit']", event.currentTarget);
      await withBusy(button, async () => {
        if (!state.selectedLineId) throw new ApiError("Create or select a factory line first.", 400);
        const ticks = Number($("#tick-count").value);
        if (!Number.isInteger(ticks) || ticks < 1 || ticks > 50) throw new ApiError("Choose between 1 and 50 ticks.", 400);
        const result = await api.request(`/lines/${state.selectedLineId}/simulate/tick?ticks=${ticks}`, { method: "POST" });
        renderSimulationEvents(result.results); await refreshLineData(); showToast(`${result.ticks_run} simulation tick${result.ticks_run === 1 ? "" : "s"} completed.`);
      }, "Simulating…");
    });
    $("#disruption-form").addEventListener("submit", async (event) => {
      event.preventDefault(); const form = event.currentTarget; const button = $("button[type='submit']", form);
      await withBusy(button, async () => {
        if (!state.selectedLineId) throw new ApiError("Create or select a factory line first.", 400);
        const values = new FormData(form); const severity = Number(values.get("severity")); const duration = Number(values.get("duration_ticks"));
        if (!Number.isFinite(severity) || severity < 0 || severity > 1 || !Number.isInteger(duration) || duration < 1 || duration > 1000) throw new ApiError("Severity must be 0–1 and duration must be 1–1,000 ticks.", 400);
        await api.request(`/lines/${state.selectedLineId}/disruptions`, { method: "POST", body: { disruption_type: values.get("disruption_type"), severity, duration_ticks: duration } });
        await refreshSelectedLine(); showToast("Disruption scheduled for the next simulation tick.");
      }, "Injecting…");
    });
    $("#refresh-disruptions").addEventListener("click", () => refreshSelectedLine().catch((error) => showToast(error.message, "error")));
    $$(".agent-run").forEach((button) => button.addEventListener("click", () => runAgent(button.dataset.agent, button)));
    $("#run-all-agents").addEventListener("click", (event) => runAgent("run-all", event.currentTarget));
    $("#refresh-reports").addEventListener("click", () => refreshReports().catch((error) => showToast(error.message, "error")));
    $("#create-key-form").addEventListener("submit", async (event) => {
      event.preventDefault(); const form = event.currentTarget; const button = $("button[type='submit']", form);
      await withBusy(button, async () => {
        const name = String(new FormData(form).get("name")).trim();
        const created = await api.request("/api-keys", { method: "POST", body: { name } });
        $("#new-key-value").textContent = created.api_key;
        $("#new-key-reveal").classList.remove("hidden");
        form.reset(); await Promise.all([loadKeys(), loadUsage()]);
        showToast("API key created. Copy it now; it will not be shown again.");
      }, "Creating key…");
    });
    $("#copy-new-key").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText($("#new-key-value").textContent); showToast("API key copied to clipboard."); }
      catch (_error) { showToast("Clipboard access is unavailable. Select and copy the key manually.", "error"); }
    });
    $("#api-key-list").addEventListener("click", async (event) => {
      const button = event.target.closest("[data-revoke-key]"); if (!button) return;
      if (!window.confirm("Revoke this API key? Connected clients will no longer be able to use it.")) return;
      await withBusy(button, async () => {
        await api.request(`/api-keys/${button.dataset.revokeKey}`, { method: "DELETE" });
        await Promise.all([loadKeys(), loadUsage()]); showToast("API key revoked.");
      }, "Revoking…");
    });
    $("#refresh-keys").addEventListener("click", () => loadKeys().catch((error) => showToast(error.message, "error")));
  }

  async function boot() {
    $("#footer-date").textContent = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date());
    $("#station-editor").replaceChildren(); addStationRow(); bindEvents();
    const token = sessionStorage.getItem(TOKEN_KEY);
    if (!token) { showAuth(); return; }
    try {
      const user = await api.request("/auth/me"); setUser(user); showApp();
      await Promise.all([loadLines(), loadUsage(), loadKeys()]);
    } catch (error) {
      if (error.status !== 401) { showAuth(); setAuthMessage(error.message); }
    }
  }

  boot();
})();
