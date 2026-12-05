import { api } from "./api.js";
import { icon } from "./icons.js";
import { escapeHtml } from "./markdown.js";
import { $, $$, formatDate, formatTime, guard, initials, openDialog, showRobot, state, storage, toast } from "./ui.js";

const AUTH_PAGES = {
  login: ["Welcome back", "Sign in to continue to your workspace."],
  signup: ["Create your account", "Your chats and documents stay private to this account."],
  forgot: ["Reset your password", "NEXUS AI sends no email. Use the recovery code you saved when you created the account."],
  recovery: ["Save your recovery code", "It is the only way to reset a forgotten password, and it is shown only now."],
};

const pending = { code: null, next: null };

export const isAuthRoute = (hash) => ["#/login", "#/signup", "#/forgot", "#/recovery"].includes(hash);

export function reload(hash, notice) {
  if (notice) {
    storage.write("sessionStorage", "nexus-notice", notice);
  }
  window.history.replaceState(null, "", `${window.location.pathname}${hash}`);
  window.location.reload();
}

export function renderUser() {
  const user = state.user;
  $$("[data-guest]").forEach((element) => (element.hidden = Boolean(user)));
  $$("[data-member]").forEach((element) => (element.hidden = !user));
  $$("[data-initials]").forEach((element) => (element.textContent = user ? initials(user.full_name) : ""));
  $$("[data-first-name]").forEach((element) => (element.textContent = user ? user.full_name.split(" ")[0] : ""));
}

function afterSignIn() {
  const intended = storage.read("sessionStorage", "nexus-intended", null);
  storage.remove("sessionStorage", "nexus-intended");
  return intended?.startsWith("#/app") ? intended : "#/app/overview";
}

export function showAuth(hash) {
  const page = hash.slice(2);
  if (page === "recovery" && !pending.code) {
    window.location.replace(state.user ? "#/app/overview" : "#/login");
    return;
  }
  if (state.user && page !== "recovery") {
    window.location.replace("#/app/overview");
    return;
  }
  const [title, subtitle] = AUTH_PAGES[page];
  $("#auth-title").textContent = title;
  $("#auth-subtitle").textContent = subtitle;
  $$("[data-auth-page]").forEach((element) => (element.hidden = element.dataset.authPage !== page));
  $$("#auth form").forEach((form) => {
    form.reset();
    clearErrors(form);
    $$("input[data-password]", form).forEach((input) => (input.type = "password"));
  });
  $("#recovery-code").textContent = pending.code || "";
  const notice = storage.read("sessionStorage", "nexus-notice", null);
  storage.remove("sessionStorage", "nexus-notice");
  $("#auth-notice").hidden = !notice;
  $("#auth-notice").textContent = notice || "";
  showRobot("auth-robot");
  $(`[data-auth-page="${page}"] input`)?.focus();
}

function clearErrors(form) {
  $$(".field-error", form).forEach((element) => element.remove());
  $$("[aria-invalid]", form).forEach((input) => input.removeAttribute("aria-invalid"));
  const summary = $(".form-error", form);
  if (summary) {
    summary.hidden = true;
  }
}

function showErrors(form, fields, message) {
  const placed = Object.entries(fields).filter(([name, text]) => {
    const input = form.elements[name];
    if (!input) {
      return false;
    }
    input.setAttribute("aria-invalid", "true");
    const note = document.createElement("small");
    note.className = "field-error";
    note.textContent = text;
    input.closest("label").append(note);
    return true;
  });
  if (!placed.length) {
    const summary = $(".form-error", form);
    summary.textContent = message;
    summary.hidden = false;
  }
  $("[aria-invalid]", form)?.focus();
}

function validate(values) {
  const fields = {};
  if ("full_name" in values && values.full_name.trim().length < 2) {
    fields.full_name = "Enter your full name.";
  }
  if ("email" in values && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) {
    fields.email = "Enter a valid email address.";
  }
  if ("password" in values && !values.password) {
    fields.password = "Enter your password.";
  }
  const created = values.new_password ?? ("confirm_password" in values ? values.password : undefined);
  if (created !== undefined && (created.length < 8 || !/\p{L}/u.test(created) || !/\d/.test(created))) {
    fields["new_password" in values ? "new_password" : "password"] = "Use at least 8 characters with a letter and a number.";
  }
  if ("confirm_password" in values && values.confirm_password !== created) {
    fields.confirm_password = "The passwords do not match.";
  }
  if ("recovery_code" in values && !values.recovery_code.trim()) {
    fields.recovery_code = "Enter your recovery code.";
  }
  if ("current_password" in values && !values.current_password) {
    fields.current_password = "Enter your current password.";
  }
  return fields;
}

function readForm(form) {
  const values = {};
  [...form.elements].filter((input) => input.name).forEach((input) => {
    values[input.name] = input.type === "checkbox" ? input.checked : input.value;
  });
  return values;
}

async function submit(form, action) {
  const values = readForm(form);
  clearErrors(form);
  const fields = validate(values);
  if (Object.keys(fields).length) {
    showErrors(form, fields, "Check the highlighted fields.");
    return;
  }
  const button = $('button[type="submit"]', form);
  button.disabled = true;
  try {
    await action(values);
  } catch (error) {
    showErrors(form, error.fields || {}, error.message);
  }
  button.disabled = false;
}

function showCode(code, next) {
  pending.code = code;
  pending.next = next;
  window.location.hash = "#/recovery";
}

const AUTH_ACTIONS = {
  "login-form": async (values) => {
    state.user = await api.login(values);
    renderUser();
    window.location.hash = afterSignIn();
  },
  "signup-form": async (values) => {
    const created = await api.register(values);
    state.user = created.user;
    renderUser();
    showCode(created.recovery_code, afterSignIn());
  },
  "forgot-form": async (values) => {
    const result = await api.recover(values);
    state.user = null;
    renderUser();
    showCode(result.recovery_code, "#/login");
    toast("Password changed. Save your new recovery code.");
  },
  "profile-form": async (values) => {
    const account = await api.updateAccount(values);
    state.user = { ...state.user, full_name: account.full_name };
    renderUser();
    renderAccount(account);
    toast("Profile saved.");
  },
  "password-form": async (values) => {
    await api.changePassword(values);
    $("#password-form").reset();
    await loadAccount();
    toast("Password changed. Other sessions were signed out.");
  },
};

function renderAccount(account) {
  $("#account-name").textContent = account.full_name;
  $("#account-email").textContent = account.email;
  $("#profile-form").elements.full_name.value = account.full_name;
  const rows = [
    ["Full name", account.full_name],
    ["Email address", account.email],
    ["Account created", formatDate(account.created_at)],
    ["Last updated", formatTime(account.updated_at)],
    ["Conversations", account.conversation_count],
    ["Messages", account.message_count],
    ["Documents", account.document_count],
    ["Active sessions", account.active_sessions],
  ];
  $("#account-details").innerHTML = rows.map(([name, value]) => `<div><dt>${name}</dt><dd>${escapeHtml(value)}</dd></div>`).join("");
}

export async function loadAccount() {
  clearErrors($("#profile-form"));
  clearErrors($("#password-form"));
  $("#password-form").reset();
  $("#new-recovery").hidden = true;
  const account = await guard(api.account);
  if (account) {
    renderAccount(account);
  }
}

async function logout() {
  const done = await guard(async () => {
    await api.logout();
    return true;
  });
  if (done) {
    reload("#/login", "You have signed out.");
  }
}

function replaceRecoveryCode() {
  openDialog({
    title: "New recovery code",
    message: "Your previous recovery code stops working. Enter your password to continue.",
    confirmLabel: "Generate code",
    field: { label: "Password", type: "password" },
    onConfirm: async (password) => {
      const result = await api.newRecoveryCode(password);
      $("#new-recovery").hidden = false;
      $("#new-recovery code").textContent = result.recovery_code;
    },
  });
}

function deleteAccount() {
  openDialog({
    title: "Delete your account",
    message: "This permanently deletes your profile, conversations, history and uploaded documents. It cannot be undone. Enter your password to confirm.",
    confirmLabel: "Delete my account",
    danger: true,
    field: { label: "Password", type: "password" },
    onConfirm: async (password) => {
      await api.deleteAccount(password);
      reload("#/signup", "Your account was deleted.");
    },
  });
}

export async function handleAuthClick(target) {
  if (target.dataset.toggle) {
    const input = $(`#${target.dataset.toggle}`);
    const reveal = input.type === "password";
    input.type = reveal ? "text" : "password";
    target.innerHTML = icon(reveal ? "eye-off" : "eye");
    target.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
  } else if ("logout" in target.dataset) {
    await logout();
  } else if (target.id === "copy-recovery" || target.id === "copy-new-recovery") {
    const source = target.id === "copy-recovery" ? $("#recovery-code") : $("#new-recovery code");
    await guard(async () => {
      await navigator.clipboard.writeText(source.textContent);
      toast("Recovery code copied.");
    });
  } else if (target.id === "recovery-continue") {
    const next = pending.next;
    pending.code = null;
    window.location.hash = next;
  } else if (target.id === "regenerate-code") {
    replaceRecoveryCode();
  } else if (target.id === "delete-account") {
    deleteAccount();
  } else {
    return false;
  }
  return true;
}

export function bindAuth() {
  Object.entries(AUTH_ACTIONS).forEach(([id, action]) => {
    $(`#${id}`).addEventListener("submit", (event) => submit(event.target, action));
  });
}
