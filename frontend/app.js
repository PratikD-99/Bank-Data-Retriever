"use strict";

// Address of the backend. Start it with: uvicorn app.api.main:app --port 8000
const API_URL = "http://127.0.0.1:8000";

const EXAMPLES = [
  "How many clients are there?",
  "Who is the best client?",
  "What is the average loan amount per region?",
  "Who is the best employee?",
];

const log = document.getElementById("log");
const form = document.getElementById("form");
const input = document.getElementById("input");
const sendBtn = document.getElementById("send");
let sessionId = null;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;   // textContent only: server data is never parsed as HTML
  return node;
}

function add(role, ...children) {
  const row = el("div", "msg " + role);
  children.forEach((c) => row.appendChild(c));
  log.appendChild(row);
  log.scrollTop = log.scrollHeight;
  return row;
}

function cell(value) {
  if (value === null) return "—";
  if (typeof value === "number" && !Number.isInteger(value)) {
    return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
  }
  return String(value);
}

function buildTable(columns, rows) {
  const table = el("table");
  const head = el("tr");
  columns.forEach((c) => head.appendChild(el("th", null, c)));
  table.appendChild(el("thead")).appendChild(head);
  const body = el("tbody");
  rows.forEach((row) => {
    const tr = el("tr");
    row.forEach((v) => tr.appendChild(el("td", null, cell(v))));
    body.appendChild(tr);
  });
  table.appendChild(body);
  const wrap = el("div", "table-wrap");
  wrap.appendChild(table);
  return wrap;
}

function renderReply(reply) {
  if (reply.type === "result") {
    const parts = [el("p", null, reply.message)];
    if (reply.sql) {
      const details = el("details");
      details.appendChild(el("summary", null, "SQL used"));
      details.appendChild(el("pre", null, reply.sql));
      parts.push(details);
    }
    if (reply.rows.length) {
      parts.push(buildTable(reply.columns, reply.rows));
      const more = reply.truncated ? " (more rows exist; showing the first ones)" : "";
      parts.push(el("p", "note", `${reply.rows.length} row(s)${more}`));
    } else {
      parts.push(el("p", "note", "No rows returned."));
    }
    add("bot", ...parts);
  } else if (reply.type === "clarify") {
    add("bot", el("span", "tag clarify", "Needs more detail"), el("p", null, reply.message));
  } else if (reply.type === "unanswerable") {
    add("bot", el("span", "tag warn", "Not in this data"), el("p", null, reply.message));
  } else {
    add("bot", el("span", "tag err", "Error"), el("p", null, reply.message));
  }
}

function showError(message) {
  add("bot", el("span", "tag err", "Error"), el("p", null, message));
}

function setBusy(busy) {
  input.disabled = busy;
  sendBtn.disabled = busy;
  if (!busy) input.focus();
}

async function send(text) {
  add("user", el("p", null, text));
  setBusy(true);
  const typing = add("bot", el("span", "typing", "Thinking…"));
  try {
    const res = await fetch(`${API_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, session_id: sessionId }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 404) {
      sessionId = null;
      showError("That conversation expired, so a new one will start. Please ask again.");
    } else if (!res.ok) {
      const detail = Array.isArray(data.detail) ? "Please enter a message of up to 1000 characters." : data.detail;
      showError(detail || `The server returned an error (${res.status}).`);
    } else {
      sessionId = data.session_id;
      renderReply(data.reply);
    }
  } catch (err) {
    showError(`Cannot reach the backend at ${API_URL}. Is it running?`);
  } finally {
    typing.remove();
    setBusy(false);
  }
}

function showWelcome() {
  const chips = el("div", "chips");
  EXAMPLES.forEach((q) => {
    const b = el("button", null, q);
    b.type = "button";
    b.addEventListener("click", () => send(q));
    chips.appendChild(b);
  });
  add("bot", el("p", null, "Hi! Ask me about clients, accounts, loans, cards or transactions. Try one of these:"), chips);
}

async function newChat() {
  if (sessionId) {
    fetch(`${API_URL}/sessions/${sessionId}`, { method: "DELETE" }).catch(() => {});
  }
  sessionId = null;
  log.replaceChildren();
  showWelcome();
  input.focus();
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  send(text);
});
document.getElementById("new-chat").addEventListener("click", newChat);

showWelcome();
