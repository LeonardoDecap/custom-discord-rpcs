// Optional local browser helper for Custom Discord RPCs.
// Reads open http/https tab URLs and titles in memory only, then sends them
// to the local app at 127.0.0.1:18766. It never stores URLs in extension storage.
// A small alarm pings the local bridge every 60 s as a heartbeat. The app shows
// the green tray icon only while authenticated extension messages keep arriving.
const PORT = 18766;
const endpoint = `http://127.0.0.1:${PORT}/activity`;
const pingEndpoint = `http://127.0.0.1:${PORT}/ping`;
const SYNC_ALARM = 'sync';
const HEARTBEAT_ALARM = 'heartbeat';
const NO_KEY = 'Paste the pairing key from the app first.';
const NOT_REACHABLE = 'Local app not reachable. Is Custom Discord RPCs open?';

let queue = Promise.resolve();
let last = {
  connected: false,
  error: NO_KEY,
  tabs: 0,
  time: 0,
};

async function getKey() {
  try {
    const stored = await chrome.storage.local.get({ pairingKey: '' });
    return typeof stored.pairingKey === 'string' ? stored.pairingKey.trim() : '';
  } catch {
    return '';
  }
}

async function collectTabs() {
  const tabs = await chrome.tabs.query({});
  return tabs
    .filter(tab => Number.isInteger(tab.id)
      && typeof tab.url === 'string'
      && /^https?:\/\//i.test(tab.url)
      && !tab.discarded)
    .slice(0, 200)
    .map(tab => ({
      id: tab.id,
      url: tab.url,
      title: typeof tab.title === 'string' ? tab.title.slice(0, 512) : '',
    }));
}

function requestHeaders(key) {
  return {
    'Content-Type': 'application/json',
    'X-CustomRPC-Key': key,
  };
}

async function postTabs(key, tabs) {
  const response = await fetch(endpoint, {
    method: 'POST',
    headers: requestHeaders(key),
    body: JSON.stringify({ tabs }),
    signal: AbortSignal.timeout(4000),
  });
  if (!response.ok) {
    throw new Error(`Local app returned HTTP ${response.status}`);
  }
}

async function ping(key) {
  const response = await fetch(pingEndpoint, {
    method: 'POST',
    headers: requestHeaders(key),
    body: '{}',
    signal: AbortSignal.timeout(4000),
  });
  if (!response.ok) {
    throw new Error(`Local app returned HTTP ${response.status}`);
  }
}

async function setBadge(text, color) {
  try {
    await chrome.action.setBadgeText({ text });
    if (color) await chrome.action.setBadgeBackgroundColor({ color });
  } catch {
    // Badge updates are optional.
  }
}

function enqueue(task) {
  const next = queue.catch(() => {}).then(task);
  queue = next;
  return next;
}

function sync() {
  return enqueue(async () => {
    const key = await getKey();
    if (!key) {
      last = { connected: false, error: NO_KEY, tabs: 0, time: Date.now() };
      await setBadge('', '#000000');
      return last;
    }
    try {
      const tabs = await collectTabs();
      await postTabs(key, tabs);
      last = { connected: true, error: '', tabs: tabs.length, time: Date.now() };
      await setBadge('ON', '#20804a');
    } catch (error) {
      last = {
        connected: false,
        error: String(error?.message || NOT_REACHABLE),
        tabs: 0,
        time: Date.now(),
      };
      await setBadge('', '#000000');
    }
    return last;
  });
}

function heartbeat() {
  return enqueue(async () => {
    const key = await getKey();
    if (!key) {
      last = { connected: false, error: NO_KEY, tabs: 0, time: Date.now() };
      await setBadge('', '#000000');
      return last;
    }
    try {
      await ping(key);
      if (last.connected) {
        last = { ...last, connected: true, error: '', time: Date.now() };
        await setBadge('ON', '#20804a');
        return last;
      }
      // The app came back after being closed: send the tabs again right away.
      const tabs = await collectTabs();
      await postTabs(key, tabs);
      last = { connected: true, error: '', tabs: tabs.length, time: Date.now() };
      await setBadge('ON', '#20804a');
    } catch (error) {
      last = {
        connected: false,
        error: String(error?.message || NOT_REACHABLE),
        tabs: 0,
        time: Date.now(),
      };
      await setBadge('', '#000000');
    }
    return last;
  });
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return false;
  if (message?.type === 'status') {
    reply({ ...last });
    return false;
  }
  if (message?.type === 'sync') {
    sync().then(
      result => reply({ ...result }),
      error => reply({ connected: false, error: String(error?.message || error), tabs: 0, time: Date.now() })
    );
    return true;
  }
  if (message?.type === 'clear') {
    chrome.storage.local.remove('pairingKey').then(() => {
      last = {
        connected: false,
        error: 'Pairing key cleared. Paste a key to connect again.',
        tabs: 0,
        time: Date.now(),
      };
      setBadge('', '#000000').then(() => reply({ ...last }));
    });
    return true;
  }
  return false;
});

function refresh() {
  sync().catch(() => {});
}

function init() {
  chrome.alarms.create(SYNC_ALARM, { periodInMinutes: 0.5 });
  chrome.alarms.create(HEARTBEAT_ALARM, { periodInMinutes: 1 });
  refresh();
}

chrome.runtime.onInstalled.addListener(init);
chrome.runtime.onStartup.addListener(init);
chrome.alarms.onAlarm.addListener(alarm => {
  if (alarm.name === HEARTBEAT_ALARM) heartbeat().catch(() => {});
  else if (alarm.name === SYNC_ALARM) refresh();
});
chrome.tabs.onUpdated.addListener((id, change) => {
  if (change.url || change.title || change.status === 'complete') refresh();
});
chrome.tabs.onRemoved.addListener(refresh);
chrome.tabs.onActivated.addListener(refresh);
init();
