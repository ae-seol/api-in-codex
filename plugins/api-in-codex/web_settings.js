'use strict';

const $ = id => document.getElementById(id);
const show = (id, visible) => { $(id).hidden = !visible; };
const set = (id, value) => { $(id).textContent = value || ''; };
const lock = (id, disabled) => { $(id).disabled = !!disabled; };
const tabs = (selected, ...ids) => {
  for (const id of ids) $(id).setAttribute('aria-pressed', String(selected === id));
};
let session, busy = false, finished = false, local, context;
let projects = [], choice, chats = [], selected, desired, editing = false;
let picker = false, continuing = false, lastRefresh = 0;
let expires = 0, idleTimer, lifetime;
const expired = 'Settings expired. Open settings again from Codex.';

function notice(message = '', error = false) {
  $('message').setAttribute('role', error ? 'alert' : 'status');
  set('message', message);
  show('message', Boolean(message));
}

async function post(path, token, data, background = false) {
  if (finished || (session && Date.now() >= expires)) {
    closeSettings(expired, false);
    throw new Error(expired);
  }
  if (session && !background) renew();
  let response;
  try {
    response = await fetch(path, {
      method:'POST', credentials:'omit', cache:'no-store', redirect:'error',
      headers:{'Content-Type':'application/json', 'X-Settings-Token':token, 'X-Background':background ? '1' : '0'},
      body:JSON.stringify(data)
    });
  } catch {
    closeSettings('Connection closed. Check Codex before trying again.', false);
    throw new Error('Connection closed.');
  }
  if (response.status === 403) {
    closeSettings(expired, false);
    throw new Error(expired);
  }
  const value = await response.json();
  if (!response.ok || value.error) throw new Error(value.error || 'Check the desktop app.');
  return value;
}
const request = (action, data = {}, background = false) => post('/action', session, {action, ...data}, background);

function renew() {
  expires = Date.now() + lifetime;
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => closeSettings(expired, false), lifetime);
}
function closeSettings(message = 'Settings closed. You can close this tab.', notify = true) {
  if (finished) return;
  finished = true;
  clearTimeout(idleTimer);
  if (notify && session && Date.now() < expires) {
    fetch('/close', {method:'POST', credentials:'omit', keepalive:true,
      headers:{'Content-Type':'application/json','X-Settings-Token':session}, body:'{}'}).catch(() => {});
  }
  session = null;
  $('key').value = $('search').value = '';
  show('app', false);
  show('close', false);
  show('loading', true);
  set('subtitle', 'Settings');
  set('loading', message);
  notice();
  $('app').replaceChildren();
}
$('close').onclick = () => closeSettings();
window.addEventListener('pagehide', () => closeSettings());

async function work(callback, background = false) {
  if (busy || finished) return;
  busy = true;
  $('app').disabled = true;
  if (!background) notice('Working…');
  try {
    await callback();
    if (!background && $('message').textContent === 'Working…') notice();
  } catch (err) {
    if (!finished) notice(err.message || 'Check your connection.', true);
  } finally {
    if (!finished) $('app').disabled = false;
    busy = false;
  }
}
const on = (id, callback) => { $(id).onclick = () => work(callback); };
const result = data => notice(data.answer || 'Opened in Codex.');
const folderName = path => path.split(/[\\/]/).filter(Boolean).pop() || path;

// Never interpolate API data into HTML, styles, attributes that can execute code or URLs.
function entry(row, profile, detail, date, select, open) {
  const button = document.createElement('button');
  button.className = 'item';
  button.title = [row.name, detail].filter(Boolean).join('\n');
  const badge = document.createElement('span');
  badge.className = 'badge' + (profile === 'API' ? ' dark' : '');
  badge.textContent = profile;
  const content = document.createElement('span');
  content.className = 'grow';
  const name = document.createElement('strong');
  name.textContent = row.name;
  content.append(name);
  if (detail) {
    const hint = document.createElement('small');
    hint.textContent = detail;
    content.append(hint);
  }
  button.append(badge, content);
  if (date) {
    const when = document.createElement('small');
    when.className = 'date';
    when.textContent = date;
    button.append(when);
  }
  button.onclick = select;
  button.ondblclick = () => work(open);
  if (date) button.onkeydown = event => {
    if (event.key !== 'Enter' || event.isComposing) return;
    event.preventDefault();
    select();
    work(open);
  };
  return button;
}
function mark(list, index) {
  Array.from($(list).children).forEach((item, i) => item.setAttribute('aria-pressed', String(index === i)));
}

function keyView() {
  const editingKey = !context.ready || editing;
  const typed = Boolean($('key').value);
  show('entry', editingKey);
  show('edit', context.ready);
  show('forget', context.ready && !typed);
  set('edit', editing ? 'Cancel' : 'Edit');
  set('keyState', context.ready ? 'Saved on this computer' : 'Required');
  lock('save', !typed);
  set('run', typed ? 'Save and run ↗' : 'Run ↗');
  lock('run', !typed && editingKey);
  set('speedNotice', editingKey ? '' : context.speedNotice);
  localControls();
}
function clearKey() {
  $('key').value = '';
  editing = false;
  keyView();
}
async function saveKey() {
  const key = $('key').value.trim();
  if (!/^sk-proj-[A-Za-z0-9_-]{16,480}$/.test(key)) throw new Error('Enter a valid project key.');
  $('key').value = '';
  keyView();
  Object.assign(context, await request('save', {revision:context.revision, key}));
  clearKey();
  notice('Key saved.');
}
$('key').oninput = keyView;
$('key').onkeydown = event => {
  if (!event.isComposing && event.key === 'Enter' && !$('save').disabled) work(saveKey);
};
$('edit').onclick = () => {
  editing = !editing;
  $('key').value = '';
  keyView();
  notice();
  if (editing) $('key').focus();
};
on('save', saveKey);
on('forget', async () => {
  if (!confirm('Forget the saved project key on this computer?')) return;
  Object.assign(context, await request('forget', {revision:context.revision}));
  clearKey();
  notice('Key removed from this computer.');
});
on('run', async () => {
  if ($('key').value) await saveKey();
  if (!context.ready || editing) return;
  const auto = (context.windows || context.mac) && $('newAutoReturn').checked;
  result(await request('run', {project:local.path, auto}));
});

function localControls() {
  tabs(continuing ? 'continueLocal' : 'newLocal', 'newLocal', 'continueLocal');
  show('newPanel', !continuing);
  show('newReturnRow', context.windows || context.mac);
  show('chatsPanel', continuing);
  const isAPI = selected?.profile === 'API';
  const keyReady = context.ready && !editing;
  show('returnRow', (context.windows || context.mac) && selected?.profile === 'Codex');
  lock('forkChat', !selected || (!isAPI && !keyReady));
  show('emptyChats', !chats.length);
  set('forkChat', isAPI ? 'Continue with Codex ↗' : 'Continue with API ↗');
  set('chatHint', !chats.length ? '' : !selected ? 'Select a chat to copy.' :
      'Double-click a chat or press Enter to open the original.');
  set('chatCount', chats.length ? String(chats.length) : '');
  mark('chatList', chats.indexOf(selected));
}
async function refreshChats(rescan = false, background = false) {
  const project = local.path;
  if (!background) notice(rescan ? 'Scanning for missing chats…' : 'Refreshing chats…');
  lastRefresh = Date.now();
  const data = await request('chats', {project, rescan}, background);
  if (finished || project !== local.path || !continuing || picker) return;
  chats = (data.chats || []).filter(row => row.id && ['Codex','API'].includes(row.profile));
  selected = desired ? chats.find(row => row.id === desired.id && (!desired.profile || row.profile === desired.profile)) : chats[0];
  if (selected) desired = {id:selected.id, profile:selected.profile};
  $('chatList').replaceChildren(...chats.map(row => entry(row, row.profile, row.match !== 'folder' ? row.folder : '',
    row.date, () => {
      selected = row;
      desired = {id:row.id, profile:row.profile};
      localControls();
    }, () => openChat(false))));
  localControls();
  if (data.notice || !background) notice(data.notice, !!data.notice);
  if (!background && selected) $('chatList').querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
}
async function openChat(fork) {
  if (!selected) return;
  const {id, profile} = selected;
  if ((editing || !context.ready) && (fork ? profile === 'Codex' : profile === 'API')) {
    throw new Error('Save the project key first.');
  }
  const target = {project:local.path, profile, id};
  if (!fork) return result(await request('open', target));
  const auto = (context.windows || context.mac) && profile === 'Codex' && $('autoReturn').checked;
  const destination = profile === 'API' ? 'Codex' : 'your project API';
  const trigger = context.mac ? 'you quit the API app' : 'the API window closes';
  if (!confirm('Continue in a copy? Your original chat stays in place. Earlier messages and tool results may be sent to ' + destination + '.' +
      (auto ? '\n\nWhen ' + trigger + ', the conversation returns as a new Codex chat.' : ''))) return;
  result(await request('branch', {...target, auto}));
}
on('newLocal', () => { continuing = false; localControls(); });
on('continueLocal', async () => { continuing = true; localControls(); await refreshChats(); });
function refreshOptions(open) {
  show('refreshOptions', open);
  $('refreshMore').setAttribute('aria-expanded', String(open));
}
$('refreshMore').onclick = () => refreshOptions($('refreshOptions').hidden);
$('refreshGroup').onkeydown = event => {
  if (event.key === 'Escape') {
    refreshOptions(false);
    $('refreshMore').focus();
  } else if (event.key === 'ArrowDown') {
    event.preventDefault();
    refreshOptions(true);
    $('rescanChats').focus();
  }
};
for (const event of ['pointerdown','focusin']) {
  document.addEventListener(event, e => {
    if (!finished && !$('refreshGroup').contains(e.target)) refreshOptions(false);
  });
}
for (const id of ['refreshChats','rescanChats','emptyRescan']) {
  on(id, () => {
    refreshOptions(false);
    return refreshChats(id !== 'refreshChats');
  });
}
on('forkChat', () => openChat(true));

function projectView() {
  set('projectName', local.name);
  set('projectPath', local.path);
  $('projectPath').title = local.path;
  show('project', !picker);
  show('settings', !picker);
  show('picker', picker);
  set('change', picker ? 'Cancel' : 'Change');
  set('subtitle', picker ? 'Choose a project' : 'Settings');
}
async function useProject(path, name, chat = null) {
  picker = false;
  local = {name:name || folderName(path), path};
  continuing = !!chat;
  desired = chat;
  selected = null;
  chats = [];
  $('chatList').replaceChildren();
  $('autoReturn').checked = $('newAutoReturn').checked = true;
  projectView();
  localControls();
  if (chat) await refreshChats();
}
const typedFolder = text => context.windows
  ? /^(?:[a-z]:\\|\\\\wsl(?:\.localhost|\$)\\[^\\]+)/i.test(text.replace(/\//g, '\\'))
  : /^\/(?!\/)/.test(text);
const chatLink = /^codex:\/\/threads\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
$('search').addEventListener('paste', event => {
  if (/sk-proj-[\w-]{16,}/.test(event.clipboardData.getData('text'))) {
    event.preventDefault();
    notice('Use this field for a folder or a chat link only.', true);
  }
});
function filterProjects() {
  const term = $('search').value.trim();
  const link = term.startsWith('codex:');
  const folder = typedFolder(term);
  const rows = link ? [] : projects.filter(row =>
    [row.kind, row.name, row.path].join(' ').toLowerCase().includes(term.toLowerCase()));
  choice = folder ? rows.find(row => row.path === term) : rows.find(row => row.path === local.path) || rows[0];
  function select() {
    mark('projects', rows.indexOf(choice));
    lock('selectProject', link ? !chatLink.test(term) : !choice && !folder);
    set('selectProject', link ? 'Find chat' : folder && !choice ? 'Use folder' : 'Use project');
    set('pickerNote', link && !chatLink.test(term) ? 'Paste a local Codex chat link without extra parameters.' :
        !link && !choice && !folder ? 'Enter an absolute folder path or a local chat link.' : '');
  }
  $('projects').replaceChildren(...rows.map(row => entry(row, row.kind, row.path, null,
    () => { choice = row; select(); }, selectProject)));
  select();
}
async function selectProject() {
  if ($('selectProject').disabled) return;
  const term = $('search').value.trim();
  if (chatLink.test(term)) {
    const {kind, id, path, profile} = await request('resolve-link', {link:term});
    if (kind !== 'local' || term !== 'codex://threads/' + id || !path || !['Codex','API'].includes(profile)) {
      throw new Error('This chat is unavailable on this computer.');
    }
    return useProject(path, null, {id, profile});
  }
  if (!choice && !typedFolder(term)) return;
  const data = await request('folder', {project:choice?.path || term});
  await useProject(data.path, choice?.name);
}
async function choose() {
  if (picker) {
    picker = false;
    projectView();
    return;
  }
  clearKey();
  picker = true;
  projectView();
  $('search').value = '';
  projects = [];
  filterProjects();
  const data = await request('projects');
  projects = (data.projects || []).filter(row => row.path &&
    (row.kind === 'Local' || (context.windows && row.kind === 'WSL')));
  filterProjects();
  setTimeout(() => $('search')?.focus(), 0);
}
$('search').oninput = filterProjects;
$('search').onkeydown = event => {
  if (event.isComposing) return;
  if (event.key === 'Enter' && !$('selectProject').disabled) work(selectProject);
  if (event.key === 'Escape') work(choose);
};
on('change', choose);
on('selectProject', selectProject);
setInterval(() => {
  if (!session || finished || busy || picker || !continuing || document.visibilityState !== 'visible') return;
  if (!$('refreshOptions').hidden || (document.hasFocus() && document.activeElement?.matches('input, .item'))) return;
  if (Date.now()-lastRefresh > 25000) work(() => refreshChats(false,true), true);
}, 5000);

async function start() {
  let token = location.hash.slice(1);
  history.replaceState(null, '', '/');
  if (!/^[\w-]{43}$/.test(token)) {
    closeSettings('Open settings from Codex to start a new session.');
    return;
  }
  try {
    const {session:auth, ...details} = await post('/exchange', token, {});
    token = '';
    session = auth;
    lifetime = (details.expiresIn - 5) * 1000;
    renew();
    context = {...details, ...await request('read')};
    if (context.mac) {
      for (const id of ['newReturnRow','returnRow']) {
        $(id).lastChild.textContent = 'Return as a new Codex chat when you quit the API app';
      }
    }
    local = {path:context.project, name:folderName(context.project)};
    desired = context.thread ? {id:context.thread} : null;
    clearKey();
    projectView();
    show('loading',false);
    show('app',true);
    show('close',true);
    if (context.view === 'projects') await work(choose);
    if (context.view === 'chats') await work(async () => { continuing = true; localControls(); await refreshChats(); });
  } catch {
    closeSettings('Open settings again from Codex.');
  }
}
start();
