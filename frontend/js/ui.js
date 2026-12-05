import { icon } from "./icons.js";
import { escapeHtml } from "./markdown.js";
import { mountRobot } from "./robot.js";

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

export const storage = {
  read(store, key, fallback) {
    try {
      return JSON.parse(window[store].getItem(key)) ?? fallback;
    } catch {
      return fallback;
    }
  },
  write(store, key, value) {
    try {
      window[store].setItem(key, JSON.stringify(value));
    } catch {
      return;
    }
  },
  remove(store, key) {
    try {
      window[store].removeItem(key);
    } catch {
      return;
    }
  },
};

export const state = {
  user: null,
  view: null,
  health: null,
  preferences: { robot: true, trace: true, ...storage.read("localStorage", "nexus-preferences", {}) },
};

export function toast(message, kind = "info") {
  const element = document.createElement("div");
  element.className = `toast ${kind}`;
  element.innerHTML = `${icon(kind === "error" ? "triangle-alert" : "circle-check")}<span>${escapeHtml(message)}</span>`;
  $("#toasts").append(element);
  setTimeout(() => element.remove(), kind === "error" ? 7000 : 4000);
}

export async function guard(action) {
  try {
    return await action();
  } catch (error) {
    if (error.status !== 401) {
      toast(error.message, "error");
    }
    return null;
  }
}

export function openDialog({ title, message, confirmLabel, danger = false, field = null, onConfirm }) {
  const dialog = $("#dialog");
  const form = $("form", dialog);
  const input = $("#dialog-input");
  const error = $("#dialog-error");
  const confirm = $("#dialog-confirm");
  $("#dialog-title").textContent = title;
  $("#dialog-message").textContent = message;
  confirm.textContent = confirmLabel;
  confirm.className = `button small ${danger ? "danger" : "primary"}`;
  confirm.disabled = false;
  error.hidden = true;
  $("#dialog-field").hidden = !field;
  input.required = Boolean(field);
  input.type = field?.type || "text";
  input.value = field?.value || "";
  input.maxLength = field?.maxLength || 128;
  input.autocomplete = field?.type === "password" ? "current-password" : "off";
  $("#dialog-label").textContent = field?.label || "";
  form.onsubmit = async (event) => {
    event.preventDefault();
    event.stopPropagation();
    confirm.disabled = true;
    try {
      await onConfirm(input.value);
      dialog.close();
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
      confirm.disabled = false;
    }
  };
  $("#dialog-cancel").onclick = () => dialog.close();
  dialog.onclose = () => (input.value = "");
  dialog.showModal();
  if (field) {
    input.select();
  }
}

export const emptyState = (text) => `<p class="empty">${escapeHtml(text)}</p>`;

export const formatTime = (value) => new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

export const formatDate = (value) => new Date(value).toLocaleDateString([], { dateStyle: "long" });

export function relativeTime(value) {
  const seconds = Math.max(0, (Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) {
    return "Just now";
  }
  if (seconds < 3600) {
    return `${Math.floor(seconds / 60)} min ago`;
  }
  if (seconds < 86400) {
    return `${Math.floor(seconds / 3600)} h ago`;
  }
  return new Date(value).toLocaleDateString([], { day: "numeric", month: "short" });
}

export const initials = (name) => name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => [...part][0].toUpperCase()).join("");

const robots = new Map();
const robotQueue = [];
let robotTimer = null;

const ROBOT_CAPTIONS = { idle: "Ready", thinking: "Thinking", executing: "Running tools", completed: "Completed", error: "Needs attention" };

export async function showRobot(id, options = {}) {
  if (robots.has(id)) {
    return;
  }
  robots.set(id, null);
  const robot = await mountRobot($(`#${id}`), { ...options, disabled: !state.preferences.robot });
  if (!robots.has(id)) {
    robot.destroy();
    return;
  }
  robots.set(id, robot);
}

export function removeRobots(keep) {
  for (const [id, robot] of robots) {
    if (id !== keep) {
      robot?.destroy();
      robots.delete(id);
    }
  }
}

export function queueRobot(mode, tool = null, hold = 550) {
  robotQueue.push({ mode, tool, hold });
  if (!robotTimer) {
    advanceRobot();
  }
}

export function resetRobot(mode = "idle") {
  clearTimeout(robotTimer);
  robotTimer = null;
  robotQueue.length = 0;
  queueRobot(mode, null, 0);
}

function advanceRobot() {
  const next = robotQueue.shift();
  if (!next) {
    robotTimer = null;
    return;
  }
  robots.forEach((robot) => robot?.setState(next.mode, next.tool));
  $("#robot-caption").textContent = next.tool ? `Running ${next.tool.replace("_", " ")}` : ROBOT_CAPTIONS[next.mode];
  robotTimer = setTimeout(advanceRobot, next.hold);
}

export function reactToEvent(event) {
  if (event.status !== "running") {
    return;
  }
  if (event.actor.startsWith("tool:")) {
    queueRobot("executing", event.actor.slice(5), 900);
  } else if (event.actor === "mcp" || event.actor === "execution") {
    queueRobot("executing");
  } else {
    queueRobot("thinking");
  }
}

export function finishRobot(status) {
  queueRobot(status === "failed" ? "error" : "completed", null, 2600);
  queueRobot("idle", null, 0);
}
