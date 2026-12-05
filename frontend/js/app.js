import { api, onSessionExpired, uploadDocument } from "./api.js";
import { bindAuth, handleAuthClick, isAuthRoute, loadAccount, reload, renderUser, showAuth } from "./auth.js";
import { bindChat, examplesHtml, handleChatClick, openAssistant, rerenderChat, sendInNewChat } from "./chat.js";
import { ACTOR_ICONS, AGENTS, agentStatusHtml, pipelineHtml, statusBadge, toolActivityHtml, warningList } from "./execution.js";
import { hydrateIcons, icon } from "./icons.js";
import { escapeHtml, renderMarkdown } from "./markdown.js";
import {
  $, $$, emptyState, formatTime, guard, openDialog, relativeTime, removeRobots, showRobot, state, storage, toast,
} from "./ui.js";

const VIEWS = {
  overview: ["Overview", "Your multi-agent workspace at a glance"],
  assistant: ["AI Assistant", "Separate conversations with the coordinated agents"],
  activity: ["Agent Activity", "The real execution sequence from the backend"],
  tools: ["MCP Tools", "Discovery and direct execution"],
  documents: ["Documents", "Your private files for the File Reader tool"],
  history: ["Workflow History", "Earlier requests and their traces"],
  settings: ["Settings", "Status and preferences"],
  account: ["Account", "Profile and security"],
};

const records = { history: [], inspected: null };

async function refreshHealth() {
  try {
    state.health = await api.health();
  } catch (error) {
    state.health = null;
    toast(error.message, "error");
  }
  renderHealth();
}

function setPill(element, text, kind) {
  element.textContent = text;
  element.className = `pill ${kind}`;
}

function renderHealth() {
  const health = state.health;
  const banner = $("#mode-banner");
  if (!health) {
    setPill($("#mode-pill"), "Server offline", "bad");
    setPill($("#mcp-pill"), "MCP unknown", "bad");
    banner.hidden = true;
    return;
  }
  const demo = health.mode === "demo";
  setPill($("#mode-pill"), demo ? "Demo mode" : `Live: ${health.model}`, demo ? "warn" : "good");
  setPill($("#mcp-pill"), health.mcp_connected ? `MCP connected, ${health.tool_count} tools` : "MCP offline", health.mcp_connected ? "good" : "bad");
  const missingKey = !demo && !health.api_key_configured;
  banner.hidden = !demo && !missingKey;
  banner.innerHTML = demo
    ? `${icon("info")}<span><strong>Demo mode is active.</strong> No language model is used: keyword rules plan the tasks and replies come from a template. MCP tools run for real.</span>`
    : `${icon("triangle-alert")}<span>Live mode is selected but GEMINI_API_KEY is missing.</span>`;
  $("#upload-limit").textContent = `PDF, TXT or MD, up to ${health.max_upload_mb} MB`;
  const rows = [
    ["Application", health.status === "ok" ? "Healthy" : "Degraded"],
    ["Mode", demo ? "Demo (no language model)" : "Live (Gemini)"],
    ["Model", health.model || "Not used"],
    ["API key", health.api_key_configured ? "Configured on the server" : "Not configured"],
    ["MCP server", health.mcp_connected ? "Connected over stdio" : health.mcp_error || "Offline"],
    ["Tools discovered", health.tool_count],
    ["Upload limit", `${health.max_upload_mb} MB`],
  ];
  $("#system-status").innerHTML = rows.map(([name, value]) => `<div><dt>${name}</dt><dd>${escapeHtml(value)}</dd></div>`).join("");
}

async function loadOverview() {
  const overview = await guard(api.overview);
  if (!overview) {
    return;
  }
  state.health = overview.health;
  renderHealth();
  const hour = new Date().getHours();
  const part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  $("#greeting").textContent = `${part}, ${state.user.full_name.split(" ")[0]}.`;
  const stats = [
    ["messages-square", "Conversations", overview.conversation_count],
    ["message-square", "Messages", overview.message_count],
    ["workflow", "Workflows saved", overview.workflow_count],
    ["wrench", "Successful tool calls", `${overview.successful_tool_calls} of ${overview.tool_call_count}`],
    ["file-text", "Documents", overview.document_count],
    ["users", "Agents available", overview.agent_count],
    ["plug", "MCP status", overview.health.mcp_connected ? "Connected" : "Offline"],
    ["shield-check", "System health", overview.health.status === "ok" ? "Healthy" : "Degraded"],
  ];
  $("#stats").innerHTML = stats.map(([glyph, label, value]) => `<div class="stat">${icon(glyph)}<div><strong>${value}</strong><span>${label}</span></div></div>`).join("");
  $("#recent-chats").innerHTML = overview.recent_conversations.length
    ? overview.recent_conversations.map((item) => `<a class="row row-button" href="#/app/assistant/${item.id}"><span class="row-icon">${icon("message-square")}</span><div><strong>${escapeHtml(item.title)}</strong><small>${relativeTime(item.updated_at)}, ${item.message_count} messages</small></div></a>`).join("")
    : emptyState("Start a chat to see it here.");
  records.history = overview.recent_workflows;
  $("#recent-activity").innerHTML = records.history.length
    ? records.history.map((item) => `<button type="button" class="row row-button" data-run="${item.id}"><span class="row-icon">${icon("clock")}</span><div><strong>${escapeHtml(item.message)}</strong><small>${formatTime(item.created_at)}</small></div>${statusBadge(item.status)}</button>`).join("")
    : emptyState("Your recent requests will appear here.");
  $("#overview-agents").innerHTML = agentStatusHtml(records.history[0]);
  $("#overview-tools").innerHTML = overview.tools.length
    ? overview.tools.map((tool) => `<a class="row row-button" href="#/app/tools"><span class="row-icon">${icon(ACTOR_ICONS[`tool:${tool.name}`] || "wrench")}</span><div><strong>${escapeHtml(tool.title)}</strong><small>${escapeHtml(tool.description)}</small></div></a>`).join("")
    : emptyState("The MCP server is offline.");
}

async function loadHistory() {
  const history = await guard(api.history);
  if (history) {
    records.history = history;
  }
  $("#history-list").innerHTML = records.history.length
    ? records.history.map((record) => `<details class="panel history-item"><summary><div><strong>${escapeHtml(record.message)}</strong><small>${formatTime(record.created_at)}, ${record.mode} mode, ${record.duration_ms} ms, ${record.tools.length} tool call(s)</small></div>${statusBadge(record.status)}</summary><div class="markdown">${renderMarkdown(record.response)}</div>${warningList(record.warnings)}<div class="row-actions"><button type="button" class="button subtle small" data-run="${record.id}">${icon("activity")}View execution timeline</button><a class="button subtle small" href="#/app/assistant/${record.conversation_id}">${icon("message-square")}Open conversation</a></div></details>`).join("")
    : `<div class="panel">${emptyState("No workflows yet. Run a request in the AI Assistant.")}</div>`;
}

async function loadActivity() {
  const [history, agents] = await Promise.all([guard(api.history), guard(api.agents)]);
  records.history = history || [];
  const run = records.history.find((item) => item.id === records.inspected) || records.history[0];
  $("[data-timeline]").innerHTML = pipelineHtml(run, false);
  $("#timeline-caption").textContent = run?.message || "";
  $("#activity-agents").innerHTML = agentStatusHtml(run);
  $("#activity-tools").innerHTML = toolActivityHtml(run);
  if (agents) {
    $("#agent-details").innerHTML = agents.map((agent) => `<article class="agent-card"><span class="feature-icon">${icon(AGENTS.find(([key]) => key === agent.key)[2])}</span><h3>${agent.name}</h3><p>${agent.role}</p><ul>${agent.responsibilities.map((item) => `<li>${icon("check")}${item}</li>`).join("")}</ul><details><summary>System prompt</summary><pre>${escapeHtml(agent.system_prompt)}</pre></details></article>`).join("");
  }
}

const SAMPLE_INPUTS = { expression: "(25000 * 15%) + 100", query: "Model Context Protocol", filename: "sample_project_brief.md", max_results: 5 };

function toolField(name, definition, required) {
  const type = definition.type === "integer" ? "number" : "text";
  const limits = type === "number" ? `min="1" max="10"` : "";
  return `<label><span>${name}${required ? "" : " (optional)"}</span><input name="${name}" type="${type}" ${limits} value="${escapeHtml(SAMPLE_INPUTS[name] ?? "")}" ${required ? "required" : ""}></label>`;
}

async function loadTools() {
  const grid = $("#tool-grid");
  grid.innerHTML = emptyState("Discovering tools.");
  try {
    const tools = await api.tools();
    grid.innerHTML = tools.map((tool) => {
      const required = tool.input_schema.required || [];
      const fields = Object.entries(tool.input_schema.properties || {}).map(([name, definition]) => toolField(name, definition, required.includes(name))).join("");
      return `<article class="panel tool-card"><span class="feature-icon">${icon(ACTOR_ICONS[`tool:${tool.name}`] || "wrench")}</span><h3>${escapeHtml(tool.title)}</h3><code>${tool.name}</code><p>${escapeHtml(tool.description)}</p><form data-tool="${tool.name}">${fields}<button class="button primary small" type="submit">${icon("play")}Run through MCP</button></form><div class="tool-output" aria-live="polite"></div><details><summary>Input schema</summary><pre>${escapeHtml(JSON.stringify(tool.input_schema, null, 2))}</pre></details></article>`;
    }).join("");
  } catch (error) {
    grid.innerHTML = emptyState(error.message);
  }
}

async function runTool(form) {
  const output = form.parentElement.querySelector(".tool-output");
  const button = form.querySelector("button");
  const args = {};
  $$("input", form).forEach((input) => {
    if (input.value !== "") {
      args[input.name] = input.type === "number" ? Number(input.value) : input.value;
    }
  });
  button.disabled = true;
  output.innerHTML = `${icon("loader-circle", "icon spin")} Running`;
  try {
    const execution = await api.runTool(form.dataset.tool, args);
    const body = execution.status === "success" ? JSON.stringify(execution.result, null, 2).slice(0, 4000) : execution.error;
    output.innerHTML = `<div class="meta">${statusBadge(execution.status)}<span class="duration">${execution.duration_ms} ms</span></div><pre>${escapeHtml(body)}</pre>`;
  } catch (error) {
    output.innerHTML = `<p class="error-text">${escapeHtml(error.message)}</p>`;
  }
  button.disabled = false;
}

const formatSize = (bytes) => (bytes < 1024 ? `${bytes} B` : bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`);

async function loadDocuments() {
  if (!state.health) {
    await refreshHealth();
  }
  const documents = await guard(api.documents);
  if (!documents) {
    return;
  }
  $("#document-list").innerHTML = documents.length
    ? documents.map((item) => `<div class="row document"><span class="row-icon">${icon("file-text")}</span><div><strong>${escapeHtml(item.filename)}</strong><small>${item.file_type.toUpperCase()}, ${formatSize(item.size_bytes)}, ${formatTime(item.uploaded_at)}</small></div><div class="row-actions"><button type="button" class="button primary small" data-summarize="${escapeHtml(item.filename)}">Summarize</button><button type="button" class="button subtle small" data-preview="${escapeHtml(item.filename)}">Preview text</button><button type="button" class="icon-button" data-delete-document="${escapeHtml(item.filename)}" aria-label="Delete ${escapeHtml(item.filename)}">${icon("trash-2")}</button></div></div>`).join("")
    : emptyState("No documents yet. Upload one above.");
}

async function upload(file) {
  if (!file) {
    return null;
  }
  const box = $("#upload-status");
  const bar = $("i", box);
  const label = $("p", box);
  const limit = state.health?.max_upload_mb;
  if (!/\.(pdf|txt|md)$/i.test(file.name)) {
    toast("Upload a PDF, TXT or MD document.", "error");
    return null;
  }
  if (limit && file.size > limit * 1048576) {
    toast(`The file is larger than ${limit} MB.`, "error");
    return null;
  }
  box.hidden = false;
  bar.style.width = "0%";
  label.textContent = `Uploading ${file.name}`;
  try {
    const info = await uploadDocument(file, (percent) => {
      bar.style.width = `${percent}%`;
      label.textContent = percent < 100 ? `Uploading ${file.name}: ${percent}%` : "Processing the document";
    });
    label.textContent = "Checking text extraction through the File Reader tool";
    const check = await api.runTool("file_reader", { filename: info.filename });
    bar.style.width = "100%";
    if (check.status === "success") {
      label.textContent = `${info.filename} is ready: ${check.result.total_characters} characters extracted.`;
      toast(`${info.filename} uploaded.`);
    } else {
      label.textContent = `${info.filename} was saved, but it cannot be read: ${check.error}`;
      toast(check.error, "error");
    }
    await loadDocuments();
    return info;
  } catch (error) {
    label.textContent = error.message;
    toast(error.message, "error");
    return null;
  }
}

async function previewDocument(name) {
  const execution = await guard(() => api.runTool("file_reader", { filename: name }));
  if (!execution) {
    return;
  }
  if (execution.status === "error") {
    toast(execution.error, "error");
    return;
  }
  $("#preview-panel").hidden = false;
  $("#preview-title").textContent = name;
  $("#preview-text").textContent = execution.result.text.slice(0, 5000);
  $("#preview-panel").scrollIntoView({ behavior: "smooth" });
}

function deleteDocument(name) {
  openDialog({
    title: "Delete document",
    message: `"${name}" will be permanently deleted.`,
    confirmLabel: "Delete",
    danger: true,
    onConfirm: async () => {
      await api.deleteDocument(name);
      $("#preview-panel").hidden = true;
      await loadDocuments();
    },
  });
}

function clearHistory() {
  openDialog({
    title: "Clear workflow history",
    message: "Execution records and traces will be deleted. Your conversations and messages are kept.",
    confirmLabel: "Clear history",
    danger: true,
    onConfirm: async () => {
      await api.clearHistory();
      records.inspected = null;
      await loadHistory();
      toast("Workflow history cleared.");
    },
  });
}

const LOADERS = {
  overview: loadOverview,
  activity: loadActivity,
  tools: loadTools,
  documents: async () => {
    $("#upload-status").hidden = true;
    $("#preview-panel").hidden = true;
    await loadDocuments();
  },
  history: loadHistory,
  settings: refreshHealth,
  account: loadAccount,
};

function showSection(name) {
  ["landing", "auth", "workspace"].forEach((id) => ($(`#${id}`).hidden = id !== name));
}

function showLanding(hash) {
  showSection("landing");
  state.view = null;
  document.body.dataset.view = "";
  removeRobots("hero-robot");
  showRobot("hero-robot");
  const target = /^#[a-z-]+$/.test(hash) ? document.getElementById(hash.slice(1)) : null;
  requestAnimationFrame(() => (target ? target.scrollIntoView() : window.scrollTo(0, 0)));
}

function showWorkspace(hash) {
  const [, , requested, id] = hash.split("/");
  const view = VIEWS[requested] ? requested : "overview";
  const changed = state.view !== view;
  showSection("workspace");
  state.view = view;
  $$(".view").forEach((section) => (section.hidden = section.dataset.view !== view));
  $$(".rail-link[data-route]").forEach((link) => link.classList.toggle("active", link.dataset.route === view));
  $("#view-title").textContent = VIEWS[view][0];
  $("#view-subtitle").textContent = VIEWS[view][1];
  document.body.dataset.view = view;
  $(".rail-link.active")?.scrollIntoView({ block: "nearest", inline: "center" });
  const robotId = { overview: "overview-robot", assistant: "chat-robot" }[view];
  removeRobots(robotId);
  if (robotId) {
    showRobot(robotId, { compact: true });
  }
  if (changed) {
    window.scrollTo(0, 0);
    if (!state.health) {
      refreshHealth();
    }
  }
  if (view === "assistant") {
    openAssistant(id || null);
  } else if (changed) {
    LOADERS[view]();
  }
}

function route() {
  const hash = window.location.hash;
  $("#site-links").classList.remove("open");
  if ($("#dialog").open) {
    $("#dialog").close();
  }
  if (isAuthRoute(hash)) {
    state.view = null;
    showSection("auth");
    removeRobots("auth-robot");
    showAuth(hash);
    window.scrollTo(0, 0);
    return;
  }
  if (!hash.startsWith("#/app")) {
    showLanding(hash);
    return;
  }
  if (!state.user) {
    storage.write("sessionStorage", "nexus-intended", hash);
    window.location.replace("#/login");
    return;
  }
  showWorkspace(hash);
}

async function handleClick(event) {
  const target = event.target.closest("button, [data-run]");
  if (!target || target.disabled) {
    return;
  }
  if (await handleAuthClick(target)) {
    return;
  }
  if (await handleChatClick(target)) {
    return;
  }
  const data = target.dataset;
  if (data.run) {
    records.inspected = data.run;
    window.location.hash = "#/app/activity";
  } else if (data.summarize) {
    await sendInNewChat(`Summarize the document ${data.summarize}`, data.summarize);
  } else if (data.preview) {
    await previewDocument(data.preview);
  } else if (data.deleteDocument) {
    deleteDocument(data.deleteDocument);
  }
}

function bindEvents() {
  document.addEventListener("click", handleClick);
  document.addEventListener("submit", (event) => {
    event.preventDefault();
    if (event.target.dataset.tool) {
      runTool(event.target);
    }
  });
  bindAuth();
  bindChat(upload);
  $("#upload-input").addEventListener("change", (event) => {
    upload(event.target.files[0]);
    event.target.value = "";
  });
  const dropzone = $("#dropzone");
  ["dragenter", "dragover"].forEach((name) => dropzone.addEventListener(name, (event) => {
    event.preventDefault();
    dropzone.classList.add("dragging");
  }));
  ["dragleave", "drop"].forEach((name) => dropzone.addEventListener(name, (event) => {
    event.preventDefault();
    dropzone.classList.remove("dragging");
  }));
  dropzone.addEventListener("drop", (event) => upload(event.dataTransfer.files[0]));
  $("#close-preview").addEventListener("click", () => ($("#preview-panel").hidden = true));
  $("#refresh-tools").addEventListener("click", loadTools);
  $("#refresh-status").addEventListener("click", async () => {
    await refreshHealth();
    if (state.health) {
      toast("Status refreshed.");
    }
  });
  $("#clear-history").addEventListener("click", clearHistory);
  $("#nav-toggle").addEventListener("click", () => {
    const open = $("#site-links").classList.toggle("open");
    $("#nav-toggle").setAttribute("aria-expanded", String(open));
  });
  bindPreference("#pref-robot", "robot", () => removeRobots());
  bindPreference("#pref-trace", "trace", rerenderChat);
  window.addEventListener("hashchange", route);
  document.addEventListener("visibilitychange", verifySession);
}

function bindPreference(selector, key, afterChange) {
  const input = $(selector);
  input.checked = state.preferences[key];
  input.addEventListener("change", () => {
    state.preferences[key] = input.checked;
    storage.write("localStorage", "nexus-preferences", state.preferences);
    afterChange();
    toast("Preference saved.");
  });
}

let expiring = false;

function expireSession() {
  if (expiring || !state.user) {
    return;
  }
  expiring = true;
  storage.write("sessionStorage", "nexus-intended", window.location.hash);
  reload("#/login", "Your session has ended. Sign in again.");
}

async function verifySession() {
  if (document.hidden || !state.user) {
    return;
  }
  try {
    const user = await api.me();
    if (user.id !== state.user.id) {
      reload("#/app/overview");
    }
  } catch (error) {
    if (error.status === 401) {
      expireSession();
    }
  }
}

async function start() {
  hydrateIcons();
  storage.remove("sessionStorage", "nexus-messages");
  $$(".example-list").forEach((element) => (element.innerHTML = examplesHtml()));
  onSessionExpired(expireSession);
  bindEvents();
  try {
    state.user = await api.me();
  } catch (error) {
    state.user = null;
    if (error.status !== 401) {
      toast(error.message, "error");
    }
  }
  renderUser();
  route();
}

start();
