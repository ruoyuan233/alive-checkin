const checkinButton = document.getElementById("checkinButton");
const checkinMsg = document.getElementById("checkinMsg");
const checkinState = document.getElementById("checkinState");
const lastCheckinTime = document.getElementById("lastCheckinTime");
const noCheckinTime = document.getElementById("noCheckinTime");
const lastCheckinHours = document.getElementById("lastCheckinHours");
const scanButton = document.getElementById("scanButton");
const quickKeyDialog = document.getElementById("quickKeyDialog");
const keyForm = document.getElementById("keyForm");
const apiKeyInput = document.getElementById("apiKey");
const keyStorage = "alive_api_key";
const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});
let statusRequest = 0;

function getSavedKey() {
  return localStorage.getItem(keyStorage) || "";
}

function setMessage(element, text, tone = "neutral") {
  element.textContent = text;
  element.dataset.tone = tone;
}

function apiError(status, detail) {
  if (status === 401) return "API Key 无效，请在管理页更新密钥。";
  if (detail === "API_KEY is not set on server") return "服务端尚未配置 API Key。";
  if (detail?.error === "contact_email not set. POST /settings first") return "请先设置提醒邮箱。";
  if (detail?.error === "no checkin yet") return "请先完成一次签到。";
  if (detail?.error?.startsWith("email_send_failed:")) return "已超时，提醒邮件发送失败。";
  if (status === 422) return "请检查提醒邮箱和超时时间的格式。";
  return `服务返回错误（HTTP ${status}）。`;
}

async function apiFetch(path, method = "GET", payload) {
  const key = getSavedKey();
  if (!key) throw new Error("请先保存 API Key。");
  const request = { method, headers: { "X-API-Key": key } };
  if (payload !== undefined) {
    request.headers["Content-Type"] = "application/json";
    request.body = JSON.stringify(payload);
  }

  let response;
  try {
    response = await fetch(path, request);
  } catch {
    throw new Error("无法连接服务，请重试。");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(apiError(response.status, data?.detail));
  if (!data) throw new Error("服务返回了无法读取的数据。");
  return data;
}

function renderStatus(label, tone, time = null, detail = "") {
  setMessage(checkinState, label, tone);
  lastCheckinTime.hidden = !time;
  noCheckinTime.hidden = Boolean(time);
  if (time) {
    lastCheckinTime.dateTime = time;
    lastCheckinTime.textContent = dateFormat.format(new Date(time));
  } else {
    lastCheckinTime.removeAttribute("datetime");
    lastCheckinTime.textContent = "";
  }
  lastCheckinHours.textContent = detail;
}

async function loadStatus() {
  const request = ++statusRequest;
  if (!getSavedKey()) {
    renderStatus("未设置密钥", "neutral");
    return;
  }

  try {
    const data = await apiFetch("./status");
    if (request !== statusRequest) return;
    if (!data.last_checkin) {
      renderStatus("尚未签到", "neutral", null, `超时阈值 ${data.timeout_hours} 小时`);
      return;
    }
    renderStatus(
      data.timeout ? "已超时" : "签到正常",
      data.timeout ? "timeout" : "success",
      data.last_checkin,
      `距上次 ${data.hours_since_checkin.toFixed(1)} 小时 · 阈值 ${data.timeout_hours} 小时`,
    );
  } catch (error) {
    if (request === statusRequest) renderStatus("读取失败", "error", null, error.message);
  }
}

async function doCheckin() {
  if (!getSavedKey()) {
    if (quickKeyDialog) {
      document.getElementById("quickKeyForm").reset();
      quickKeyDialog.showModal();
    } else {
      setMessage(checkinMsg, "请先填写并保存 API Key。", "error");
      apiKeyInput.focus();
    }
    return;
  }

  const key = getSavedKey();
  checkinButton.disabled = true;
  if (scanButton) scanButton.disabled = true;
  setMessage(checkinMsg, "正在签到…");
  try {
    const data = await apiFetch("./checkin", "POST");
    if (key !== getSavedKey()) return;
    setMessage(checkinMsg, `签到成功 · ${dateFormat.format(new Date(data.time))}`, "success");
    await loadStatus();
  } catch (error) {
    if (key === getSavedKey()) setMessage(checkinMsg, `签到失败。${error.message}`, "error");
  } finally {
    checkinButton.disabled = false;
    if (scanButton) scanButton.disabled = false;
  }
}

async function scanNow() {
  const key = getSavedKey();
  checkinButton.disabled = true;
  scanButton.disabled = true;
  setMessage(checkinMsg, "正在检查超时状态…");
  try {
    const data = await apiFetch("./scan_and_notify", "POST");
    if (key !== getSavedKey()) return;
    if (data.timeout) {
      const message = data.notified ? `已超时，提醒邮件已发送至 ${data.notified_email}。` : "已超时，这次签到已有提醒记录。";
      setMessage(checkinMsg, message, "timeout");
    } else {
      setMessage(checkinMsg, "检查完成，签到仍在有效时间内。", "success");
    }
    await loadStatus();
  } catch (error) {
    if (key === getSavedKey()) {
      setMessage(checkinMsg, `检查失败。${error.message}`, "error");
      await loadStatus();
    }
  } finally {
    checkinButton.disabled = false;
    scanButton.disabled = false;
  }
}

function bindAdmin() {
  const keyMsg = document.getElementById("keyMsg");
  const settingsForm = document.getElementById("settingsForm");
  const settingsEmail = document.getElementById("settingsEmail");
  const settingsTimeout = document.getElementById("settingsTimeout");
  const settingsMsg = document.getElementById("settingsMsg");
  const settingsButtons = settingsForm.querySelectorAll("button");
  let settingsRequest = 0;

  async function updateSettings(payload) {
    const isSave = payload !== undefined;
    const request = ++settingsRequest;
    settingsButtons.forEach(button => { button.disabled = true; });
    setMessage(settingsMsg, isSave ? "正在保存设置…" : "正在读取设置…");
    try {
      const data = await apiFetch("./settings", isSave ? "POST" : "GET", payload);
      if (request !== settingsRequest) return;
      settingsEmail.value = data.contact_email || "";
      settingsTimeout.value = data.timeout_hours;
      setMessage(settingsMsg, isSave ? "设置已保存。" : "设置已读取。", "success");
      if (isSave) await loadStatus();
    } catch (error) {
      if (request === settingsRequest) setMessage(settingsMsg, `${isSave ? "保存" : "读取"}失败。${error.message}`, "error");
    } finally {
      if (request === settingsRequest) settingsButtons.forEach(button => { button.disabled = false; });
    }
  }

  keyForm.addEventListener("submit", event => {
    event.preventDefault();
    const key = apiKeyInput.value.trim();
    if (!key) {
      setMessage(keyMsg, "请输入 API Key。", "error");
      apiKeyInput.focus();
      return;
    }
    if (key !== getSavedKey()) {
      settingsForm.reset();
      setMessage(checkinMsg, "");
      renderStatus("正在读取", "neutral");
    }
    localStorage.setItem(keyStorage, key);
    apiKeyInput.value = key;
    setMessage(keyMsg, "密钥已保存在此浏览器。", "success");
    loadStatus();
    updateSettings();
  });

  document.getElementById("clearKey").addEventListener("click", () => {
    localStorage.removeItem(keyStorage);
    apiKeyInput.value = "";
    setMessage(keyMsg, "已清除此浏览器中的密钥。");
    setMessage(checkinMsg, "");
    ++settingsRequest;
    settingsForm.reset();
    settingsButtons.forEach(button => { button.disabled = false; });
    setMessage(settingsMsg, "");
    loadStatus();
  });

  settingsForm.addEventListener("submit", event => {
    event.preventDefault();
    updateSettings({
      contact_email: settingsEmail.value || null,
      timeout_hours: Number(settingsTimeout.value),
    });
  });
  document.getElementById("loadSettings").addEventListener("click", () => updateSettings());
  document.getElementById("refreshStatus").addEventListener("click", loadStatus);
  scanButton.addEventListener("click", scanNow);

  apiKeyInput.value = getSavedKey();
  if (apiKeyInput.value) updateSettings();
}

if (quickKeyDialog) {
  const quickKeyForm = document.getElementById("quickKeyForm");
  const quickKeyInput = document.getElementById("quickApiKey");
  quickKeyInput.addEventListener("input", () => quickKeyInput.setCustomValidity(""));
  quickKeyForm.addEventListener("submit", event => {
    event.preventDefault();
    const key = quickKeyInput.value.trim();
    if (!key) {
      quickKeyInput.setCustomValidity("请输入 API Key。");
      quickKeyInput.reportValidity();
      return;
    }
    localStorage.setItem(keyStorage, key);
    quickKeyDialog.close("saved");
    doCheckin();
  });
  document.getElementById("cancelQuickKey").addEventListener("click", () => quickKeyDialog.close("cancel"));
  quickKeyDialog.addEventListener("close", () => {
    quickKeyInput.setCustomValidity("");
    if (quickKeyDialog.returnValue !== "saved") setMessage(checkinMsg, "未填写密钥，签到未提交。");
    quickKeyDialog.returnValue = "";
  });
}

checkinButton.addEventListener("click", doCheckin);
if (keyForm) bindAdmin();
loadStatus();
window.addEventListener("pageshow", event => {
  if (event.persisted) loadStatus();
});
