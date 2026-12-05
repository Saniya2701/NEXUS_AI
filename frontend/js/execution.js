import { icon } from "./icons.js";
import { escapeHtml } from "./markdown.js";
import { emptyState } from "./ui.js";

export const AGENTS = [
  ["research", "Research Agent", "brain-circuit"],
  ["execution", "Execution Agent", "workflow"],
  ["response", "Response Agent", "messages-square"],
];

export const ACTOR_ICONS = {
  orchestrator: "route",
  research: "brain-circuit",
  execution: "workflow",
  mcp: "plug",
  "tool:web_search": "globe",
  "tool:calculator": "calculator",
  "tool:file_reader": "file-text",
  response: "messages-square",
};

export const statusBadge = (status) => `<span class="badge ${status}">${status}</span>`;

export function latestByActor(events) {
  const latest = new Map();
  events.forEach((event) => {
    latest.delete(event.actor);
    latest.set(event.actor, event);
  });
  return [...latest.values()];
}

export function eventRow(event) {
  const marker = event.status === "running" ? icon("loader-circle", "icon spin") : icon(ACTOR_ICONS[event.actor] || "info");
  return `<li class="step ${event.status}"><span class="step-icon">${marker}</span><div><strong>${escapeHtml(event.title)}</strong><p>${escapeHtml(event.message)}</p></div><time>${event.elapsed_ms} ms</time></li>`;
}

export function pipelineHtml(run, compact = true) {
  const events = run?.events || [];
  if (!events.length) {
    return emptyState("Send a request to see the agents work.");
  }
  const rows = compact ? latestByActor(events) : events;
  return `<ol class="steps${compact ? " compact" : ""}">${rows.map(eventRow).join("")}</ol>`;
}

export function agentStatusHtml(run) {
  return AGENTS.map(([key, name, glyph]) => {
    const event = run?.events.filter((item) => item.actor === key).at(-1);
    const info = run?.agents?.find((agent) => agent.name === name);
    const detail = info ? `Source: ${info.reasoning_source}, ${info.duration_ms} ms` : event?.message || "Ready for a request";
    return `<div class="row"><span class="row-icon">${icon(glyph)}</span><div><strong>${name}</strong><small>${escapeHtml(detail)}</small></div>${statusBadge(event?.status || "idle")}</div>`;
  }).join("");
}

function toolDetail(execution) {
  if (execution.status === "error") {
    return execution.error;
  }
  const data = execution.result || {};
  if (execution.tool === "calculator") {
    return `${data.expression} = ${data.result}`;
  }
  if (execution.tool === "web_search") {
    return `${data.result_count} results for "${data.query}"`;
  }
  return `${data.filename}, ${data.total_characters} characters`;
}

const toolRow = (tool, title, detail, status) => `<div class="row"><span class="row-icon">${icon(ACTOR_ICONS[`tool:${tool}`] || "wrench")}</span><div><strong>${escapeHtml(title)}</strong><small>${escapeHtml(detail)}</small></div>${statusBadge(status)}</div>`;

export function toolActivityHtml(run) {
  if (run?.tools?.length) {
    return run.tools.map((execution) => toolRow(execution.tool, execution.tool, toolDetail(execution), execution.status)).join("");
  }
  const live = latestByActor(run?.events || []).filter((event) => event.actor.startsWith("tool:"));
  return live.length
    ? live.map((event) => toolRow(event.actor.slice(5), event.title, event.message, event.status)).join("")
    : emptyState("No tools used in this workflow.");
}

export function warningList(warnings = []) {
  return warnings.length ? `<ul class="warnings">${warnings.map((warning) => `<li>${icon("triangle-alert")}<span>${escapeHtml(warning)}</span></li>`).join("")}</ul>` : "";
}
