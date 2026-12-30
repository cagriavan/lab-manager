const MIN_SEATING_ROWS = 5;
const SEATING_COLS = 6;

const state = {
  clients: new Map(),
  frames: new Map(), // client_id -> data URL
  selectedIds: new Set(),
  tasks: [],
  messages: [],
  extraRows: 0,
  activeRoom: "ALL",
  viewMode: "seating", // "seating" | "cards"
  search: "",
  networkAlertMbps: 5.0,
  ws: null,
  focusedClientId: null,
  controlEnabled: false,
  lastMoveSentAt: 0,
  previewPaused: false,
};

const elGrid = document.getElementById("classroom-grid");
const elEmpty = document.getElementById("empty-state");
const elTopNet = document.getElementById("top-network-list");
const elStatOnline = document.getElementById("stat-online");
const elStatDone = document.getElementById("stat-done");
const elStatDown = document.getElementById("stat-down");
const elStatUp = document.getElementById("stat-up");
const elWsDot = document.getElementById("ws-dot");
const elWsStatus = document.getElementById("ws-status");
const elDeskBanner = document.getElementById("teacher-desk-banner");
const elAlertBadge = document.getElementById("alert-threshold-badge");
const elInfoLanIp = document.getElementById("info-lan-ip");
const elInfoLabToken = document.getElementById("info-lab-token");

async function loadServerInfo() {
  try {
    const res = await fetch("/api/server-info");
    if (!res.ok) return;
    const d = await res.json();
    if (elInfoLanIp) elInfoLanIp.textContent = `${d.lan_ip}:${d.port}`;
    if (elInfoLabToken) {
      elInfoLabToken.textContent = d.lab_token || "-";
      elInfoLabToken.onclick = () => {
        navigator.clipboard.writeText(d.lab_token || "");
        elInfoLabToken.textContent = "Kopyalandı!";
        setTimeout(() => {
          elInfoLabToken.textContent = d.lab_token || "-";
        }, 1200);
      };
    }
  } catch (e) {}
}

// Focus modal elements
const elFocusModal = document.getElementById("focus-modal");
const elFocusTitle = document.getElementById("focus-title");
const elFocusMeta = document.getElementById("focus-meta");
const elFocusImg = document.getElementById("focus-screen-img");
const elFocusWaiting = document.getElementById("focus-waiting");
const elFocusHint = document.getElementById("focus-hint");
const elFocusRes = document.getElementById("focus-resolution");
const elBtnToggleControl = document.getElementById("btn-toggle-control");
const elBtnCloseFocus = document.getElementById("btn-close-focus");

// Phase 3 elements
const elTargetLabel = document.getElementById("target-label");
const elBtnClearSelection = document.getElementById("btn-clear-selection");
const elTasksList = document.getElementById("tasks-list");
const elTasksBadge = document.getElementById("tasks-count-badge");
const elInstallModal = document.getElementById("install-modal");
const elDistributeModal = document.getElementById("distribute-modal");
const elCollectModal = document.getElementById("collect-modal");
const elPkgSelectInstall = document.getElementById("pkg-select-install");
const elPkgSelectDist = document.getElementById("pkg-select-distribute");
const elPkgSelectUpdate = document.getElementById("pkg-select-update");
const elSubmissionsList = document.getElementById("submissions-list");

// Phase 4 elements
const elMessagesList = document.getElementById("messages-list");
const elMessagesBadge = document.getElementById("messages-count-badge");
const elMsgFilterClient = document.getElementById("msg-filter-client");
const elChatModal = document.getElementById("chat-modal");
const elChatModalTitle = document.getElementById("chat-modal-title");
const elChatModalThread = document.getElementById("chat-modal-thread");
const elChatModalInput = document.getElementById("chat-modal-input");
const elNetCtrlModal = document.getElementById("netctrl-modal");
const elPowerModal = document.getElementById("power-modal");
let activeChatClientId = null;

function formatMessageBodyHtml(text) {
  if (text && text.includes("||/api/student-files/download/")) {
    const [labelPart, urlPart] = text.split("||");
    return `${escapeHtml(labelPart.trim())} <a href="${encodeURI(urlPart.trim())}" download style="color:var(--accent); font-weight:700; margin-left:6px;">[İndir]</a>`;
  }
  return escapeHtml(text);
}

function updateMessageFilterOptions() {
  if (!elMsgFilterClient) return;
  const current = elMsgFilterClient.value || "ALL";
  const opts = [`<option value="ALL">Tüm Öğrenciler</option>`];
  for (const c of state.clients.values()) {
    const lbl = c.student_name ? `${c.hostname} • ${c.student_name}` : c.hostname;
    opts.push(`<option value="${escapeHtml(c.client_id)}">${escapeHtml(lbl)}</option>`);
  }
  elMsgFilterClient.innerHTML = opts.join("");
  elMsgFilterClient.value = Array.from(elMsgFilterClient.options).some((o) => o.value === current)
    ? current
    : "ALL";
}

function renderActiveChatModal() {
  if (!activeChatClientId || elChatModal.classList.contains("hidden")) return;
  const client = state.clients.get(activeChatClientId);
  const label = client
    ? client.student_name
      ? `${client.hostname} • ${client.student_name}`
      : client.hostname
    : activeChatClientId;
  elChatModalTitle.textContent = `Sohbet: ${label}`;

  const thread = state.messages
    .filter((m) => m.client_id === activeChatClientId)
    .slice()
    .reverse();

  if (thread.length === 0) {
    elChatModalThread.innerHTML = `<div class="muted-text" style="text-align:center; margin:auto;">Bu öğrenciyle henüz mesajlaşma yok.</div>`;
    return;
  }
  elChatModalThread.innerHTML = thread
    .map(
      (m) => `
      <div class="chat-bubble ${m.sender === "student" ? "student" : "teacher"}">
        <div>${formatMessageBodyHtml(m.text)}</div>
        <div class="chat-bubble-time">${escapeHtml((m.created_at || "").slice(11, 19))}</div>
      </div>
    `
    )
    .join("");
  elChatModalThread.scrollTop = elChatModalThread.scrollHeight;
}

function openStudentChatModal(clientId) {
  activeChatClientId = clientId;
  elChatModal.classList.remove("hidden");
  renderActiveChatModal();
  elChatModalInput.focus();
}

function renderMessages() {
  const filterCid = elMsgFilterClient ? elMsgFilterClient.value : "ALL";
  const visible =
    filterCid && filterCid !== "ALL"
      ? state.messages.filter((m) => m.client_id === filterCid)
      : state.messages;

  elMessagesBadge.textContent = String(visible.length);
  if (visible.length === 0) {
    elMessagesList.innerHTML = `<div class="muted-text">Henüz mesaj yok.</div>`;
    renderActiveChatModal();
    return;
  }
  elMessagesList.innerHTML = visible
    .slice(0, 35)
    .map((m) => {
      const isStudent = m.sender === "student";
      const who = isStudent ? `${m.hostname || m.client_id} (Öğrenci)` : `Öğretmen → ${m.hostname || "Sınıf"}`;
      return `
        <div class="msg-item ${isStudent ? "student" : "teacher"}" data-open-chat="${escapeHtml(m.client_id || "")}" style="cursor:pointer;">
          <div class="msg-meta">
            <strong>${escapeHtml(who)}</strong>
            <span>
              ${escapeHtml((m.created_at || "").slice(11, 19))}
              <button class="msg-del-btn" data-del-msg="${m.id}" title="Mesajı sil">×</button>
            </span>
          </div>
          <div>${formatMessageBodyHtml(m.text)}</div>
        </div>
      `;
    })
    .join("");

  elMessagesList.querySelectorAll(".msg-del-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const id = btn.getAttribute("data-del-msg");
      if (!id) return;
      await fetch(`/api/messages/${encodeURIComponent(id)}`, { method: "DELETE" });
    });
  });

  elMessagesList.querySelectorAll(".msg-item").forEach((item) => {
    item.addEventListener("click", (e) => {
      if (e.target.tagName === "A" || e.target.tagName === "BUTTON") return;
      const cid = item.getAttribute("data-open-chat");
      if (cid && cid !== "ALL") openStudentChatModal(cid);
    });
  });

  renderActiveChatModal();
}

function addMessage(msgRow) {
  if (!msgRow) return;
  state.messages.unshift(msgRow);
  state.messages = state.messages.slice(0, 50);
  renderMessages();
}

function getTargetClientIds() {
  if (state.selectedIds.size > 0) return Array.from(state.selectedIds);
  if (state.activeRoom && state.activeRoom !== "ALL") {
    return Array.from(state.clients.values())
      .filter((c) => c.online && (c.room_code || "LAB-1") === state.activeRoom)
      .map((c) => c.client_id);
  }
  return null;
}

function updateTargetLabel() {
  const n = state.selectedIds.size;
  if (n > 0) {
    elTargetLabel.textContent = `Hedef: ${n} seçili bilgisayar`;
    elBtnClearSelection.classList.remove("hidden");
  } else if (state.activeRoom && state.activeRoom !== "ALL") {
    const cnt = Array.from(state.clients.values()).filter(
      (c) => c.online && (c.room_code || "LAB-1") === state.activeRoom
    ).length;
    elTargetLabel.textContent = `Hedef: ${state.activeRoom} (${cnt} çevrimiçi)`;
    elBtnClearSelection.classList.add("hidden");
  } else {
    const onlineCount = Array.from(state.clients.values()).filter((c) => c.online).length;
    elTargetLabel.textContent = `Hedef: Tüm Çevrimiçi PC'ler (${onlineCount})`;
    elBtnClearSelection.classList.add("hidden");
  }
}

const TASK_STATUS_LABELS = {
  queued: "Bekliyor",
  downloading: "İndiriliyor",
  installing: "Kuruluyor",
  running: "Çalışıyor",
  success: "Başarılı",
  error: "Hata",
};

function renderTasks() {
  elTasksBadge.textContent = String(state.tasks.length);
  if (state.tasks.length === 0) {
    elTasksList.innerHTML = `<div class="muted-text">Henüz gönderilen görev yok.</div>`;
    return;
  }
  elTasksList.innerHTML = state.tasks
    .slice(0, 25)
    .map((t) => {
      const st = t.status || "queued";
      const label = TASK_STATUS_LABELS[st] || st;
      return `
        <div class="task-item">
          <div class="task-top">
            <strong>${escapeHtml(t.hostname || t.client_id)}</strong>
            <span class="task-status ${escapeHtml(st)}">${escapeHtml(label)}</span>
          </div>
          <div>${escapeHtml(t.title)}</div>
          <div class="task-msg">${escapeHtml(t.message || "")}</div>
        </div>
      `;
    })
    .join("");
}

function upsertTask(taskRow) {
  if (!taskRow || !taskRow.task_id) return;
  const idx = state.tasks.findIndex((t) => t.task_id === taskRow.task_id);
  if (idx >= 0) {
    state.tasks[idx] = taskRow;
  } else {
    state.tasks.unshift(taskRow);
  }
  state.tasks = state.tasks.slice(0, 40);
  renderTasks();
}

async function refreshPackagesList() {
  const res = await fetch("/api/packages");
  const data = await res.json();
  const pkgs = data.packages || [];
  const optionsHtml =
    pkgs.length === 0
      ? `<option value="">-- Önce dosya yükleyin --</option>`
      : pkgs
          .map(
            (p) =>
              `<option value="${escapeHtml(p.filename)}">${escapeHtml(p.filename)} (${(p.size_bytes / 1024).toFixed(1)} KB)</option>`
          )
          .join("");
  elPkgSelectInstall.innerHTML = optionsHtml;
  elPkgSelectDist.innerHTML = optionsHtml;
  if (elPkgSelectUpdate) elPkgSelectUpdate.innerHTML = optionsHtml;
}

async function refreshSubmissionsList() {
  const res = await fetch("/api/submissions");
  const data = await res.json();
  const subs = data.submissions || [];
  if (subs.length === 0) {
    elSubmissionsList.innerHTML = `<div class="muted-text">Henüz toplanan ödev yok.</div>`;
    return;
  }
  elSubmissionsList.innerHTML = subs
    .map(
      (s) => `
      <div class="submission-item">
        <span>${escapeHtml(s.filename)} <small class="muted-text">(${(s.size_bytes / 1024).toFixed(1)} KB)</small></span>
        <a href="/api/submissions/download/${encodeURI(s.path)}" download>İndir</a>
      </div>
    `
    )
    .join("");
}

async function uploadPackageFromInput(inputEl) {
  const file = inputEl.files && inputEl.files[0];
  if (!file) {
    alert("Lütfen önce bir dosya seçin.");
    return;
  }
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/packages/upload", { method: "POST", body: fd });
  if (!res.ok) {
    alert("Dosya yüklenemedi.");
    return;
  }
  inputEl.value = "";
  await refreshPackagesList();
}

function formatSpeed(kbps) {
  if (!kbps || kbps < 0.1) return "0 KB/s";
  if (kbps >= 1024) return `${(kbps / 1024).toFixed(2)} MB/s`;
  return `${kbps.toFixed(1)} KB/s`;
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function sendWs(type, payload = {}) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify({ type, payload }));
  }
}

function isNetworkAlert(client) {
  const totalMbps = ((client.net_down_kbps || 0) + (client.net_up_kbps || 0)) / 1024;
  return client.online && totalMbps >= state.networkAlertMbps;
}

function filteredClients() {
  const q = state.search.trim().toLowerCase();
  let list = Array.from(state.clients.values());
  if (state.activeRoom && state.activeRoom !== "ALL") {
    list = list.filter((c) => (c.room_code || "LAB-1") === state.activeRoom);
  }
  if (!q) return list;
  return list.filter((c) =>
    [c.hostname, c.student_name, c.room_code, c.ip_address, c.active_window, c.active_process, c.wifi_ssid]
      .join(" ")
      .toLowerCase()
      .includes(q)
  );
}

function renderRoomTabs() {
  const container = document.getElementById("room-tabs");
  if (!container) return;
  const counts = new Map();
  for (const c of state.clients.values()) {
    const rc = c.room_code || "LAB-1";
    counts.set(rc, (counts.get(rc) || 0) + 1);
  }
  const rooms = Array.from(counts.keys()).sort();
  if (state.activeRoom !== "ALL" && !counts.has(state.activeRoom)) {
    state.activeRoom = "ALL";
  }
  const tabs = [
    `<button class="room-tab ${state.activeRoom === "ALL" ? "active" : ""}" data-room="ALL">Tümü (${state.clients.size})</button>`,
    ...rooms.map(
      (r) =>
        `<button class="room-tab ${state.activeRoom === r ? "active" : ""}" data-room="${escapeHtml(r)}">${escapeHtml(r)} (${counts.get(r)})</button>`
    ),
  ];
  container.innerHTML = tabs.join("");
  container.querySelectorAll(".room-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeRoom = btn.getAttribute("data-room") || "ALL";
      state.selectedIds.clear();
      renderAll();
    });
  });
}

function openFocusModal(clientId) {
  const client = state.clients.get(clientId);
  if (!client || !client.online) return;

  state.focusedClientId = clientId;
  state.controlEnabled = false;
  updateControlButtonUI();
  updateFocusHeader(client);

  const cached = state.frames.get(clientId);
  if (cached) {
    elFocusImg.src = cached;
    elFocusImg.classList.add("has-frame");
    elFocusWaiting.classList.add("hidden");
  } else {
    elFocusImg.classList.remove("has-frame");
    elFocusWaiting.classList.remove("hidden");
  }

  elFocusModal.classList.remove("hidden");
  elFocusModal.focus();
  sendWs("focus_client", { client_id: clientId });
}

function closeFocusModal() {
  if (!state.focusedClientId) return;
  state.focusedClientId = null;
  state.controlEnabled = false;
  updateControlButtonUI();
  elFocusModal.classList.add("hidden");
  sendWs("focus_client", { client_id: null });
}

function updateFocusHeader(client) {
  const label = client.student_name ? `${client.hostname} • ${client.student_name}` : client.hostname;
  elFocusTitle.textContent = label;
  const active = client.active_window || client.active_process || "Masaüstü";
  elFocusMeta.textContent = `${client.ip_address || "-"} | ↓ ${formatSpeed(client.net_down_kbps)} ↑ ${formatSpeed(client.net_up_kbps)} | ${active}`;
}

function updateControlButtonUI() {
  elBtnToggleControl.classList.toggle("active-control", state.controlEnabled);
  elFocusImg.classList.toggle("controlling", state.controlEnabled);
  elBtnToggleControl.textContent = state.controlEnabled
    ? "Kontrol Aktif (Durdur)"
    : "Kontrolü Al (Fare & Klavye)";
  elFocusHint.textContent = state.controlEnabled
    ? "Uzaktan kontrol AKTİF: Görüntü üzerindeki fare ve klavye hareketleri öğrenci bilgisayarına iletiliyor."
    : 'Ekranı izliyorsunuz. Müdahale etmek için "Kontrolü Al" butonuna tıklayın.';
}

function getNormalizedCoords(event) {
  const rect = elFocusImg.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const x = (event.clientX - rect.left) / rect.width;
  const y = (event.clientY - rect.top) / rect.height;
  return {
    x: Math.max(0, Math.min(1, x)),
    y: Math.max(0, Math.min(1, y)),
  };
}

function createPcCardElement(client) {
  const card = document.createElement("div");
  card.className = "pc-card";
  if (!client.online) card.classList.add("offline");
  if (client.is_protected) card.classList.add("protected-device");
  if (isNetworkAlert(client) || client.policy_alert) card.classList.add("net-alert");
  if (state.selectedIds.has(client.client_id)) card.classList.add("selected");
  card.draggable = true;
  card.dataset.clientId = client.client_id;

  const netLabel = client.wifi_ssid
    ? `Wi-Fi: ${client.wifi_ssid}`
    : client.network_type || "Yerel Ağ";

  const activeText = client.online
    ? client.active_window || client.active_process || "Masaüstü"
    : "Çevrimdışı";

  const frameUrl = client.online ? state.frames.get(client.client_id) : null;

  card.innerHTML = `
    <div class="pc-header">
      <div class="pc-title">
        <input type="checkbox" class="pc-select-check" ${state.selectedIds.has(client.client_id) ? "checked" : ""} title="Toplu işlem için seç" />
        <span class="status-dot ${client.online ? "online" : ""}"></span>
        <span class="pc-name" title="${escapeHtml(client.hostname)}">${escapeHtml(client.hostname)}</span>
      </div>
      <div style="display:flex; gap:2px;">
        <button class="edit-name-btn prot-toggle-btn" title="${client.is_protected ? "Korumalı (Tahta/Sunucu) — Kaldırmak için tıklayın" : "Korumalı cihaz yap (Arşiv/Kilit atlanır)"}" style="${client.is_protected ? "color:var(--accent);" : ""}">🛡</button>
        <button class="edit-name-btn grp-cycle-btn" title="Grup ata (A/B/C)">G</button>
        <button class="edit-name-btn" title="Öğrenci Adı Düzenle">✎</button>
        <button class="edit-name-btn del-pc-btn" title="Bu bilgisayarı listeden sil" style="color:#f87171;">×</button>
      </div>
    </div>
    ${client.student_name ? `<div class="student-name">${escapeHtml(client.student_name)}</div>` : ""}
    ${
      client.is_protected || client.room_code || client.is_done || client.group_name || client.policy_alert || client.hand_raised || client.locked || client.internet_blocked || client.usb_blocked || client.web_filter_count > 0 || (client.disk_percent || 0) >= 90
        ? `<div class="pc-badges">
            ${client.is_protected ? `<span class="mini-badge" style="background:rgba(56,189,248,0.25); color:var(--accent);">🛡️ Korumalı</span>` : ""}
            <span class="mini-badge room-badge" style="background:rgba(148,163,184,0.18); color:var(--muted); cursor:pointer;" title="Sınıf/Oda kodunu değiştirmek için tıklayın">${escapeHtml(client.room_code || "LAB-1")}</span>
            ${client.is_done ? `<span class="mini-badge" style="background:rgba(34,197,94,0.25); color:#86efac;">✅ Bitirdi</span>` : ""}
            ${client.group_name ? `<span class="mini-badge grp-badge" style="background:rgba(56,189,248,0.2); color:#7dd3fc; cursor:pointer;" title="Grubu değiştirmek için tıklayın">Grup ${escapeHtml(client.group_name)}</span>` : ""}
            ${client.policy_alert ? `<span class="mini-badge locked" title="${escapeHtml(client.policy_alert)}">⚠ ${escapeHtml(client.policy_alert)}</span>` : ""}
            ${client.hand_raised ? `<span class="mini-badge hand" title="El kaldırmayı temizlemek için tıklayın">✋ Yardım İstiyor</span>` : ""}
            ${client.locked ? `<span class="mini-badge locked">🔒 Kilitli</span>` : ""}
            ${client.internet_blocked ? `<span class="mini-badge net-cut">İnternet Kesik</span>` : ""}
            ${client.web_filter_count > 0 ? `<span class="mini-badge locked">🌐 ${client.web_filter_count} Site Engelli</span>` : ""}
            ${client.usb_blocked ? `<span class="mini-badge net-cut">USB Kilitli</span>` : ""}
            ${(client.disk_percent || 0) >= 90 ? `<span class="mini-badge locked" title="Boş: ${client.disk_free_gb || 0} GB">Disk C: %${client.disk_percent}</span>` : ""}
          </div>`
        : ""
    }
    <div class="screen-preview" title="${client.online ? "Tam ekran izlemek için tıklayın" : "Çevrimdışı"}">
      <img class="screen-thumb ${frameUrl ? "" : "hidden"}" src="${frameUrl || ""}" alt="Ekran" draggable="false" />
      <span class="screen-placeholder ${frameUrl ? "hidden" : ""}">${client.online ? "Görüntü bekleniyor..." : "Çevrimdışı"}</span>
      ${client.online ? '<span class="screen-overlay-badge">Büyüt / Kontrol</span>' : ""}
    </div>
    <div class="pc-meta">
      <span>${escapeHtml(client.ip_address || "-")}</span>
      <span>${escapeHtml(netLabel)}</span>
    </div>
    <div class="active-win" title="${escapeHtml(activeText)}">${escapeHtml(activeText)}</div>
    <div class="metrics-row">
      <div class="metric-bar-wrap">
        <div class="metric-bar-label"><span>CPU</span><span>${client.cpu_percent || 0}%</span></div>
        <div class="bar-bg"><div class="bar-fill ${(client.cpu_percent || 0) > 85 ? "high" : ""}" style="width:${Math.min(100, client.cpu_percent || 0)}%"></div></div>
      </div>
      <div class="metric-bar-wrap">
        <div class="metric-bar-label"><span>RAM</span><span>${client.ram_percent || 0}%</span></div>
        <div class="bar-bg"><div class="bar-fill ${(client.ram_percent || 0) > 85 ? "high" : ""}" style="width:${Math.min(100, client.ram_percent || 0)}%"></div></div>
      </div>
    </div>
    <div class="net-row">
      <span class="net-down">↓ ${formatSpeed(client.net_down_kbps)}</span>
      <span class="net-up">↑ ${formatSpeed(client.net_up_kbps)}</span>
    </div>
    ${
      client.online
        ? `<div class="pc-quick-actions">
            <button class="quick-btn q-lock ${client.locked ? "locked-active" : ""}" title="${client.locked ? "Ekran kilidini aç" : "Sadece bu ekranı kilitle"}">${client.locked ? "🔓" : "🔒"}</button>
            <button class="quick-btn q-msg" title="Bu öğrenciyle sohbet et">💬</button>
            <button class="quick-btn q-file" title="Sadece bu öğrenciye dosya gönder">📁</button>
            <button class="quick-btn q-shot" title="HD ekran görüntüsü al">📸</button>
            <button class="quick-btn q-cast" title="Bu öğrencinin ekranını sınıfa yansıt">📺</button>
            <button class="quick-btn q-power" title="Bu bilgisayarı doğrudan kapat" style="color:#f87171;">⏻</button>
          </div>`
        : ""
    }
  `;

  card.querySelector(".pc-select-check").addEventListener("change", (e) => {
    e.stopPropagation();
    if (e.target.checked) {
      state.selectedIds.add(client.client_id);
      card.classList.add("selected");
    } else {
      state.selectedIds.delete(client.client_id);
      card.classList.remove("selected");
    }
    updateTargetLabel();
  });

  const handBadge = card.querySelector(".mini-badge.hand");
  if (handBadge) {
    handBadge.addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch("/api/actions/clear-hand", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: client.client_id }),
      });
    });
  }

  card.querySelector(".screen-preview").addEventListener("click", (e) => {
    e.stopPropagation();
    openFocusModal(client.client_id);
  });

  const qLock = card.querySelector(".q-lock");
  if (qLock) {
    qLock.addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch("/api/actions/lock-screen", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_ids: [client.client_id], locked: !client.locked }),
      });
    });
  }

  const qMsg = card.querySelector(".q-msg");
  if (qMsg) {
    qMsg.addEventListener("click", (e) => {
      e.stopPropagation();
      openStudentChatModal(client.client_id);
    });
  }

  const qFile = card.querySelector(".q-file");
  if (qFile) {
    qFile.addEventListener("click", async (e) => {
      e.stopPropagation();
      state.selectedIds.clear();
      state.selectedIds.add(client.client_id);
      renderAll();
      await refreshPackagesList();
      elDistributeModal.classList.remove("hidden");
    });
  }

  const qShot = card.querySelector(".q-shot");
  if (qShot) {
    qShot.addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch("/api/actions/screenshot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_ids: [client.client_id] }),
      });
      setTimeout(async () => {
        await refreshScreenshotsList();
        elScreenshotsModal.classList.remove("hidden");
      }, 1200);
    });
  }

  const qCast = card.querySelector(".q-cast");
  if (qCast) {
    qCast.addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch("/api/actions/demo-start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_client_id: client.client_id }),
      });
      demoRunning = true;
      elBtnDemo.textContent = `Yansıtmayı Durdur (${client.hostname})`;
      elBtnDemo.classList.add("active-control");
    });
  }

  const qPower = card.querySelector(".q-power");
  if (qPower) {
    qPower.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!window.confirm(`${client.hostname} bilgisayarı doğrudan KAPATILSIN MI?`)) return;
      await fetch("/api/actions/power", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_ids: [client.client_id], action: "shutdown" }),
      });
    });
  }

  card.querySelector(".prot-toggle-btn").addEventListener("click", async (e) => {
    e.stopPropagation();
    await fetch(`/api/clients/${encodeURIComponent(client.client_id)}/protected`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_protected: !client.is_protected }),
    });
  });

  const roomBadge = card.querySelector(".room-badge");
  if (roomBadge) {
    roomBadge.addEventListener("click", async (e) => {
      e.stopPropagation();
      const nextRoom = window.prompt(`${client.hostname} için Sınıf / Oda Kodu (örn. LAB-1, LAB-2):`, client.room_code || "LAB-1");
      if (!nextRoom || !nextRoom.trim()) return;
      await fetch(`/api/clients/${encodeURIComponent(client.client_id)}/room`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ room_code: nextRoom.trim() }),
      });
    });
  }

  const cycleGroup = async (e) => {
    e.stopPropagation();
    const order = ["", "A", "B", "C"];
    const next = order[(order.indexOf(client.group_name || "") + 1) % order.length];
    await fetch(`/api/clients/${encodeURIComponent(client.client_id)}/group`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group_name: next }),
    });
  };
  card.querySelector(".grp-cycle-btn").addEventListener("click", cycleGroup);
  const grpBadge = card.querySelector(".grp-badge");
  if (grpBadge) grpBadge.addEventListener("click", cycleGroup);

  card.querySelector(".del-pc-btn").addEventListener("click", async (e) => {
    e.stopPropagation();
    if (!window.confirm(`${client.hostname} bilgisayarı listeden silinsin mi?`)) return;
    state.selectedIds.delete(client.client_id);
    await fetch(`/api/clients/${encodeURIComponent(client.client_id)}`, { method: "DELETE" });
  });

  card.querySelector(".edit-name-btn").addEventListener("click", async (e) => {
    e.stopPropagation();
    const current = client.student_name || "";
    const nextName = window.prompt(`${client.hostname} için öğrenci adı:`, current);
    if (nextName === null) return;
    await fetch(`/api/clients/${encodeURIComponent(client.client_id)}/student-name`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ student_name: nextName }),
    });
  });

  card.addEventListener("dragstart", (e) => {
    e.dataTransfer.setData("text/plain", client.client_id);
  });

  return card;
}

function updateCardFrameInPlace(clientId, dataUrl, width, height) {
  const card = elGrid.querySelector(`.pc-card[data-client-id="${CSS.escape(clientId)}"]`);
  if (card) {
    const img = card.querySelector(".screen-thumb");
    const placeholder = card.querySelector(".screen-placeholder");
    if (img) {
      img.src = dataUrl;
      img.classList.remove("hidden");
    }
    if (placeholder) {
      placeholder.classList.add("hidden");
    }
  }

  if (state.focusedClientId === clientId) {
    elFocusImg.src = dataUrl;
    elFocusImg.classList.add("has-frame");
    elFocusWaiting.classList.add("hidden");
    if (width && height) {
      elFocusRes.textContent = `${width}×${height}`;
    }
  }
}

function updateCardTelemetryInPlace(client) {
  const card = elGrid.querySelector(`.pc-card[data-client-id="${CSS.escape(client.client_id)}"]`);
  if (!card) return false;

  card.classList.toggle("net-alert", Boolean(isNetworkAlert(client) || client.policy_alert));

  const metaSpans = card.querySelectorAll(".pc-meta span");
  if (metaSpans.length >= 2) {
    const netLabel = client.wifi_ssid
      ? `Wi-Fi: ${client.wifi_ssid}`
      : client.network_type || "Yerel Ağ";
    metaSpans[0].textContent = client.ip_address || "-";
    metaSpans[1].textContent = netLabel;
  }

  const activeEl = card.querySelector(".active-win");
  if (activeEl) {
    const activeText = client.online
      ? client.active_window || client.active_process || "Masaüstü"
      : "Çevrimdışı";
    activeEl.textContent = activeText;
    activeEl.title = activeText;
  }

  const metricWraps = card.querySelectorAll(".metric-bar-wrap");
  if (metricWraps.length >= 2) {
    const cpu = client.cpu_percent || 0;
    const ram = client.ram_percent || 0;
    const cpuLbl = metricWraps[0].querySelectorAll(".metric-bar-label span")[1];
    const cpuFill = metricWraps[0].querySelector(".bar-fill");
    if (cpuLbl) cpuLbl.textContent = `${cpu}%`;
    if (cpuFill) {
      cpuFill.style.width = `${Math.min(100, cpu)}%`;
      cpuFill.classList.toggle("high", cpu > 85);
    }
    const ramLbl = metricWraps[1].querySelectorAll(".metric-bar-label span")[1];
    const ramFill = metricWraps[1].querySelector(".bar-fill");
    if (ramLbl) ramLbl.textContent = `${ram}%`;
    if (ramFill) {
      ramFill.style.width = `${Math.min(100, ram)}%`;
      ramFill.classList.toggle("high", ram > 85);
    }
  }

  const downEl = card.querySelector(".net-down");
  const upEl = card.querySelector(".net-up");
  if (downEl) downEl.textContent = `↓ ${formatSpeed(client.net_down_kbps)}`;
  if (upEl) upEl.textContent = `↑ ${formatSpeed(client.net_up_kbps)}`;
  return true;
}

function needsGridRebuild(prev, next) {
  if (!prev) return true;
  return (
    prev.seat_row !== next.seat_row ||
    prev.seat_col !== next.seat_col ||
    (prev.room_code || "LAB-1") !== (next.room_code || "LAB-1") ||
    Boolean(prev.online) !== Boolean(next.online) ||
    prev.hostname !== next.hostname
  );
}

function needsCardRebuild(prev, next) {
  if (!prev) return true;
  return (
    (prev.student_name || "") !== (next.student_name || "") ||
    (prev.group_name || "") !== (next.group_name || "") ||
    Boolean(prev.is_protected) !== Boolean(next.is_protected) ||
    Boolean(prev.is_done) !== Boolean(next.is_done) ||
    Boolean(prev.hand_raised) !== Boolean(next.hand_raised) ||
    Boolean(prev.locked) !== Boolean(next.locked) ||
    Boolean(prev.internet_blocked) !== Boolean(next.internet_blocked) ||
    Boolean(prev.usb_blocked) !== Boolean(next.usb_blocked) ||
    (prev.web_filter_count || 0) !== (next.web_filter_count || 0) ||
    (prev.policy_alert || "") !== (next.policy_alert || "") ||
    ((prev.disk_percent || 0) >= 90) !== ((next.disk_percent || 0) >= 90)
  );
}

let _summaryTimer = null;
function scheduleSummaryRender() {
  if (_summaryTimer) return;
  _summaryTimer = setTimeout(() => {
    _summaryTimer = null;
    renderSummaryAndNetwork();
  }, 1000);
}

function renderSummaryAndNetwork() {
  const all = Array.from(state.clients.values());
  const online = all.filter((c) => c.online);
  const totalDown = online.reduce((s, c) => s + (c.net_down_kbps || 0), 0);
  const totalUp = online.reduce((s, c) => s + (c.net_up_kbps || 0), 0);

  elStatOnline.textContent = `${online.length} / ${all.length}`;
  if (elStatDone) {
    const doneCount = online.filter((c) => c.is_done).length;
    elStatDone.textContent = `${doneCount} / ${online.length}`;
  }
  elStatDown.textContent = formatSpeed(totalDown);
  elStatUp.textContent = formatSpeed(totalUp);
  elAlertBadge.textContent = `Eşik: ${state.networkAlertMbps} MB/s`;

  const ranked = [...online]
    .sort((a, b) => (b.net_down_kbps + b.net_up_kbps) - (a.net_down_kbps + a.net_up_kbps))
    .slice(0, 8);

  if (ranked.length === 0) {
    elTopNet.innerHTML = `<div class="muted-text">Çevrimiçi bilgisayar yok.</div>`;
    return;
  }

  elTopNet.innerHTML = ranked
    .map((c) => {
      const totalKbps = (c.net_down_kbps || 0) + (c.net_up_kbps || 0);
      const alertClass = isNetworkAlert(c) ? "alert" : "";
      const label = c.student_name ? `${c.hostname} • ${c.student_name}` : c.hostname;
      const procs = (c.top_net_processes || []).slice(0, 3);
      const procHtml = procs.length
        ? `<div class="proc-chips">${procs
            .map(
              (p) => `<span class="proc-chip" title="PID ${p.pid} • ${p.connections} bağlantı">
                ${escapeHtml(p.name)}
                <button class="proc-kill-btn" data-kill-cid="${escapeHtml(c.client_id)}" data-kill-pid="${p.pid}" data-kill-name="${escapeHtml(p.name)}" title="Bu uygulamayı kapat">×</button>
              </span>`
            )
            .join("")}</div>`
        : "";
      return `
        <div class="net-rank-item ${alertClass}" style="flex-direction:column; align-items:stretch;">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <div class="net-rank-name">
              <strong>${escapeHtml(label)}</strong>
              <span>${escapeHtml(c.active_process || c.active_window || "Masaüstü")}</span>
            </div>
            <div class="net-rank-speed">${formatSpeed(totalKbps)}</div>
          </div>
          ${procHtml}
        </div>
      `;
    })
    .join("");

  elTopNet.querySelectorAll(".proc-kill-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cid = btn.getAttribute("data-kill-cid");
      const pid = Number(btn.getAttribute("data-kill-pid"));
      const name = btn.getAttribute("data-kill-name");
      if (!window.confirm(`${name} (PID ${pid}) uygulaması kapatılsın mı?`)) return;
      await fetch("/api/actions/kill-process", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: cid, pid, process_name: name }),
      });
    });
  });
}

function renderGrid() {
  const list = filteredClients();
  elEmpty.classList.toggle("hidden", state.clients.size > 0);

  if (state.viewMode === "seating" && !state.search.trim()) {
    elGrid.className = "classroom-grid seating-mode";
    elDeskBanner.classList.remove("hidden");
    elGrid.innerHTML = "";

    const maxClientRow = list.reduce((mx, c) => (c.seat_row > mx ? c.seat_row : mx), 0);
    const neededRows = Math.ceil(list.length / SEATING_COLS);
    const totalRows = Math.max(MIN_SEATING_ROWS, maxClientRow + 1, neededRows) + state.extraRows;

    const bySeat = new Map();
    const overflow = [];
    for (const c of list) {
      const key = `${c.seat_row},${c.seat_col}`;
      if (
        c.seat_row >= 0 &&
        c.seat_row < totalRows &&
        c.seat_col >= 0 &&
        c.seat_col < SEATING_COLS &&
        !bySeat.has(key)
      ) {
        bySeat.set(key, c);
      } else {
        overflow.push(c);
      }
    }

    for (let r = 0; r < totalRows; r++) {
      for (let col = 0; col < SEATING_COLS; col++) {
        const slot = document.createElement("div");
        slot.className = "seat-slot";
        slot.dataset.row = r;
        slot.dataset.col = col;

        const key = `${r},${col}`;
        const occupant = bySeat.get(key) || overflow.shift();
        if (occupant) {
          slot.appendChild(createPcCardElement(occupant));
        } else {
          const lbl = document.createElement("span");
          lbl.className = "seat-label";
          lbl.textContent = `Sıra ${r + 1} - Masa ${col + 1}`;
          slot.appendChild(lbl);
        }

        slot.addEventListener("dragover", (e) => {
          e.preventDefault();
          slot.classList.add("drag-over");
        });
        slot.addEventListener("dragleave", () => slot.classList.remove("drag-over"));
        slot.addEventListener("drop", async (e) => {
          e.preventDefault();
          slot.classList.remove("drag-over");
          const clientId = e.dataTransfer.getData("text/plain");
          if (!clientId) return;
          await fetch(`/api/clients/${encodeURIComponent(clientId)}/seat`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ seat_row: r, seat_col: col }),
          });
        });

        elGrid.appendChild(slot);
      }
    }
  } else {
    elGrid.className = "classroom-grid cards-mode";
    elDeskBanner.classList.add("hidden");
    elGrid.innerHTML = "";
    for (const c of list) {
      elGrid.appendChild(createPcCardElement(c));
    }
  }
}

function renderAll() {
  renderRoomTabs();
  renderSummaryAndNetwork();
  renderGrid();
  updateTargetLabel();
  updateMessageFilterOptions();
  if (state.focusedClientId) {
    const c = state.clients.get(state.focusedClientId);
    if (c) updateFocusHeader(c);
  }
}

function connectDashboardWs() {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${window.location.host}/ws/dashboard`);
  state.ws = ws;

  ws.onopen = () => {
    elWsDot.className = "brand-dot connected";
    elWsStatus.textContent = "Canlı bağlantı aktif";
    if (state.previewPaused) {
      sendWs("set_preview_paused", { paused: true });
    }
    if (state.focusedClientId) {
      sendWs("focus_client", { client_id: state.focusedClientId });
    }
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "state_snapshot") {
      state.clients.clear();
      for (const c of msg.payload.clients || []) {
        if (c.last_frame_b64) {
          state.frames.set(c.client_id, `data:image/jpeg;base64,${c.last_frame_b64}`);
          delete c.last_frame_b64;
        }
        state.clients.set(c.client_id, c);
      }
      state.tasks = msg.payload.tasks || [];
      state.messages = msg.payload.messages || [];
      renderTasks();
      renderMessages();
      renderAll();
    } else if (msg.type === "task_status") {
      upsertTask(msg.payload);
      if (msg.payload && msg.payload.task_type === "collect_files" && msg.payload.status === "success") {
        refreshSubmissionsList();
      }
      if (msg.payload && msg.payload.task_type === "capture_hd_screenshot" && msg.payload.status === "success") {
        refreshScreenshotsList();
      }
    } else if (msg.type === "student_message" || msg.type === "teacher_message") {
      addMessage(msg.payload);
    } else if (msg.type === "messages_updated") {
      state.messages = msg.payload.messages || [];
      renderMessages();
    } else if (msg.type === "quiz_updated") {
      renderQuizResults(msg.payload);
    } else if (msg.type === "class_chat_updated") {
      renderClassChatModal(msg.payload);
    } else if (msg.type === "attendance_reply") {
      refreshAttendanceList();
    } else if (msg.type === "client_updated" || msg.type === "client_offline") {
      const c = msg.payload;
      if (c && c.client_id) {
        const prev = state.clients.get(c.client_id);
        if (msg.type === "client_offline") {
          state.frames.delete(c.client_id);
          if (state.focusedClientId === c.client_id) closeFocusModal();
        }
        state.clients.set(c.client_id, c);

        if (needsGridRebuild(prev, c)) {
          renderAll();
        } else {
          if (needsCardRebuild(prev, c)) {
            const existing = elGrid.querySelector(`.pc-card[data-client-id="${CSS.escape(c.client_id)}"]`);
            if (existing) {
              existing.replaceWith(createPcCardElement(c));
            }
          } else {
            updateCardTelemetryInPlace(c);
          }
          scheduleSummaryRender();
          if (state.focusedClientId === c.client_id) {
            updateFocusHeader(c);
          }
        }
      }
    } else if (msg.type === "screen_frame") {
      const p = msg.payload;
      if (p && p.client_id && p.image_b64) {
        const dataUrl = `data:image/jpeg;base64,${p.image_b64}`;
        state.frames.set(p.client_id, dataUrl);
        updateCardFrameInPlace(p.client_id, dataUrl, p.width, p.height);
      }
    }
  };

  ws.onclose = () => {
    elWsDot.className = "brand-dot disconnected";
    elWsStatus.textContent = "Bağlantı koptu, yeniden bağlanılıyor...";
    setTimeout(connectDashboardWs, 3000);
  };
}

// Focus modal controls & remote input listeners
elBtnToggleControl.addEventListener("click", () => {
  state.controlEnabled = !state.controlEnabled;
  updateControlButtonUI();
  elFocusModal.focus();
});

elBtnCloseFocus.addEventListener("click", closeFocusModal);
elFocusModal.addEventListener("click", (e) => {
  if (e.target === elFocusModal) closeFocusModal();
});

elFocusImg.addEventListener("mousemove", (e) => {
  if (!state.controlEnabled || !state.focusedClientId) return;
  const now = performance.now();
  if (now - state.lastMoveSentAt < 50) return;
  state.lastMoveSentAt = now;
  const coords = getNormalizedCoords(e);
  if (coords) {
    sendWs("remote_input", { client_id: state.focusedClientId, action: "mouse_move", ...coords });
  }
});

elFocusImg.addEventListener("mousedown", (e) => {
  if (!state.controlEnabled || !state.focusedClientId) return;
  e.preventDefault();
  const coords = getNormalizedCoords(e);
  const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
  if (coords) {
    sendWs("remote_input", { client_id: state.focusedClientId, action: "mouse_down", button, ...coords });
  }
});

elFocusImg.addEventListener("mouseup", (e) => {
  if (!state.controlEnabled || !state.focusedClientId) return;
  e.preventDefault();
  const coords = getNormalizedCoords(e);
  const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
  if (coords) {
    sendWs("remote_input", { client_id: state.focusedClientId, action: "mouse_up", button, ...coords });
  }
});

elFocusImg.addEventListener("contextmenu", (e) => {
  if (state.controlEnabled) e.preventDefault();
});

elFocusImg.addEventListener("wheel", (e) => {
  if (!state.controlEnabled || !state.focusedClientId) return;
  e.preventDefault();
  const delta = e.deltaY < 0 ? 120 : -120;
  sendWs("remote_input", { client_id: state.focusedClientId, action: "mouse_wheel", delta });
});

window.addEventListener("keydown", (e) => {
  if (!state.focusedClientId) return;
  if (e.key === "Escape") {
    closeFocusModal();
    return;
  }
  if (!state.controlEnabled) return;
  e.preventDefault();
  sendWs("remote_input", {
    client_id: state.focusedClientId,
    action: "key_press",
    key: e.key,
    ctrl: e.ctrlKey,
    alt: e.altKey,
    shift: e.shiftKey,
  });
});

document.getElementById("search-input").addEventListener("input", (e) => {
  state.search = e.target.value;
  renderGrid();
});

document.getElementById("btn-view-seating").addEventListener("click", (e) => {
  state.viewMode = "seating";
  e.target.classList.add("active");
  document.getElementById("btn-view-grid").classList.remove("active");
  renderGrid();
});

document.getElementById("btn-view-grid").addEventListener("click", (e) => {
  state.viewMode = "cards";
  e.target.classList.add("active");
  document.getElementById("btn-view-seating").classList.remove("active");
  renderGrid();
});

const elBtnAddRow = document.getElementById("btn-add-row");
if (elBtnAddRow) {
  elBtnAddRow.addEventListener("click", () => {
    state.extraRows += 1;
    renderGrid();
  });
}

fetch("/api/health")
  .then((r) => r.json())
  .then((d) => {
    if (d.network_alert_mbps) state.networkAlertMbps = d.network_alert_mbps;
  })
  .catch(() => {});

// Phase 6: Auth gate & Self-Update
const elLoginOverlay = document.getElementById("login-overlay");
const elLoginPassword = document.getElementById("login-password");
const elLoginError = document.getElementById("login-error");
const elBtnLogout = document.getElementById("btn-logout");

async function checkAuthAndBoot() {
  try {
    const res = await fetch("/api/auth/status");
    const data = await res.json();
    if (data.auth_required) {
      elBtnLogout.classList.toggle("hidden", !data.authenticated);
    }
    if (data.auth_required && !data.authenticated) {
      elLoginOverlay.classList.remove("hidden");
      elLoginPassword.focus();
      return;
    }
  } catch (e) {}
  elLoginOverlay.classList.add("hidden");
  loadServerInfo();
  connectDashboardWs();
}

async function submitLogin() {
  elLoginError.classList.add("hidden");
  const password = elLoginPassword.value;
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  if (res.ok) {
    elLoginPassword.value = "";
    elLoginOverlay.classList.add("hidden");
    elBtnLogout.classList.remove("hidden");
    loadServerInfo();
    connectDashboardWs();
  } else {
    elLoginError.classList.remove("hidden");
  }
}

document.getElementById("btn-login-submit").addEventListener("click", submitLogin);
elLoginPassword.addEventListener("keydown", (e) => {
  if (e.key === "Enter") submitLogin();
});

elBtnLogout.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.reload();
});

document.getElementById("btn-run-self-update").addEventListener("click", async () => {
  const filename = elPkgSelectUpdate.value;
  if (!filename) return;
  if (!window.confirm(`Hedef bilgisayarlarda ajan ${filename} ile güncellensin mi?`)) return;
  await fetch("/api/actions/self-update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), filename }),
  });
  elPowerModal.classList.add("hidden");
});

checkAuthAndBoot();

// Phase 3 UI event listeners
elBtnClearSelection.addEventListener("click", () => {
  state.selectedIds.clear();
  renderAll();
});

document.querySelectorAll("[data-close-modal]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const id = btn.getAttribute("data-close-modal");
    const modal = document.getElementById(id);
    if (modal) modal.classList.add("hidden");
  });
});

document.getElementById("btn-open-install").addEventListener("click", async () => {
  await refreshPackagesList();
  elInstallModal.classList.remove("hidden");
});

document.getElementById("btn-open-distribute").addEventListener("click", async () => {
  await refreshPackagesList();
  elDistributeModal.classList.remove("hidden");
});

document.getElementById("btn-open-collect").addEventListener("click", async () => {
  await refreshSubmissionsList();
  elCollectModal.classList.remove("hidden");
});

document.getElementById("btn-open-url").addEventListener("click", async () => {
  const url = window.prompt("Hedef bilgisayarlarda açılacak web adresi (URL):", "https://");
  if (!url || url === "https://") return;
  await fetch("/api/actions/open-url", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), url }),
  });
});

document.querySelectorAll(".preset-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const wingetId = btn.getAttribute("data-winget");
    await fetch("/api/actions/install-package", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_ids: getTargetClientIds(), mode: "winget", winget_id: wingetId }),
    });
    elInstallModal.classList.add("hidden");
  });
});

document.getElementById("btn-run-winget").addEventListener("click", async () => {
  const wingetId = document.getElementById("custom-winget-id").value.trim();
  if (!wingetId) return;
  await fetch("/api/actions/install-package", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), mode: "winget", winget_id: wingetId }),
  });
  elInstallModal.classList.add("hidden");
});

document.getElementById("btn-upload-pkg").addEventListener("click", () => {
  uploadPackageFromInput(document.getElementById("pkg-upload-input"));
});

document.getElementById("btn-upload-dist").addEventListener("click", () => {
  uploadPackageFromInput(document.getElementById("dist-upload-input"));
});

document.getElementById("btn-run-file-install").addEventListener("click", async () => {
  const filename = elPkgSelectInstall.value;
  if (!filename) return;
  const silentArgs = document.getElementById("pkg-silent-args").value.trim();
  await fetch("/api/actions/install-package", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_ids: getTargetClientIds(),
      mode: "file",
      filename,
      silent_args: silentArgs,
    }),
  });
  elInstallModal.classList.add("hidden");
});

document.getElementById("btn-run-distribute").addEventListener("click", async () => {
  const filename = elPkgSelectDist.value;
  if (!filename) return;
  const targetSubfolder = document.getElementById("dist-subfolder").value.trim() || "Ders_Dosyalari";
  await fetch("/api/actions/distribute-file", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_ids: getTargetClientIds(),
      filename,
      target_subfolder: targetSubfolder,
    }),
  });
  elDistributeModal.classList.add("hidden");
});

document.getElementById("btn-run-collect").addEventListener("click", async () => {
  const sourceSubfolder = document.getElementById("collect-subfolder").value.trim() || "Odev";
  await fetch("/api/actions/collect-files", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_ids: getTargetClientIds(),
      source_subfolder: sourceSubfolder,
    }),
  });
});

// Phase 4 UI event listeners
document.getElementById("btn-lock-all").addEventListener("click", async () => {
  await fetch("/api/actions/lock-screen", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), locked: true }),
  });
});

document.getElementById("btn-unlock-all").addEventListener("click", async () => {
  await fetch("/api/actions/lock-screen", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), locked: false }),
  });
});

document.getElementById("btn-open-netctrl").addEventListener("click", () => {
  elNetCtrlModal.classList.remove("hidden");
});

document.getElementById("btn-open-power").addEventListener("click", async () => {
  await refreshPackagesList();
  elPowerModal.classList.remove("hidden");
});

async function sendTeacherChat() {
  const input = document.getElementById("teacher-msg-input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  await fetch("/api/actions/send-message", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), text }),
  });
}

document.getElementById("btn-send-teacher-msg").addEventListener("click", sendTeacherChat);
document.getElementById("teacher-msg-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendTeacherChat();
});

document.getElementById("btn-run-wifi").addEventListener("click", async () => {
  const ssid = document.getElementById("wifi-ssid-input").value.trim();
  const password = document.getElementById("wifi-pass-input").value;
  if (!ssid) return;
  await fetch("/api/actions/wifi-connect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), ssid, password }),
  });
  elNetCtrlModal.classList.add("hidden");
});

document.getElementById("btn-internet-block").addEventListener("click", async () => {
  await fetch("/api/actions/internet-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), enabled: false }),
  });
});

document.getElementById("btn-internet-allow").addEventListener("click", async () => {
  await fetch("/api/actions/internet-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), enabled: true }),
  });
});

document.getElementById("btn-usb-block").addEventListener("click", async () => {
  await fetch("/api/actions/usb-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), enabled: false }),
  });
});

document.getElementById("btn-usb-allow").addEventListener("click", async () => {
  await fetch("/api/actions/usb-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), enabled: true }),
  });
});

document.getElementById("btn-power-wol").addEventListener("click", async () => {
  const res = await fetch("/api/actions/power", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), action: "wol" }),
  });
  const data = await res.json();
  alert(`Wake-on-LAN paketi ${data.count} bilgisayara gönderildi.`);
});

document.getElementById("btn-power-restart").addEventListener("click", async () => {
  if (!window.confirm("Hedef bilgisayarlar yeniden başlatılsın mı?")) return;
  await fetch("/api/actions/power", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), action: "restart" }),
  });
  elPowerModal.classList.add("hidden");
});

document.getElementById("btn-power-shutdown").addEventListener("click", async () => {
  if (!window.confirm("Hedef bilgisayarlar kapatılsın mı?")) return;
  await fetch("/api/actions/power", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), action: "shutdown" }),
  });
  elPowerModal.classList.add("hidden");
});

async function runCleanup(mode, confirmMsg) {
  if (!window.confirm(confirmMsg)) return;
  await fetch("/api/actions/cleanup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), mode }),
  });
  elPowerModal.classList.add("hidden");
}

document.getElementById("btn-cleanup-archive").addEventListener("click", () => {
  runCleanup("archive", "Masaüstü kısayolları korunarak öğrenci dosyaları Belgeler\\Lab_Arsiv klasörüne taşınsın mı?");
});

document.getElementById("btn-cleanup-lesson").addEventListener("click", () => {
  runCleanup("lesson_only", "Tarayıcılar kapatılıp sadece Masaüstü\\Ders_Dosyalari temizlensin mi?");
});

document.getElementById("btn-cleanup-wipe").addEventListener("click", () => {
  runCleanup("full_wipe", "DİKKAT: Masaüstü dağınık dosyaları ve İndirilenler klasörü kalıcı olarak silinsin mi?");
});

// Phase 5: Attendance, Exam Mode & Demo Broadcast
const elAttendanceModal = document.getElementById("attendance-modal");
const elExamModal = document.getElementById("exam-modal");
const elAttendanceList = document.getElementById("attendance-list");
const elBtnDemo = document.getElementById("btn-toggle-demo");
let demoRunning = false;

async function refreshAttendanceList() {
  const res = await fetch("/api/attendance");
  const data = await res.json();
  const rows = data.records || [];
  if (rows.length === 0) {
    elAttendanceList.innerHTML = `<div class="muted-text">Henüz yoklama kaydı yok.</div>`;
    return;
  }
  elAttendanceList.innerHTML = rows
    .slice(0, 50)
    .map(
      (r) => `
      <div class="submission-item">
        <span><strong>${escapeHtml(r.hostname)}</strong> — ${escapeHtml(r.class_name ? r.class_name + " • " : "")}${escapeHtml(r.student_name)}</span>
        <small class="muted-text">${escapeHtml((r.created_at || "").slice(11, 19))}</small>
      </div>
    `
    )
    .join("");
}

document.getElementById("btn-open-attendance").addEventListener("click", async () => {
  await refreshAttendanceList();
  elAttendanceModal.classList.remove("hidden");
});

document.getElementById("btn-start-attendance").addEventListener("click", async () => {
  const sessionName = document.getElementById("attendance-session-input").value.trim();
  await fetch("/api/actions/request-attendance", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), session_name: sessionName }),
  });
});

document.getElementById("btn-open-exam").addEventListener("click", async () => {
  const res = await fetch("/api/exam-config");
  const cfg = await res.json();
  document.getElementById("exam-mode-check").checked = Boolean(cfg.exam_mode);
  document.getElementById("exam-autokill-check").checked = Boolean(cfg.auto_kill);
  document.getElementById("exam-banned-input").value = (cfg.banned_processes || []).join(", ");
  elExamModal.classList.remove("hidden");
});

document.getElementById("btn-save-exam").addEventListener("click", async () => {
  const raw = document.getElementById("exam-banned-input").value;
  const list = raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  await fetch("/api/exam-config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      exam_mode: document.getElementById("exam-mode-check").checked,
      auto_kill: document.getElementById("exam-autokill-check").checked,
      banned_processes: list,
    }),
  });
  elExamModal.classList.add("hidden");
});

document.getElementById("btn-enforce-exam").addEventListener("click", async () => {
  await fetch("/api/actions/exam-enforce", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds() }),
  });
  elExamModal.classList.add("hidden");
});

elBtnDemo.addEventListener("click", async () => {
  if (!demoRunning) {
    await fetch("/api/actions/demo-start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_ids: getTargetClientIds() }),
    });
    demoRunning = true;
    elBtnDemo.textContent = "Yansıtmayı Durdur";
    elBtnDemo.classList.add("active-control");
  } else {
    await fetch("/api/actions/demo-stop", { method: "POST" });
    demoRunning = false;
    elBtnDemo.textContent = "Ekranımı Yansıt";
    elBtnDemo.classList.remove("active-control");
  }
});

// Server shutdown & remote student agent stop/uninstall
document.getElementById("btn-shutdown-server").addEventListener("click", async () => {
  if (!window.confirm("Öğretmen sunucusu tamamen kapatılsın mı?")) return;
  try {
    await fetch("/api/server/shutdown", { method: "POST" });
    elWsStatus.textContent = "Sunucu kapatıldı.";
    elWsDot.className = "brand-dot disconnected";
    alert("Öğretmen sunucusu kapatıldı. Bu sekmeyi kapatabilirsiniz.");
  } catch (e) {}
});

document.getElementById("btn-agent-stop").addEventListener("click", async () => {
  if (!window.confirm("Hedef bilgisayarlarda öğrenci ajanı durdurulsun mu?")) return;
  await fetch("/api/actions/agent-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), action: "stop" }),
  });
  elPowerModal.classList.add("hidden");
});

document.getElementById("btn-agent-uninstall").addEventListener("click", async () => {
  if (
    !window.confirm(
      "DİKKAT: Hedef bilgisayarlarda öğrenci ajanı Görev Zamanlayıcı'dan silinip tamamen kaldırılsın mı?"
    )
  ) {
    return;
  }
  await fetch("/api/actions/agent-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), action: "uninstall" }),
  });
  elPowerModal.classList.add("hidden");
});

// v2 UI: Clear messages, Mini Quiz, Screenshots archive
document.getElementById("btn-clear-messages").addEventListener("click", async () => {
  if (!window.confirm("Tüm mesaj ve yardım istekleri temizlensin mi?")) return;
  await fetch("/api/messages", { method: "DELETE" });
});

const elQuizModal = document.getElementById("quiz-modal");
const elQuizResultsBox = document.getElementById("quiz-results-box");
const elQuizTypeSelect = document.getElementById("quiz-type-select");
const elQuizOptionsInput = document.getElementById("quiz-options-input");
const elQuizImageInput = document.getElementById("quiz-image-input");
const elQuizImgWrap = document.getElementById("quiz-image-preview-wrap");
const elQuizImgPreview = document.getElementById("quiz-image-preview");
const elScreenshotsModal = document.getElementById("screenshots-modal");
const elScreenshotsList = document.getElementById("screenshots-list");
let pendingQuizImageB64 = "";

if (elMsgFilterClient) {
  elMsgFilterClient.addEventListener("change", renderMessages);
}

async function sendPrivateChatMessage() {
  if (!activeChatClientId) return;
  const text = elChatModalInput.value.trim();
  if (!text) return;
  elChatModalInput.value = "";
  await fetch("/api/actions/send-message", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: [activeChatClientId], text }),
  });
}

document.getElementById("btn-chat-modal-send").addEventListener("click", sendPrivateChatMessage);
elChatModalInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendPrivateChatMessage();
});

elQuizTypeSelect.addEventListener("change", () => {
  elQuizOptionsInput.classList.toggle("hidden", elQuizTypeSelect.value === "open");
});

elQuizImageInput.addEventListener("change", () => {
  const file = elQuizImageInput.files && elQuizImageInput.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const dataUrl = String(reader.result || "");
    const idx = dataUrl.indexOf(",");
    pendingQuizImageB64 = idx >= 0 ? dataUrl.slice(idx + 1) : "";
    elQuizImgPreview.src = dataUrl;
    elQuizImgWrap.classList.remove("hidden");
  };
  reader.readAsDataURL(file);
});

document.getElementById("btn-clear-quiz-img").addEventListener("click", () => {
  pendingQuizImageB64 = "";
  elQuizImageInput.value = "";
  elQuizImgWrap.classList.add("hidden");
});

function renderQuizResults(quiz) {
  if (!quiz || !quiz.question) {
    elQuizResultsBox.innerHTML = `<div class="muted-text">Henüz aktif soru yok.</div>`;
    return;
  }
  const answers = Object.values(quiz.answers || {});
  const total = answers.length;

  if (quiz.quiz_type === "open") {
    const rowsHtml =
      answers.length === 0
        ? `<div class="muted-text">Henüz öğrenci yanıtı gelmedi.</div>`
        : answers
            .map((a) => {
              const who = a.student_name ? `${a.hostname} • ${a.student_name}` : a.hostname;
              return `
                <div class="quiz-bar-row">
                  <strong>${escapeHtml(who)}</strong>
                  <div style="color:#e2e8f0;">${escapeHtml(a.option_text)}</div>
                </div>
              `;
            })
            .join("");
    elQuizResultsBox.innerHTML = `<div class="muted-text" style="margin-bottom:4px;">Açık Uçlu • Toplam Yanıt: ${total} ${quiz.active ? "• Canlı" : "• Kapalı"}</div>${rowsHtml}`;
    return;
  }

  const opts = quiz.options || [];
  const counts = opts.map(() => 0);
  for (const a of answers) {
    if (a.option_index >= 0 && a.option_index < counts.length) counts[a.option_index] += 1;
  }
  const barsHtml = opts
    .map((opt, i) => {
      const c = counts[i];
      const pct = total > 0 ? Math.round((c / total) * 100) : 0;
      return `
        <div class="quiz-bar-row">
          <div style="display:flex; justify-content:space-between;">
            <strong>${escapeHtml(opt)}</strong>
            <span>${c} oy (${pct}%)</span>
          </div>
          <div class="bar-bg"><div class="bar-fill" style="width:${pct}%"></div></div>
        </div>
      `;
    })
    .join("");
  elQuizResultsBox.innerHTML = `<div class="muted-text" style="margin-bottom:4px;">Toplam Yanıt: ${total} ${quiz.active ? "• Canlı" : "• Kapalı"}</div>${barsHtml}`;
}

document.getElementById("btn-open-quiz").addEventListener("click", async () => {
  try {
    const res = await fetch("/api/quiz/status");
    const data = await res.json();
    renderQuizResults(data.quiz);
  } catch (e) {}
  elQuizModal.classList.remove("hidden");
});

document.getElementById("btn-quiz-start").addEventListener("click", async () => {
  const quizType = elQuizTypeSelect.value;
  const question = document.getElementById("quiz-question-input").value.trim();
  const options =
    quizType === "choice"
      ? elQuizOptionsInput.value
          .split(";")
          .map((s) => s.trim())
          .filter(Boolean)
      : [];
  if (!question) {
    alert("Lütfen soru metnini girin.");
    return;
  }
  if (quizType === "choice" && options.length < 2) {
    alert("Çoktan seçmeli soru için noktalı virgülle ayrılmış en az 2 seçenek girin.");
    return;
  }
  const res = await fetch("/api/quiz/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      client_ids: getTargetClientIds(),
      quiz_type: quizType,
      question,
      options,
      image_b64: pendingQuizImageB64,
    }),
  });
  if (res.ok) {
    const d = await res.json();
    renderQuizResults(d.quiz);
  }
});

document.getElementById("btn-quiz-stop").addEventListener("click", async () => {
  await fetch("/api/quiz/stop", { method: "POST" });
});

async function refreshScreenshotsList() {
  const res = await fetch("/api/screenshots");
  const data = await res.json();
  const items = data.screenshots || [];
  if (items.length === 0) {
    elScreenshotsList.innerHTML = `<div class="muted-text">Henüz ekran görüntüsü alınmadı.</div>`;
    return;
  }
  elScreenshotsList.innerHTML = items
    .map(
      (s) => `
      <div class="submission-item">
        <span>${escapeHtml(s.filename)} <small class="muted-text">(${(s.size_bytes / 1024).toFixed(1)} KB)</small></span>
        <a href="${encodeURI(s.url)}" download>İndir</a>
      </div>
    `
    )
    .join("");
}

document.getElementById("btn-open-screenshots").addEventListener("click", async () => {
  await refreshScreenshotsList();
  elScreenshotsModal.classList.remove("hidden");
});

document.getElementById("btn-take-screenshot-now").addEventListener("click", async () => {
  const res = await fetch("/api/actions/screenshot", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds() }),
  });
  const data = await res.json();
  await refreshScreenshotsList();
  alert(`${data.count} bilgisayarın ekran görüntüsü kaydedildi.`);
});

// v3 UI: Shared Folder, Class Chat, Timer, Code Snippet, Group Selector, Done Reset & Settings
document.getElementById("pill-done-reset").addEventListener("click", async () => {
  if (!window.confirm("Tüm öğrencilerin 'Bitirdim' işareti sıfırlansın mı?")) return;
  await fetch("/api/actions/reset-done", { method: "POST" });
});

document.getElementById("select-by-group").addEventListener("change", (e) => {
  const grp = e.target.value;
  if (!grp) return;
  state.selectedIds.clear();
  for (const c of state.clients.values()) {
    if (c.online && c.group_name === grp) state.selectedIds.add(c.client_id);
  }
  e.target.value = "";
  renderAll();
});

// Shared Folder
const elSharedModal = document.getElementById("shared-modal");
const elSharedStatus = document.getElementById("shared-status-label");
const elBtnToggleShared = document.getElementById("btn-toggle-shared");
const elSharedFilesList = document.getElementById("shared-files-list");
let sharedEnabledState = true;

async function refreshSharedFolder() {
  const res = await fetch("/api/shared-folder");
  if (!res.ok) return;
  const data = await res.json();
  sharedEnabledState = Boolean(data.enabled);
  elSharedStatus.textContent = sharedEnabledState ? "Durum: AÇIK (Öğrenciler paylaşabilir)" : "Durum: KAPALI";
  elBtnToggleShared.textContent = sharedEnabledState ? "Ortak Klasörü Kapat" : "Ortak Klasörü Aç";
  const files = data.files || [];
  if (files.length === 0) {
    elSharedFilesList.innerHTML = `<div class="muted-text">Henüz ortak dosya yok.</div>`;
    return;
  }
  elSharedFilesList.innerHTML = files
    .map(
      (f) => `
      <div class="submission-item">
        <span>${escapeHtml(f.filename)} <small class="muted-text">(${(f.size_bytes / 1024).toFixed(1)} KB)</small></span>
        <div style="display:flex; gap:10px; align-items:center;">
          <a href="/api/shared-folder/download/${encodeURIComponent(f.filename)}" download>İndir</a>
          <button class="msg-del-btn" data-del-shared="${escapeHtml(f.filename)}" title="Dosyayı sil">×</button>
        </div>
      </div>
    `
    )
    .join("");

  elSharedFilesList.querySelectorAll("[data-del-shared]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fn = btn.getAttribute("data-del-shared");
      await fetch(`/api/shared-folder/${encodeURIComponent(fn)}`, { method: "DELETE" });
      refreshSharedFolder();
    });
  });
}

document.getElementById("btn-open-shared").addEventListener("click", async () => {
  await refreshSharedFolder();
  elSharedModal.classList.remove("hidden");
});

elBtnToggleShared.addEventListener("click", async () => {
  await fetch("/api/shared-folder/toggle", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled: !sharedEnabledState }),
  });
  await refreshSharedFolder();
});

document.getElementById("btn-upload-shared").addEventListener("click", async () => {
  const inp = document.getElementById("shared-upload-input");
  const file = inp.files && inp.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  await fetch("/api/shared-folder/upload", { method: "POST", body: fd });
  inp.value = "";
  await refreshSharedFolder();
});

// Class Chat (Student-to-Student controlled by teacher)
const elClassChatModal = document.getElementById("classchat-modal");
const elClassChatStatus = document.getElementById("classchat-status-label");
const elBtnToggleClassChat = document.getElementById("btn-toggle-classchat");
const elClassChatThread = document.getElementById("classchat-thread");
const elClassChatInput = document.getElementById("classchat-input");
let classChatEnabledState = false;

function renderClassChatModal(data) {
  if (!data) return;
  classChatEnabledState = Boolean(data.enabled);
  elClassChatStatus.textContent = classChatEnabledState ? "Durum: AÇIK" : "Durum: KAPALI";
  elBtnToggleClassChat.textContent = classChatEnabledState ? "Sınıf Sohbetini Kapat" : "Sınıf Sohbetini Aç";
  const msgs = data.messages || [];
  if (msgs.length === 0) {
    elClassChatThread.innerHTML = `<div class="muted-text" style="margin:auto;">Sınıf sohbetinde henüz mesaj yok.</div>`;
    return;
  }
  elClassChatThread.innerHTML = msgs
    .map(
      (m) => `
      <div class="chat-bubble ${m.client_id === "TEACHER" ? "teacher" : "student"}">
        <div style="display:flex; justify-content:space-between; gap:8px; font-size:11px; color:var(--muted); margin-bottom:2px;">
          <strong>${escapeHtml(m.sender_name)}</strong>
          <button class="msg-del-btn" data-del-cc="${m.id}" title="Sil">×</button>
        </div>
        <div>${escapeHtml(m.text)}</div>
      </div>
    `
    )
    .join("");
  elClassChatThread.scrollTop = elClassChatThread.scrollHeight;
  elClassChatThread.querySelectorAll("[data-del-cc]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await fetch(`/api/class-chat/${encodeURIComponent(btn.getAttribute("data-del-cc"))}`, { method: "DELETE" });
    });
  });
}

document.getElementById("btn-open-classchat").addEventListener("click", async () => {
  const res = await fetch("/api/class-chat");
  if (res.ok) renderClassChatModal(await res.json());
  elClassChatModal.classList.remove("hidden");
});

elBtnToggleClassChat.addEventListener("click", async () => {
  await fetch("/api/class-chat/toggle", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled: !classChatEnabledState }),
  });
});

document.getElementById("btn-clear-classchat").addEventListener("click", async () => {
  if (!window.confirm("Sınıf sohbeti tamamen temizlensin mi?")) return;
  await fetch("/api/class-chat", { method: "DELETE" });
});

async function sendTeacherClassChat() {
  const text = elClassChatInput.value.trim();
  if (!text) return;
  elClassChatInput.value = "";
  await fetch("/api/class-chat/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}
document.getElementById("btn-classchat-send").addEventListener("click", sendTeacherClassChat);
elClassChatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendTeacherClassChat();
});

// Timer
const elTimerModal = document.getElementById("timer-modal");
document.getElementById("btn-open-timer").addEventListener("click", () => elTimerModal.classList.remove("hidden"));
document.getElementById("btn-timer-start").addEventListener("click", async () => {
  const label = document.getElementById("timer-label-input").value.trim() || "Süre";
  const minutes = Number(document.getElementById("timer-minutes-input").value) || 10;
  const auto_lock = document.getElementById("timer-autolock-check").checked;
  await fetch("/api/actions/timer-start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), minutes, label, auto_lock }),
  });
  elTimerModal.classList.add("hidden");
});
document.getElementById("btn-timer-stop").addEventListener("click", async () => {
  await fetch("/api/actions/timer-stop", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds() }),
  });
  elTimerModal.classList.add("hidden");
});

// Code / Text Snippet
const elSnippetModal = document.getElementById("snippet-modal");
document.getElementById("btn-open-snippet").addEventListener("click", () => elSnippetModal.classList.remove("hidden"));
document.getElementById("btn-send-snippet").addEventListener("click", async () => {
  const title = document.getElementById("snippet-title-input").value.trim() || "Ders Kodu";
  const content = document.getElementById("snippet-content-input").value;
  if (!content.trim()) return;
  await fetch("/api/actions/push-snippet", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), title, content }),
  });
  elSnippetModal.classList.add("hidden");
});

// Settings
const elSettingsModal = document.getElementById("settings-modal");
document.getElementById("btn-open-settings").addEventListener("click", async () => {
  const res = await fetch("/api/settings");
  if (res.ok) {
    const d = await res.json();
    document.getElementById("settings-net-alert-input").value = d.network_alert_mbps || 5;
    document.getElementById("settings-start-locked-check").checked = Boolean(d.start_locked);
    document.getElementById("settings-lock-msg-input").value = d.lock_message || "";
  }
  document.getElementById("settings-password-input").value = "";
  elSettingsModal.classList.remove("hidden");
});
document.getElementById("btn-save-settings").addEventListener("click", async () => {
  const pw = document.getElementById("settings-password-input").value.trim();
  const mbps = Number(document.getElementById("settings-net-alert-input").value) || 5;
  const startLocked = document.getElementById("settings-start-locked-check").checked;
  const lockMessage = document.getElementById("settings-lock-msg-input").value.trim();
  const res = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      teacher_password: pw || null,
      network_alert_mbps: mbps,
      start_locked: startLocked,
      lock_message: lockMessage || null,
    }),
  });
  if (res.ok) {
    state.networkAlertMbps = mbps;
    renderAll();
    elSettingsModal.classList.add("hidden");
    alert("Ayarlar kaydedildi!");
  }
});

// v3.1: Light/Dark Theme, Audio Mute/Unmute, End Lesson
const elThemeBtn = document.getElementById("btn-toggle-theme");
function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem("dravan_theme", theme);
  if (elThemeBtn) elThemeBtn.textContent = theme === "light" ? "🌙" : "☀️";
}
applyTheme(localStorage.getItem("dravan_theme") || "dark");
if (elThemeBtn) {
  elThemeBtn.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(cur === "dark" ? "light" : "dark");
  });
}

document.getElementById("btn-mute-all").addEventListener("click", async () => {
  await fetch("/api/actions/audio-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), muted: true }),
  });
});

document.getElementById("btn-unmute-all").addEventListener("click", async () => {
  await fetch("/api/actions/audio-control", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), muted: false }),
  });
});

document.getElementById("btn-end-lesson").addEventListener("click", async () => {
  if (
    !window.confirm(
      "Dersi Bitir: Öğrenci masaüstleri arşivlenecek, tarayıcılar kapatılacak ve ekranlar kilitlenecek (Korumalı cihazlar atlanır). Devam edilsin mi?"
    )
  ) {
    return;
  }
  await fetch("/api/actions/end-lesson", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds() }),
  });
});

// v3.1: Website Control / Blocklist UI
const elWebFilterInput = document.getElementById("web-filter-domains-input");
document.querySelectorAll(".web-preset-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const preset = btn.getAttribute("data-domains") || "";
    const cur = elWebFilterInput.value.trim();
    elWebFilterInput.value = cur ? `${cur}, ${preset}` : preset;
  });
});

document.getElementById("btn-web-filter-apply").addEventListener("click", async () => {
  const domains = elWebFilterInput.value
    .split(/[,;\n]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (domains.length === 0) {
    alert("Lütfen en az bir web sitesi girin (örn. youtube.com).");
    return;
  }
  await fetch("/api/actions/web-filter", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), domains }),
  });
  elNetCtrlModal.classList.add("hidden");
});

document.getElementById("btn-web-filter-clear").addEventListener("click", async () => {
  await fetch("/api/actions/web-filter", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_ids: getTargetClientIds(), domains: [] }),
  });
  elWebFilterInput.value = "";
  elNetCtrlModal.classList.add("hidden");
});

// v3.2: Grid screen preview pause / resume toggle (saves CPU & bandwidth on 25+ PCs)
const elBtnTogglePreview = document.getElementById("btn-toggle-preview");
if (elBtnTogglePreview) {
  elBtnTogglePreview.addEventListener("click", () => {
    state.previewPaused = !state.previewPaused;
    elBtnTogglePreview.textContent = state.previewPaused ? "▶ Önizleme" : "⏸ Önizleme";
    elBtnTogglePreview.classList.toggle("active-control", state.previewPaused);
    sendWs("set_preview_paused", { paused: state.previewPaused });
  });
}
