import { api, streamChat, streamRetry } from "./api.js";
import { eventRow, pipelineHtml, statusBadge, toolActivityHtml, ACTOR_ICONS, warningList } from "./execution.js";
import { icon } from "./icons.js";
import { escapeHtml, renderMarkdown } from "./markdown.js";
import {
  $, $$, emptyState, finishRobot, formatTime, guard, openDialog, queueRobot, reactToEvent, relativeTime,
  resetRobot, state, toast,
} from "./ui.js";

export const EXAMPLES = [
  ["calculator", "Calculate 15% of 25000."],
  ["search", "Find recent information about AI agents."],
  ["file-text", "Read my uploaded document and summarize it."],
  ["route", "Research the benefits of Python and calculate 20% of 5000."],
  ["message-square", "Hello, how are you?"],
];

const POLL_MILLISECONDS = 1500;

const chat = {
  list: [],
  activeId: null,
  conversation: null,
  runs: new Map(),
  failures: new Map(),
  drafts: new Map(),
  attachment: null,
  loadToken: 0,
  pollTimer: null,
};

const chatPath = (id) => `#/app/assistant${id ? `/${id}` : ""}`;
const onAssistant = () => state.view === "assistant";
const isActive = (id) => onAssistant() && chat.activeId === id;

export function examplesHtml() {
  return EXAMPLES.map(([glyph, text]) => `<button type="button" class="example" data-example="${escapeHtml(text)}">${icon(glyph)}<span>${escapeHtml(text)}</span></button>`).join("");
}

async function refreshList() {
  const list = await guard(api.conversations);
  if (list) {
    chat.list = list;
    renderList();
  }
  return list;
}

function renderList() {
  const query = $("#chat-search").value.trim().toLowerCase();
  const items = chat.list.filter((item) => item.title.toLowerCase().includes(query));
  $("#conversation-list").innerHTML = items.length
    ? items.map((item) => {
      const working = chat.runs.has(item.id) ? "Working" : relativeTime(item.updated_at);
      const title = escapeHtml(item.title);
      return `<li class="conversation${item.id === chat.activeId ? " active" : ""}"><a href="${chatPath(item.id)}" ${item.id === chat.activeId ? 'aria-current="page"' : ""}><strong title="${title}">${title}</strong><small>${working}, ${item.message_count} message${item.message_count === 1 ? "" : "s"}</small></a><button type="button" data-rename="${item.id}" title="Rename" aria-label="Rename ${title}">${icon("pencil")}</button><button type="button" data-remove-chat="${item.id}" title="Delete" aria-label="Delete ${title}">${icon("trash-2")}</button></li>`;
    }).join("")
    : `<li>${emptyState(chat.list.length ? "No chat matches your search." : "No conversations yet.")}</li>`;
}

function saveDraft() {
  chat.drafts.set(chat.activeId || "", { text: $("#prompt").value, attachment: chat.attachment });
}

function restoreDraft() {
  const draft = chat.drafts.get(chat.activeId || "") || { text: "", attachment: null };
  $("#prompt").value = draft.text;
  setAttachment(draft.attachment);
  resizePrompt();
}

export async function openAssistant(requestedId) {
  const token = ++chat.loadToken;
  clearTimeout(chat.pollTimer);
  const list = await refreshList();
  if (token !== chat.loadToken || !list) {
    return;
  }
  let id = requestedId;
  if (!id) {
    id = list.some((item) => item.id === chat.activeId) ? chat.activeId : list[0]?.id || null;
    if (id) {
      window.history.replaceState(null, "", chatPath(id));
    }
  }
  if (id && !list.some((item) => item.id === id)) {
    toast("That conversation does not exist.", "error");
    window.location.hash = chatPath(null);
    chat.activeId = null;
    return;
  }
  if (id !== chat.activeId) {
    saveDraft();
    chat.activeId = id;
    chat.conversation = null;
    restoreDraft();
    resetRobot(chat.runs.has(id) ? "thinking" : "idle");
  }
  renderList();
  $("#chat-sidebar").classList.remove("open");
  renderChat();
  await loadConversation(id, token);
}

async function loadConversation(id, token = chat.loadToken) {
  if (!id) {
    chat.conversation = null;
    renderChat();
    return;
  }
  const conversation = await guard(() => api.conversation(id));
  if (!conversation || token !== chat.loadToken || chat.activeId !== id) {
    return;
  }
  chat.conversation = conversation;
  renderChat();
  clearTimeout(chat.pollTimer);
  if (conversation.pending && !chat.runs.has(id)) {
    chat.pollTimer = setTimeout(() => isActive(id) && loadConversation(id, token), POLL_MILLISECONDS);
  }
}

function currentRun() {
  return chat.runs.get(chat.activeId) || chat.conversation?.messages.findLast((message) => message.result)?.result || null;
}

function renderMission() {
  const run = currentRun();
  $("[data-chat-pipeline]").innerHTML = pipelineHtml(run);
  $("[data-chat-tools]").innerHTML = toolActivityHtml(run);
}

function messageMeta(result) {
  if (!result) {
    return "";
  }
  const warnings = warningList(result.warnings);
  if (!state.preferences.trace) {
    return warnings;
  }
  const badges = result.tools.map((tool) => `<span class="tool-badge ${tool.status}">${icon(ACTOR_ICONS[`tool:${tool.tool}`])}${tool.tool}</span>`).join("");
  const agents = result.agents.filter((agent) => agent.status !== "skipped").map((agent) => `<span class="tool-badge">${escapeHtml(agent.name)}</span>`).join("");
  const raw = result.tools.length ? `<pre>${escapeHtml(JSON.stringify(result.tools, null, 2).slice(0, 6000))}</pre>` : "";
  return `${warnings}<div class="meta">${statusBadge(result.status)}<span class="tool-badge">${result.mode} mode</span>${agents}${badges}<span class="duration">${result.duration_ms} ms</span></div><details class="trace"><summary>Execution trace and raw tool results</summary><ol class="steps compact">${result.events.map(eventRow).join("")}</ol>${raw}</details>`;
}

const retryButton = () => `<button type="button" class="button subtle small retry" data-retry-chat>${icon("rotate-ccw")}Retry</button>`;

const stamp = (value) => `<time datetime="${value}">${formatTime(value)}</time>`;

const AVATAR = `<img class="avatar" src="/static/assets/logo.svg" alt="">`;

function messageHtml(message, isLast) {
  if (message.role === "user") {
    const file = message.document ? `<small>${icon("file-text")}${escapeHtml(message.document)}</small>` : "";
    return `<article class="message user"><div class="stack"><div class="bubble"><p>${escapeHtml(message.content)}</p>${file}</div>${stamp(message.created_at)}</div></article>`;
  }
  const retry = isLast && message.result?.status !== "completed" ? retryButton() : "";
  return `<article class="message assistant">${AVATAR}<div class="stack"><div class="bubble"><div class="markdown">${renderMarkdown(message.content)}</div>${messageMeta(message.result)}${retry}<button type="button" class="copy" data-copy="${message.id}" title="Copy reply" aria-label="Copy reply">${icon("copy")}</button></div>${stamp(message.created_at)}</div></article>`;
}

function pendingHtml(run) {
  const latest = run?.events.at(-1);
  const text = latest ? `${latest.title}: ${latest.message}` : "The agents are working on your request.";
  return `<article class="message assistant pending">${AVATAR}<div class="stack"><div class="bubble"><div class="typing"><i></i><i></i><i></i></div><p>${escapeHtml(text)}</p></div></div></article>`;
}

const errorHtml = (text) => `<article class="message assistant error">${AVATAR}<div class="stack"><div class="bubble"><p>${escapeHtml(text)}</p>${retryButton()}</div></div></article>`;

function welcomeHtml() {
  const name = escapeHtml(state.user.full_name.split(" ")[0]);
  return `<div class="chat-empty"><img src="/static/assets/logo.svg" alt=""><h2>What should the agents work on, ${name}?</h2><p>This is a new conversation. Pick an example or write your own request.</p><div class="examples">${examplesHtml()}</div></div>`;
}

function renderChat() {
  if (!onAssistant()) {
    return;
  }
  const id = chat.activeId;
  const summary = chat.conversation || chat.list.find((item) => item.id === id);
  $("#chat-title").textContent = summary?.title || "New chat";
  const run = chat.runs.get(id);
  const busy = Boolean(run || chat.conversation?.pending);
  $("#send-button").disabled = busy;
  $$("[data-chat-action]").forEach((button) => (button.disabled = !id || (busy && button.dataset.chatAction === "clear")));
  const box = $("#messages");
  if (id && !chat.conversation && !run) {
    box.innerHTML = emptyState("Loading conversation.");
    renderMission();
    return;
  }
  const messages = [...(chat.conversation?.messages || [])];
  if (run?.question && !messages.some((message) => message.role === "user" && message.id > run.after)) {
    messages.push(run.question);
  }
  const failure = chat.failures.get(id);
  if (failure?.question && !messages.some((message) => message.role === "user" && message.id > failure.after)) {
    messages.push(failure.question);
  }
  if (!messages.length && !busy && !failure) {
    box.innerHTML = welcomeHtml();
    renderMission();
    return;
  }
  const last = messages.at(-1);
  let html = messages.map((message) => messageHtml(message, message === last && !busy && !failure)).join("");
  if (busy) {
    html += pendingHtml(run);
  } else if (failure) {
    html += errorHtml(failure.error);
  } else if (last?.role === "user") {
    html += errorHtml("No reply was saved for this message. Retry to run the agents again.");
  }
  box.innerHTML = html;
  const tail = box.lastElementChild;
  box.scrollTop = busy || tail.offsetHeight < box.clientHeight ? box.scrollHeight : tail.offsetTop - 12;
  renderMission();
}

const lastMessageId = () => chat.conversation?.messages.at(-1)?.id || 0;

async function runWorkflow(id, run, request) {
  chat.failures.delete(id);
  chat.runs.set(id, run);
  if (isActive(id)) {
    resetRobot("thinking");
    renderList();
    renderChat();
  }
  try {
    const result = await request((event) => {
      run.events.push(event);
      if (isActive(id)) {
        reactToEvent(event);
        renderChat();
      }
    });
    if (isActive(id)) {
      finishRobot(result.status);
    }
  } catch (error) {
    chat.failures.set(id, { error: error.message, question: run.question, after: run.after });
    if (isActive(id)) {
      finishRobot("failed");
    }
  }
  await refreshList();
  const conversation = chat.activeId === id ? await guard(() => api.conversation(id)) : null;
  chat.runs.delete(id);
  if (conversation && chat.activeId === id) {
    chat.conversation = conversation;
  }
  renderList();
  if (chat.activeId === id) {
    renderChat();
  }
}

async function createConversation() {
  const conversation = await guard(api.createConversation);
  if (conversation) {
    chat.list = [conversation, ...chat.list];
  }
  return conversation;
}

export async function startNewChat() {
  await refreshList();
  const blank = chat.list.find((item) => item.message_count === 0 && !chat.runs.has(item.id));
  const conversation = blank || (await createConversation());
  if (!conversation) {
    return;
  }
  chat.drafts.delete(conversation.id);
  if (window.location.hash === chatPath(conversation.id)) {
    await openAssistant(conversation.id);
  } else {
    window.location.hash = chatPath(conversation.id);
  }
  $("#prompt").focus();
}

async function sendTo(id, message, documentName) {
  const after = chat.conversation?.id === id ? lastMessageId() : 0;
  const question = { id: Number.MAX_SAFE_INTEGER, role: "user", content: message, document: documentName, created_at: new Date().toISOString() };
  const run = { events: [], agents: [], tools: [], question, after };
  await runWorkflow(id, run, (onEvent) => streamChat({ message, conversation_id: id, document: documentName }, onEvent));
}

function showConversation(conversation) {
  chat.loadToken += 1;
  saveDraft();
  chat.activeId = conversation.id;
  chat.conversation = { ...conversation, messages: [], pending: false };
  restoreDraft();
  renderList();
}

export async function sendInNewChat(message, documentName = null) {
  const conversation = await createConversation();
  if (!conversation) {
    return;
  }
  showConversation(conversation);
  window.location.hash = chatPath(conversation.id);
  await sendTo(conversation.id, message, documentName);
}

async function sendFromComposer(text) {
  const message = text.trim();
  if (!message) {
    return;
  }
  let id = chat.activeId;
  if (id && (chat.runs.has(id) || chat.conversation?.pending)) {
    toast("The agents are still working in this conversation.", "error");
    return;
  }
  if (id && !chat.conversation) {
    toast("The conversation is still loading.", "error");
    return;
  }
  const documentName = chat.attachment;
  if (!id) {
    const conversation = await createConversation();
    if (!conversation) {
      return;
    }
    showConversation(conversation);
    window.history.replaceState(null, "", chatPath(conversation.id));
    id = conversation.id;
  }
  $("#prompt").value = "";
  setAttachment(null);
  chat.drafts.delete(id);
  chat.drafts.delete("");
  resizePrompt();
  await sendTo(id, message, documentName);
}

async function retry() {
  const id = chat.activeId;
  if (!id || chat.runs.has(id)) {
    return;
  }
  const failure = chat.failures.get(id);
  const conversation = await guard(() => api.conversation(id));
  if (!conversation || chat.activeId !== id) {
    return;
  }
  chat.conversation = conversation;
  const unsent = failure?.question && !conversation.messages.some((message) => message.role === "user" && message.id > failure.after);
  if (unsent) {
    chat.failures.delete(id);
    await sendTo(id, failure.question.content, failure.question.document);
    return;
  }
  const lastQuestion = conversation.messages.findLastIndex((message) => message.role === "user");
  conversation.messages = conversation.messages.slice(0, lastQuestion + 1);
  await runWorkflow(id, { events: [], agents: [], tools: [], after: 0 }, (onEvent) => streamRetry(id, onEvent));
}

function renameChat(id) {
  const item = chat.list.find((entry) => entry.id === id);
  if (!item) {
    return;
  }
  openDialog({
    title: "Rename conversation",
    message: "Choose a title that helps you find this chat later.",
    confirmLabel: "Save title",
    field: { label: "Title", value: item.title, maxLength: 80 },
    onConfirm: async (title) => {
      const updated = await api.renameConversation(id, title);
      if (chat.conversation?.id === id) {
        chat.conversation.title = updated.title;
      }
      await refreshList();
      renderChat();
    },
  });
}

function deleteChat(id) {
  const item = chat.list.find((entry) => entry.id === id);
  if (!item) {
    return;
  }
  openDialog({
    title: "Delete conversation",
    message: `"${item.title}" and its messages and execution records will be permanently deleted.`,
    confirmLabel: "Delete",
    danger: true,
    onConfirm: async () => {
      await api.deleteConversation(id);
      chat.drafts.delete(id);
      chat.failures.delete(id);
      await refreshList();
      if (chat.activeId === id) {
        chat.activeId = null;
        chat.conversation = null;
        restoreDraft();
        if (window.location.hash === chatPath(null)) {
          await openAssistant(null);
        } else {
          window.location.hash = chatPath(null);
        }
      }
      toast("Conversation deleted.");
    },
  });
}

function clearChat(id) {
  openDialog({
    title: "Clear conversation",
    message: "All messages in this chat will be removed. The chat itself stays in your list.",
    confirmLabel: "Clear messages",
    danger: true,
    onConfirm: async () => {
      await api.clearConversation(id);
      chat.failures.delete(id);
      await refreshList();
      await loadConversation(id);
      toast("Conversation cleared.");
    },
  });
}

export function setAttachment(name) {
  chat.attachment = name;
  const element = $("#attachment");
  element.hidden = !name;
  element.innerHTML = name ? `${icon("file-text")}<span>${escapeHtml(name)}</span><button type="button" id="remove-attachment" aria-label="Remove document">${icon("x")}</button>` : "";
}

function resizePrompt() {
  const prompt = $("#prompt");
  prompt.style.height = "auto";
  if (prompt.scrollHeight) {
    prompt.style.height = `${Math.min(prompt.scrollHeight + 2, 140)}px`;
  }
}

export async function handleChatClick(target) {
  const data = target.dataset;
  if (data.rename) {
    renameChat(data.rename);
  } else if (data.removeChat) {
    deleteChat(data.removeChat);
  } else if (data.chatAction && chat.activeId) {
    const actions = { rename: renameChat, delete: deleteChat, clear: clearChat };
    actions[data.chatAction](chat.activeId);
  } else if ("retryChat" in data) {
    await retry();
  } else if (data.copy) {
    await guard(async () => {
      const message = chat.conversation.messages.find((item) => item.id === Number(data.copy));
      await navigator.clipboard.writeText(message.content);
      toast("Reply copied.");
    });
  } else if (data.example) {
    if (onAssistant() && !chat.conversation?.messages.length) {
      $("#prompt").value = data.example;
      await sendFromComposer(data.example);
    } else {
      await sendInNewChat(data.example);
    }
  } else if (target.id === "new-chat" || "chatNew" in data) {
    await startNewChat();
  } else if (target.id === "toggle-chats") {
    $("#chat-sidebar").classList.toggle("open");
  } else if (target.id === "remove-attachment") {
    setAttachment(null);
  } else {
    return false;
  }
  return true;
}

export function rerenderChat() {
  renderChat();
}

export function bindChat(upload) {
  const prompt = $("#prompt");
  $("#composer").addEventListener("submit", () => sendFromComposer(prompt.value));
  $("#chat-search").addEventListener("input", renderList);
  prompt.addEventListener("input", resizePrompt);
  prompt.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      sendFromComposer(prompt.value);
    }
  });
  prompt.addEventListener("focus", () => {
    if (!chat.runs.has(chat.activeId)) {
      queueRobot("thinking", null, 700);
      queueRobot("idle", null, 0);
    }
  });
  $("#attach-button").addEventListener("click", () => $("#attach-input").click());
  $("#attach-input").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    const target = chat.activeId;
    event.target.value = "";
    toast("Uploading document.");
    const info = await upload(file);
    if (info && chat.activeId === target) {
      setAttachment(info.filename);
      prompt.focus();
    }
  });
}
