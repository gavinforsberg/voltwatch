chrome.runtime.onMessage.addListener((message, sender, respond) => {
  if (!sender.url || !['https://localhost:6547', 'https://127.0.0.1:6547'].includes(new URL(sender.url).origin)) return;
  if (typeof message.date !== 'string' || message.date.length > 32) return;
  fetch('http://127.0.0.1:8765/api/powerchute-date', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Voltwatch-Helper': '1'},
    credentials: 'omit',
    body: JSON.stringify({date: message.date})
  }).then(r => respond(r.ok)).catch(() => respond(false));
  return true;
});
