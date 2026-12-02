const $ = selector => document.querySelector(selector);
const authDialog = $('#authDialog');
const reminderEditor = $('#reminderEditor');
const settingsForm = $('#settingsForm');
const checkinButton = $('#checkinButton');
const scanButton = $('#scanButton');
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
});
let user = null;
let epoch = 0;
let authMode = 'login';
let statusData = null;
let statusReceivedAt = 0;
let statusRequest = 0;
let settingsRequest = 0;
let actionBusy = false;
let reminderRequest = 0;
let reminderSaving = false;
let reminderAttachments = [];

function message(element, text, tone = 'neutral') {
  if (!element) return;
  element.textContent = text;
  element.dataset.tone = tone;
}

function setUser(next) {
  ++epoch;
  user = next;
  statusData = null;
  $('#accountName').textContent = user ? user.username : '尚未登录';
  $('#openAuth').hidden = Boolean(user);
  $('#logoutButton').hidden = !user;
  if ($('#settingsFields')) $('#settingsFields').disabled = !user;
  if (scanButton) scanButton.disabled = !user;
  if (reminderEditor?.open) reminderEditor.close();
  settingsForm?.reset();
  message($('#settingsMsg'), '');
  message($('#checkinMsg'), '');
  paintStatus();
}

async function api(path, method = 'GET', payload) {
  const current = epoch;
  const multipart = payload instanceof FormData;
  const response = await fetch(path, {
    method, credentials: 'same-origin',
    headers: { 'X-Requested-With': 'AliveCheckin', ...(payload !== undefined && !multipart ? { 'Content-Type': 'application/json' } : {}) },
    ...(payload !== undefined ? { body: multipart ? payload : JSON.stringify(payload) } : {}),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && current === epoch && !path.startsWith('auth/')) setUser(null);
    let detail = data?.detail;
    if (detail?.error === 'email_send_failed') detail = '提醒邮件发送失败，系统会在下次检查时重试。';
    else if (detail?.error === 'no checkin yet') detail = '请先完成第一次签到。';
    else if (detail?.error === 'contact_email not set. POST /settings first') detail = '请先设置提醒邮箱。';
    else if (detail === 'attachments_too_large' || (multipart && response.status === 413)) detail = '附件合计不能超过 10 MiB。';
    else if (detail === 'too_many_attachments') detail = '最多可保存 5 个附件。';
    else if (detail === 'invalid_reminder_settings') detail = '请检查主题和正文的格式。';
    else if (['invalid_attachment_upload', 'invalid_attachment_filename'].includes(detail)) detail = '无法读取附件，请检查文件并重试。';
    if (typeof detail !== 'string') detail = response.status === 422 ? '请检查用户名、密码、邮箱或超时时间的格式。' : `请求失败（HTTP ${response.status}）。`;
    throw new Error(detail);
  }
  return data;
}

function duration(seconds) {
  seconds = Math.max(0, Math.floor(seconds));
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor(seconds % 86400 / 3600);
  const minutes = Math.floor(seconds % 3600 / 60);
  const rest = seconds % 60;
  return `${days ? days + ' 天 ' : ''}${[hours, minutes, rest].map(n => String(n).padStart(2, '0')).join(':')}`;
}

function paintStatus() {
  const time = $('#lastCheckinTime');
  const hasTime = Boolean(user && statusData?.last_checkin);
  time.hidden = !hasTime;
  $('#noCheckinTime').hidden = hasTime;
  if (!hasTime) {
    time.textContent = '';
    time.removeAttribute('datetime');
    message($('#checkinState'), user ? '尚未签到' : '未登录');
    $('#lastCheckinHours').textContent = user ? '完成第一次签到后开始你的计时。' : '登录后查看自己的签到状态。';
    return;
  }
  time.dateTime = statusData.last_checkin;
  time.textContent = dateFormat.format(new Date(statusData.last_checkin));
  const elapsed = statusData.hours_since_checkin * 3600 + (Date.now() - statusReceivedAt) / 1000;
  const remaining = statusData.timeout_hours * 3600 - elapsed;
  message($('#checkinState'), remaining < 0 ? '已超时' : '签到正常', remaining < 0 ? 'timeout' : 'success');
  $('#lastCheckinHours').textContent = `${remaining < 0 ? '已超时 ' : '距离提醒还剩 '}${duration(Math.abs(remaining))} · 阈值 ${statusData.timeout_hours} 小时`;
}

async function loadStatus() {
  const current = epoch;
  const request = ++statusRequest;
  if (!user) return paintStatus();
  try {
    const data = await api('./status');
    if (current !== epoch || request !== statusRequest) return;
    statusData = data;
    statusReceivedAt = Date.now();
    paintStatus();
  } catch (error) {
    if (current !== epoch || request !== statusRequest) return;
    message($('#checkinState'), '读取失败', 'error');
    $('#lastCheckinHours').textContent = error.message;
  }
}

async function loadSettings(payload) {
  if (!user || !settingsForm) return;
  const current = epoch;
  const request = ++settingsRequest;
  $('#settingsFields').disabled = true;
  try {
    const data = await api('./settings', payload === undefined ? 'GET' : 'POST', payload);
    if (current !== epoch || request !== settingsRequest) return;
    $('#settingsEmail').value = data.contact_email || '';
    $('#settingsTimeout').value = data.timeout_hours;
    message($('#settingsMsg'), payload === undefined ? '设置已读取。' : '设置已保存。', 'success');
    if (payload !== undefined) await loadStatus();
  } catch (error) {
    if (current === epoch && request === settingsRequest) message($('#settingsMsg'), error.message, 'error');
  } finally {
    if (request === settingsRequest) $('#settingsFields').disabled = !user;
  }
}

function chooseMode(mode) {
  authMode = mode;
  const registering = mode === 'register';
  $('#authTitle').textContent = registering ? '注册新账号' : '登录账号';
  $('#authSubmit').textContent = registering ? '注册并登录' : '登录';
  $('#chooseLogin').setAttribute('aria-pressed', String(!registering));
  $('#chooseRegister').setAttribute('aria-pressed', String(registering));
  $('#confirmPasswordField').hidden = !registering;
  $('#confirmPassword').required = registering;
  $('#password').autocomplete = registering ? 'new-password' : 'current-password';
  message($('#authMsg'), '');
}

function openAuth() {
  if (!authDialog.open) authDialog.showModal();
  $('#username').focus();
}

function renderReminderAttachments(files) {
  const list = $('#settingsAttachments');
  reminderAttachments = files;
  list.replaceChildren();
  list.hidden = files.length === 0;
  for (const file of files) {
    const item = document.createElement('li');
    const label = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.value = file.id;
    label.append(checkbox, `移除 ${file.filename}（${(file.size_bytes / 1024).toFixed(1)} KiB）`);
    item.append(label);
    list.append(item);
  }
}

$('#openReminderEditor')?.addEventListener('click', async () => {
  if (!user) return openAuth();
  const request = ++reminderRequest;
  $('#reminderEditorFields').disabled = true;
  message($('#reminderEditorMsg'), '正在读取…');
  reminderEditor.showModal();
  try {
    const data = await api('./settings');
    if (request !== reminderRequest || !reminderEditor.open) return;
    $('#settingsSubject').value = data.email_subject ?? '';
    $('#settingsBody').value = data.email_body ?? '';
    renderReminderAttachments(data.attachments);
    $('#reminderEditorFields').disabled = false;
    message($('#reminderEditorMsg'), '');
  } catch (error) {
    if (request === reminderRequest) message($('#reminderEditorMsg'), error.message, 'error');
  }
});

$('#closeReminderEditor')?.addEventListener('click', () => reminderEditor.close());
reminderEditor?.addEventListener('cancel', event => {
  if (reminderSaving) event.preventDefault();
});
reminderEditor?.addEventListener('close', () => {
  ++reminderRequest;
  $('#reminderEditorForm').reset();
  renderReminderAttachments([]);
});

$('#reminderEditorForm')?.addEventListener('submit', async event => {
  event.preventDefault();
  if (!user || reminderSaving) return;
  const input = $('#settingsFiles');
  const files = Array.from(input.files);
  const removed = Array.from($('#settingsAttachments').querySelectorAll('input:checked'), item => Number(item.value));
  const kept = reminderAttachments.filter(file => !removed.includes(file.id));
  const feedback = $('#reminderEditorMsg');
  if (kept.length + files.length > Number(input.dataset.maxFiles)) {
    return message(feedback, '最多可保存 5 个附件。', 'error');
  }
  const bytes = kept.reduce((sum, file) => sum + file.size_bytes, 0) + files.reduce((sum, file) => sum + file.size, 0);
  if (bytes > Number(input.dataset.maxBytes)) {
    return message(feedback, '附件合计不能超过 10 MiB。', 'error');
  }
  const form = new FormData();
  form.append('settings', JSON.stringify({
    email_subject: $('#settingsSubject').value,
    email_body: $('#settingsBody').value,
    remove_attachment_ids: removed,
  }));
  for (const file of files) form.append('attachments', file);

  const request = reminderRequest;
  reminderSaving = true;
  $('#reminderEditorFields').disabled = true;
  $('#closeReminderEditor').disabled = true;
  message(feedback, '正在保存…');
  try {
    await api('./settings', 'PUT', form);
    if (request === reminderRequest && reminderEditor.open) {
      reminderEditor.close();
      message($('#settingsMsg'), '邮件内容已保存。', 'success');
    }
  } catch (error) {
    if (request === reminderRequest) message(feedback, error.message, 'error');
  } finally {
    reminderSaving = false;
    $('#closeReminderEditor').disabled = false;
    if (request === reminderRequest && reminderEditor.open) $('#reminderEditorFields').disabled = false;
  }
});

$('#openAuth').addEventListener('click', openAuth);
$('#closeAuth').addEventListener('click', () => authDialog.close());
$('#chooseLogin').addEventListener('click', () => chooseMode('login'));
$('#chooseRegister').addEventListener('click', () => chooseMode('register'));
$('#authForm').addEventListener('submit', async event => {
  event.preventDefault();
  if ($('#authSubmit').disabled) return;
  if (authMode === 'register' && $('#password').value !== $('#confirmPassword').value) return message($('#authMsg'), '两次输入的密码不一致。', 'error');
  const payload = { username: $('#username').value.trim(), password: $('#password').value };
  const mode = authMode;
  for (const id of ['authSubmit', 'chooseLogin', 'chooseRegister']) $('#' + id).disabled = true;
  try {
    const account = await api('auth/' + (mode === 'register' ? 'register' : 'login'), 'POST', payload);
    setUser(account);
    authDialog.close();
    $('#authForm').reset();
    chooseMode('login');
    await Promise.all([loadStatus(), loadSettings()]);
  } catch (error) {
    message($('#authMsg'), error.message || '连接失败，请重试。', 'error');
  } finally {
    for (const id of ['authSubmit', 'chooseLogin', 'chooseRegister']) $('#' + id).disabled = false;
  }
});

$('#logoutButton').addEventListener('click', async () => {
  $('#logoutButton').disabled = true;
  try {
    await api('auth/logout', 'POST');
    setUser(null);
  } catch (error) {
    message($('#checkinMsg'), '退出失败，请重试。' + error.message, 'error');
  } finally {
    $('#logoutButton').disabled = false;
  }
});

async function action(scan = false) {
  if (!user) return openAuth();
  if (actionBusy) return;
  const current = epoch;
  actionBusy = true;
  checkinButton.disabled = true;
  if (scanButton) scanButton.disabled = true;
  message($('#checkinMsg'), scan ? '正在检查…' : '正在签到…');
  try {
    const data = await api(scan ? './scan_and_notify' : './checkin', 'POST');
    if (current !== epoch) return;
    message($('#checkinMsg'), scan ? (data.notified ? '提醒邮件已发送。' : data.timeout ? '本次签到已有提醒记录。' : '签到仍在有效时间内。') : '签到成功，已重新开始你的计时。', 'success');
    await loadStatus();
  } catch (error) {
    if (current === epoch) message($('#checkinMsg'), error.message || '连接失败，请重试。', 'error');
  } finally {
    actionBusy = false;
    checkinButton.disabled = false;
    if (scanButton) scanButton.disabled = !user;
  }
}
checkinButton.addEventListener('click', () => action());
scanButton?.addEventListener('click', () => action(true));
$('#refreshStatus')?.addEventListener('click', loadStatus);
$('#loadSettings')?.addEventListener('click', () => loadSettings());
settingsForm?.addEventListener('submit', event => {
  event.preventDefault();
  loadSettings({ contact_email: $('#settingsEmail').value.trim() || null, timeout_hours: Number($('#settingsTimeout').value) });
});

async function restoreSession() {
  try {
    setUser(await api('auth/me'));
    await Promise.all([loadStatus(), loadSettings()]);
  } catch {
    setUser(null);
  }
}
setUser(null);
restoreSession();
setInterval(paintStatus, 1000);
window.addEventListener('pageshow', event => { if (event.persisted) restoreSession(); });
