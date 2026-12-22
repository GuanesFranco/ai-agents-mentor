const $ = (id) => document.getElementById(id);

const messagesEl = $("messages");
const inputEl = $("input");
const sendBtn = $("send");
const sidebarEl = $("sidebar");
const backdropEl = $("backdrop");
const openSidebarBtn = $("open-sidebar");
const collapseSidebarBtn = $("collapse-sidebar");
const settingsBtn = $("settings-btn");
const settingsPopover = $("settings-popover");
const chatListEl = $("chat-list");
const historyEmptyEl = $("history-empty");
const statusDot = $("status-dot");
const metaModelEl = $("meta-model");

const STORAGE_CHATS = "agents_mentor_chats_v1";
const STORAGE_ACTIVE = "agents_mentor_active_v1";
const STORAGE_STRATEGY = "agents_mentor_strategy_v1";

const STRATEGY_LABELS = {
  vector: "Vectorial",
  buffer: "Buffer",
  summary: "Resumen",
};

const SOURCE_LABELS = {
  OpenAI_PracticalGuideToBuildingAgents: "OpenAI · Building Agents",
  Anthropic_BuildingEffectiveAgents: "Anthropic · Effective Agents",
  Anthropic_ContextEngineering: "Anthropic · Context Engineering",
  Anthropic_HarnessesLongRunningAgents: "Anthropic · Agent Harnesses",
  Anthropic_WritingEffectiveTools: "Anthropic · Writing Tools",
  Anthropic_MultiAgentSystems: "Anthropic · Multi-Agent",
  Anthropic_AgentEvals: "Anthropic · Agent Evals",
  AgentSkills_Specification: "Agent Skills (SKILL.md)",
  AgentsMD_InstructionsStandard: "Estándar AGENTS.md",
  MCP_ArchitectureAndSecurity: "MCP & OWASP LLM Top 10",
};

const STARTERS = [
  "¿Qué diferencia hay entre un workflow y un agente de IA, y por dónde arranco?",
  "¿Cómo estructuro y configuro un archivo SKILL.md y un AGENTS.md desde cero?",
  "¿Qué es MCP (Model Context Protocol) y cómo se conecta con herramientas y memoria?",
];

const ICON_COPY =
  '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
const ICON_CHECK =
  '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6L9 17l-5-5"/></svg>';
const ICON_ARROW =
  '<svg class="starter-icon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>';
const ICON_TRASH =
  '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg>';

let chats = loadChats();
let activeStrategy = localStorage.getItem(STORAGE_STRATEGY) || "vector";
let activeChatId = localStorage.getItem(STORAGE_ACTIVE) || "";
let isBusy = false;

function loadChats() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_CHATS) || "[]");
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

function saveChats() {
  try {
    localStorage.setItem(STORAGE_CHATS, JSON.stringify(chats.slice(0, 30)));
    localStorage.setItem(STORAGE_ACTIVE, activeChatId);
  } catch {
    /* ignore quota errors */
  }
}

function createId() {
  return "s-" + Math.random().toString(36).slice(2, 12);
}

function getActiveChat() {
  return chats.find((c) => c.id === activeChatId) || null;
}

function ensureActiveChat(firstMessage) {
  let chat = getActiveChat();
  if (!chat) {
    const title = firstMessage.length > 44 ? `${firstMessage.slice(0, 44).trim()}…` : firstMessage;
    chat = { id: createId(), title, messages: [], updatedAt: Date.now() };
    chats.unshift(chat);
    activeChatId = chat.id;
  } else {
    chat.updatedAt = Date.now();
    chats = [chat, ...chats.filter((c) => c.id !== chat.id)];
  }
  saveChats();
  renderHistory();
  return chat;
}

function updateSendState() {
  sendBtn.disabled = isBusy || !inputEl.value.trim();
}

function setStrategy(val, persist = true) {
  if (!STRATEGY_LABELS[val]) return;
  activeStrategy = val;
  if (persist) localStorage.setItem(STORAGE_STRATEGY, val);
  document.querySelectorAll(".strategy-opt").forEach((btn) => {
    btn.setAttribute("aria-checked", String(btn.dataset.strategy === val));
  });
}

function togglePopover(force) {
  const show = force !== undefined ? force : settingsPopover.hidden;
  settingsPopover.hidden = !show;
  settingsBtn.setAttribute("aria-expanded", String(show));
}

function isMobile() {
  return window.matchMedia("(max-width: 860px)").matches;
}

function closeMobileSidebar() {
  sidebarEl.classList.remove("open");
  backdropEl.hidden = true;
  openSidebarBtn.setAttribute("aria-expanded", "false");
}

function openSidebar() {
  if (isMobile()) {
    sidebarEl.classList.add("open");
    backdropEl.hidden = false;
    openSidebarBtn.setAttribute("aria-expanded", "true");
  } else {
    document.body.classList.remove("sidebar-collapsed");
  }
}

function collapseSidebar() {
  if (isMobile()) {
    closeMobileSidebar();
  } else {
    document.body.classList.add("sidebar-collapsed");
  }
}

function escapeHtml(text) {
  return String(text || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatInline(escaped) {
  return escaped
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
}

function renderMarkdown(rawText) {
  const safe = escapeHtml(rawText);
  const codeBlocks = [];
  const withPlaceholders = safe.replace(/```[^\n`]*\n([\s\S]*?)```/g, (_, code) => {
    const idx = codeBlocks.length;
    codeBlocks.push(`<pre><code>${code.replace(/\n$/, "")}</code></pre>`);
    return `\n\u0000CODE_${idx}\u0000\n`;
  });

  const lines = withPlaceholders.split(/\r?\n/);
  const out = [];
  let listType = null;
  let para = [];

  const flushPara = () => {
    if (para.length) {
      out.push(`<p>${para.join("<br>")}</p>`);
      para = [];
    }
  };
  const closeList = () => {
    if (listType) {
      out.push(`</${listType}>`);
      listType = null;
    }
  };

  for (const line of lines) {
    const codeMatch = line.match(/^\u0000CODE_(\d+)\u0000$/);
    if (codeMatch) {
      flushPara();
      closeList();
      out.push(codeBlocks[Number(codeMatch[1])]);
      continue;
    }
    const trimmed = line.trim();
    if (!trimmed) {
      flushPara();
      closeList();
      continue;
    }
    const hMatch = trimmed.match(/^#{1,4}\s+(.+)$/);
    if (hMatch) {
      flushPara();
      closeList();
      out.push(`<strong class="md-h">${formatInline(hMatch[1])}</strong>`);
      continue;
    }
    const ulMatch = trimmed.match(/^[-*]\s+(.+)$/);
    if (ulMatch) {
      flushPara();
      if (listType !== "ul") {
        closeList();
        out.push("<ul>");
        listType = "ul";
      }
      out.push(`<li>${formatInline(ulMatch[1])}</li>`);
      continue;
    }
    const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
    if (olMatch) {
      flushPara();
      if (listType !== "ol") {
        closeList();
        out.push("<ol>");
        listType = "ol";
      }
      out.push(`<li>${formatInline(olMatch[1])}</li>`);
      continue;
    }
    closeList();
    para.push(formatInline(trimmed));
  }
  flushPara();
  closeList();
  return out.join("");
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatLatency(ms) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

function renderEmptyState() {
  messagesEl.innerHTML = "";
  const section = el("section", "empty");
  section.id = "empty";
  section.append(el("h1", "", "¿En qué te puedo ayudar hoy?"));
  const list = el("div", "starters");
  list.setAttribute("role", "list");
  STARTERS.forEach((prompt) => {
    const btn = el("button", "starter");
    btn.type = "button";
    btn.setAttribute("role", "listitem");
    btn.append(el("span", "", prompt));
    btn.insertAdjacentHTML("beforeend", ICON_ARROW);
    btn.addEventListener("click", () => ask(prompt));
    list.append(btn);
  });
  section.append(list);
  messagesEl.append(section);
}

function appendMessageNode(msg) {
  const empty = $("empty");
  if (empty) empty.remove();

  const row = el("div", `msg ${msg.role}${msg.error ? " error" : ""}`);
  const bubble = el("div", "bubble");
  const body = el("div", msg.role === "bot" ? "bot-content" : "");
  if (msg.role === "bot" && !msg.error) {
    body.innerHTML = renderMarkdown(msg.text);
  } else {
    body.textContent = msg.text;
  }
  bubble.append(body);

  if (msg.sources?.length) {
    const sourcesEl = el("div", "sources");
    msg.sources.forEach((src) => {
      const chip = el("span", "chip");
      const label = SOURCE_LABELS[src.document] || src.document;
      chip.append(el("span", "", label), el("span", "chip-page", `p. ${src.page}`));
      sourcesEl.append(chip);
    });
    bubble.append(sourcesEl);
  }

  if (msg.role === "bot" && !msg.error) {
    const footer = el("div", "msg-footer");
    const stats = el("div", "stats");
    (msg.metaItems || []).forEach((item) => stats.append(el("span", "", item)));
    footer.append(stats);

    const copyBtn = el("button", "copy-btn");
    copyBtn.type = "button";
    copyBtn.innerHTML = `${ICON_COPY}<span>Copiar</span>`;
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(msg.text);
        copyBtn.classList.add("copied");
        copyBtn.innerHTML = `${ICON_CHECK}<span>Copiado</span>`;
        setTimeout(() => {
          copyBtn.classList.remove("copied");
          copyBtn.innerHTML = `${ICON_COPY}<span>Copiar</span>`;
        }, 1800);
      } catch {
        copyBtn.textContent = "No disponible";
      }
    });
    footer.append(copyBtn);
    bubble.append(footer);
  }

  row.append(bubble);
  messagesEl.append(row);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return row;
}

function addSkeleton() {
  const empty = $("empty");
  if (empty) empty.remove();
  const row = el("div", "msg bot");
  const bubble = el("div", "bubble");
  const wrap = el("div", "skeleton-wrap");
  wrap.setAttribute("aria-label", "Generando respuesta");
  wrap.append(
    el("div", "skeleton-line w-92"),
    el("div", "skeleton-line w-76"),
    el("div", "skeleton-line w-48"),
  );
  bubble.append(wrap);
  row.append(bubble);
  messagesEl.append(row);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return row;
}

function renderActiveChat() {
  const chat = getActiveChat();
  if (!chat || !chat.messages.length) {
    renderEmptyState();
    return;
  }
  messagesEl.innerHTML = "";
  chat.messages.forEach(appendMessageNode);
}

function renderHistory() {
  chatListEl.innerHTML = "";
  historyEmptyEl.hidden = chats.length > 0;
  chats.forEach((chat) => {
    const li = el("li", `chat-item${chat.id === activeChatId ? " active" : ""}`);
    const openBtn = el("button", "chat-open", chat.title);
    openBtn.type = "button";
    openBtn.title = chat.title;
    openBtn.addEventListener("click", () => {
      if (isBusy) return;
      activeChatId = chat.id;
      saveChats();
      renderHistory();
      renderActiveChat();
      closeMobileSidebar();
    });

    const delBtn = el("button", "chat-del");
    delBtn.type = "button";
    delBtn.setAttribute("aria-label", `Eliminar conversación ${chat.title}`);
    delBtn.innerHTML = ICON_TRASH;
    delBtn.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (isBusy) return;
      await fetch(`/sessions/${chat.id}`, { method: "DELETE" }).catch(() => {});
      chats = chats.filter((c) => c.id !== chat.id);
      if (activeChatId === chat.id) {
        activeChatId = "";
      }
      saveChats();
      renderHistory();
      renderActiveChat();
    });

    li.append(openBtn, delBtn);
    chatListEl.append(li);
  });
}

function startNewChat() {
  if (isBusy) return;
  togglePopover(false);
  closeMobileSidebar();
  activeChatId = "";
  saveChats();
  renderHistory();
  renderEmptyState();
  inputEl.focus();
}

async function ask(text) {
  if (isBusy) return;
  togglePopover(false);
  closeMobileSidebar();

  const chat = ensureActiveChat(text);
  const userMsg = { role: "user", text };
  chat.messages.push(userMsg);
  saveChats();

  isBusy = true;
  updateSendState();
  appendMessageNode(userMsg);
  const loading = addSkeleton();

  try {
    const res = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: chat.id,
        message: text,
        memory_strategy: activeStrategy,
      }),
    });
    const data = await res.json();
    loading.remove();

    if (!res.ok) {
      const detail = typeof data.detail === "string" ? data.detail : "No se pudo procesar tu consulta. Intentá de nuevo.";
      throw new Error(detail);
    }

    const botMsg = {
      role: "bot",
      text: data.answer,
      sources: data.sources,
      metaItems: [
        STRATEGY_LABELS[data.memory_strategy] || data.memory_strategy,
        `${data.prompt_tokens + data.completion_tokens} tokens`,
        formatLatency(data.latency_ms),
      ],
    };
    chat.messages.push(botMsg);
    chat.updatedAt = Date.now();
    saveChats();
    appendMessageNode(botMsg);
  } catch (err) {
    loading.remove();
    const errMsg = { role: "bot", text: err.message || "Error de conexión. Intentá nuevamente.", error: true };
    chat.messages.push(errMsg);
    saveChats();
    appendMessageNode(errMsg);
  } finally {
    isBusy = false;
    updateSendState();
    inputEl.focus();
  }
}

/* Inicialización */
setStrategy(activeStrategy, false);
renderHistory();
renderActiveChat();
updateSendState();

$("form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = inputEl.value.trim();
  if (!text || isBusy) return;
  inputEl.value = "";
  inputEl.style.height = "auto";
  updateSendState();
  ask(text);
});

inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    $("form").requestSubmit();
  }
});

inputEl.addEventListener("input", () => {
  inputEl.style.height = "auto";
  inputEl.style.height = `${inputEl.scrollHeight}px`;
  updateSendState();
});

document.querySelectorAll(".strategy-opt").forEach((btn) => {
  btn.addEventListener("click", () => {
    setStrategy(btn.dataset.strategy, true);
    togglePopover(false);
  });
});

settingsBtn.addEventListener("click", (e) => {
  e.stopPropagation();
  togglePopover();
});

document.addEventListener("click", (e) => {
  if (!settingsPopover.hidden && !settingsPopover.contains(e.target) && !settingsBtn.contains(e.target)) {
    togglePopover(false);
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    togglePopover(false);
    closeMobileSidebar();
  }
});

openSidebarBtn.addEventListener("click", openSidebar);
collapseSidebarBtn.addEventListener("click", collapseSidebar);
backdropEl.addEventListener("click", closeMobileSidebar);
$("new-chat").addEventListener("click", startNewChat);

fetch("/health")
  .then((r) => r.json())
  .then((h) => {
    statusDot.classList.add("online");
    metaModelEl.textContent = h.model || "En línea";
    if (!localStorage.getItem(STORAGE_STRATEGY) && h.memory_strategy) {
      setStrategy(h.memory_strategy, false);
    }
  })
  .catch(() => {
    metaModelEl.textContent = "Sin conexión";
  });
