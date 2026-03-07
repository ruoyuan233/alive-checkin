const apiKeyInput = document.getElementById("apiKey");
const keyMsg = document.getElementById("keyMsg");
const statusBox = document.getElementById("statusBox");
const actionMsg = document.getElementById("actionMsg");
const settingsEmail = document.getElementById("settingsEmail");
const settingsTimeout = document.getElementById("settingsTimeout");
const settingsMsg = document.getElementById("settingsMsg");

function getSavedKey() {
  return localStorage.getItem("alive_api_key") || "";
}

function saveKey() {
  localStorage.setItem("alive_api_key", apiKeyInput.value.trim());
  keyMsg.innerHTML = '<span class="success">API key saved in this browser.</span>';
}

function clearKey() {
  localStorage.removeItem("alive_api_key");
  apiKeyInput.value = "";
  keyMsg.innerHTML = '<span class="danger">API key cleared.</span>';
  statusBox.textContent = "Please enter an API key first.";
}

async function apiFetch(path, method = "GET") {
  const key = getSavedKey();
  const headers = {};

  if (key) {
    headers["X-API-Key"] = key;
  }

  const res = await fetch(path, {
    method,
    headers,
  });

  const text = await res.text();

  let data;
  try {
    data = JSON.parse(text);
  } catch {
    data = { raw: text };
  }

  if (!res.ok) {
    throw new Error(JSON.stringify(data, null, 2));
  }

  return data;
}

async function loadStatus() {
  const key = getSavedKey();
  if (!key) {
    statusBox.textContent = "Please enter an API key first.";
    return;
  }

  statusBox.textContent = "Loading...";
  try {
    const data = await apiFetch("/status", "GET");
    statusBox.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    statusBox.textContent = "Failed to load status:\n" + err.message;
  }
}

async function doCheckin() {
  actionMsg.textContent = "Submitting checkin...";
  try {
    const data = await apiFetch("/checkin", "POST");
    actionMsg.innerHTML =
      '<span class="success">Checkin success.</span><pre>' +
      JSON.stringify(data, null, 2) +
      "</pre>";
    await loadStatus();
  } catch (err) {
    actionMsg.innerHTML =
      '<span class="danger">Checkin failed.</span><pre>' +
      err.message +
      "</pre>";
  }
}

async function scanNow() {
  actionMsg.textContent = "Scanning...";
  try {
    const data = await apiFetch("/scan_and_notify", "POST");
    actionMsg.innerHTML =
      '<span class="success">Scan finished.</span><pre>' +
      JSON.stringify(data, null, 2) +
      "</pre>";
    await loadStatus();
  } catch (err) {
    actionMsg.innerHTML =
      '<span class="danger">Scan failed.</span><pre>' +
      err.message +
      "</pre>";
  }
}

apiKeyInput.value = getSavedKey();
if (getSavedKey()) {
  loadStatus();
  loadSettings();
} else {
  statusBox.textContent = "Please enter an API key first.";
}

async function loadSettings() {
  settingsMsg.textContent = "Loading settings...";
  try {
    const data = await apiFetch("/settings", "GET");

    settingsEmail.value = data.contact_email || "";
    settingsTimeout.value = data.timeout_hours;

    settingsMsg.innerHTML =
      '<span class="success">Settings loaded.</span>';
  } catch (err) {
    settingsMsg.innerHTML =
      '<span class="danger">Failed to load settings.</span><pre>' +
      err.message +
      "</pre>";
  }
}

async function saveSettings() {
  settingsMsg.textContent = "Saving settings...";

  try {
    const payload = {
      contact_email: settingsEmail.value || null,
      timeout_hours: Number(settingsTimeout.value),
    };

    const key = getSavedKey();

    const res = await fetch("/settings", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": key,
      },
      body: JSON.stringify(payload),
    });

    const data = await res.json();

    if (!res.ok) {
      throw new Error(JSON.stringify(data, null, 2));
    }

    settingsMsg.innerHTML =
      '<span class="success">Settings saved.</span>';
  } catch (err) {
    settingsMsg.innerHTML =
      '<span class="danger">Save failed.</span><pre>' +
      err.message +
      "</pre>";
  }
}