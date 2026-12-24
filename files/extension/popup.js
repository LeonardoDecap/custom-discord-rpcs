const keyInput = document.querySelector('#key');
const statusBox = document.querySelector('#status');

function render(result) {
  const lines = [
    `Local app: ${result.connected ? 'Connected' : 'Not connected'}`,
  ];
  if (result.connected) {
    lines.push(`Reporting ${result.tabs} open http/https tab(s) to 127.0.0.1 only.`);
  } else if (result.error) {
    lines.push(result.error);
  }
  statusBox.textContent = lines.join('\n');
}

async function syncNow() {
  statusBox.textContent = 'Checking...';
  try {
    const result = await chrome.runtime.sendMessage({ type: 'sync' });
    render(result || { connected: false, error: 'No response from the helper.' });
  } catch (error) {
    render({ connected: false, error: String(error?.message || error) });
  }
}

async function load() {
  try {
    const stored = await chrome.storage.local.get({ pairingKey: '' });
    keyInput.value = typeof stored.pairingKey === 'string' ? stored.pairingKey : '';
  } catch {
    keyInput.value = '';
  }
  if (keyInput.value.trim()) {
    await syncNow();
  } else {
    render(await chrome.runtime.sendMessage({ type: 'status' }).catch(() => ({
      connected: false,
      error: 'Paste the pairing key from the app first.',
    })));
  }
}

document.querySelector('#save').addEventListener('click', async () => {
  const key = keyInput.value.trim();
  if (!key) {
    render({ connected: false, error: 'Paste the pairing key from the app first.' });
    return;
  }
  await chrome.storage.local.set({ pairingKey: key });
  await syncNow();
});

document.querySelector('#refresh').addEventListener('click', syncNow);

document.querySelector('#clear').addEventListener('click', async () => {
  keyInput.value = '';
  try {
    const result = await chrome.runtime.sendMessage({ type: 'clear' });
    render(result || { connected: false, error: 'Pairing key cleared.' });
  } catch (error) {
    render({ connected: false, error: String(error?.message || error) });
  }
});

keyInput.addEventListener('keydown', event => {
  if (event.key === 'Enter') document.querySelector('#save').click();
});

load();
