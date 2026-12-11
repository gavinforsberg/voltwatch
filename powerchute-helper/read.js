// Read only the recommendation next to its label on the local PowerChute page.
if (location.port === '6547') {
  function reportDate() {
    const lines = document.body.innerText.split(/[\n\t]+/).map(s => s.trim()).filter(Boolean);
    for (const [i, line] of lines.entries()) {
      const label = /^Predicted Replacement Date\s*:?\s*(.*)$/i.exec(line);
      if (!label) continue;
      const value = label[1] || lines[i + 1] || '';
      if (value.length <= 32 && /\d/.test(value)) {
        chrome.runtime.sendMessage({date: value}).catch(() => {});
        break;
      }
    }
  }
  reportDate();
  setInterval(reportDate, 30000);
}
