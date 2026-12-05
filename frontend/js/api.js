let sessionExpiredHandler = () => {};

export function onSessionExpired(handler) {
  sessionExpiredHandler = handler;
}

export class ApiError extends Error {
  constructor(message, status = 0, fields = {}) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}

const OFFLINE = "The NEXUS AI server is not reachable. Check that it is still running.";

function toError(status, body) {
  const detail = body?.detail;
  if (Array.isArray(detail)) {
    const fields = Object.fromEntries(detail.map((item) => [item.field, item.msg]));
    return new ApiError(detail.map((item) => item.msg).join(" "), status, fields);
  }
  return new ApiError(detail || `Request failed with status ${status}.`, status);
}

async function send(path, options) {
  let response;
  try {
    response = await fetch(path, { credentials: "same-origin", ...options });
  } catch {
    throw new ApiError(OFFLINE);
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/api/auth/")) {
      sessionExpiredHandler();
    }
    throw toError(response.status, await response.json().catch(() => null));
  }
  return response;
}

async function request(path, options = {}) {
  const response = await send(path, options);
  return response.status === 204 ? null : response.json();
}

const withBody = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const post = (path, body = {}) => request(path, withBody("POST", body));
const remove = (path) => request(path, { method: "DELETE" });
const conversationPath = (id) => `/api/conversations/${encodeURIComponent(id)}`;

export const api = {
  me: () => request("/api/auth/me"),
  login: (body) => post("/api/auth/login", body),
  register: (body) => post("/api/auth/register", body),
  recover: (body) => post("/api/auth/recover", body),
  logout: () => post("/api/auth/logout"),
  account: () => request("/api/account"),
  updateAccount: (body) => request("/api/account", withBody("PATCH", body)),
  changePassword: (body) => post("/api/account/password", body),
  newRecoveryCode: (password) => post("/api/account/recovery-code", { password }),
  deleteAccount: (password) => post("/api/account/delete", { password }),
  health: () => request("/api/health"),
  overview: () => request("/api/overview"),
  conversations: () => request("/api/conversations"),
  createConversation: () => post("/api/conversations"),
  conversation: (id) => request(conversationPath(id)),
  renameConversation: (id, title) => request(conversationPath(id), withBody("PATCH", { title })),
  deleteConversation: (id) => remove(conversationPath(id)),
  clearConversation: (id) => remove(`${conversationPath(id)}/messages`),
  tools: () => request("/api/tools"),
  agents: () => request("/api/agents"),
  history: () => request("/api/history"),
  clearHistory: () => remove("/api/history"),
  documents: () => request("/api/documents"),
  deleteDocument: (name) => remove(`/api/documents/${encodeURIComponent(name)}`),
  runTool: (name, args) => post(`/api/tools/${encodeURIComponent(name)}/run`, { arguments: args }),
};

async function readStream(path, body, onEvent) {
  const response = await send(path, withBody("POST", body));
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result = null;
  const handle = (line) => {
    if (!line.trim()) {
      return;
    }
    const message = JSON.parse(line);
    if (message.type === "event") {
      onEvent(message.event);
    } else if (message.type === "result") {
      result = message.result;
    } else {
      throw new ApiError(message.detail);
    }
  };
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const lines = buffer.split("\n");
    buffer = lines.pop();
    lines.forEach(handle);
    if (done) {
      break;
    }
  }
  handle(buffer);
  if (!result) {
    throw new ApiError("The connection closed before the workflow finished.");
  }
  return result;
}

export const streamChat = (body, onEvent) => readStream("/api/chat/stream", body, onEvent);

export const streamRetry = (id, onEvent) => readStream(`${conversationPath(id)}/retry/stream`, {}, onEvent);

export function uploadDocument(file, onProgress) {
  return new Promise((resolve, reject) => {
    const upload = new XMLHttpRequest();
    const form = new FormData();
    form.append("file", file);
    upload.open("POST", "/api/upload");
    upload.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    upload.onload = () => {
      let body = null;
      try {
        body = JSON.parse(upload.responseText);
      } catch {
        body = null;
      }
      if (upload.status >= 200 && upload.status < 300) {
        resolve(body);
        return;
      }
      if (upload.status === 401) {
        sessionExpiredHandler();
      }
      reject(toError(upload.status, body));
    };
    upload.onerror = () => reject(new ApiError("Upload failed. The server is not reachable."));
    upload.send(form);
  });
}
