const $ = (id) => document.getElementById(id);
function showTheme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $('theme').setAttribute('aria-pressed', String(dark));
  $('theme').firstElementChild.textContent = dark ? '☀' : '☾';
  $('theme').title = dark ? 'Switch to light mode' : 'Switch to dark mode';
}
showTheme(document.documentElement.dataset.theme === 'dark');
$('theme').onclick = () => {
  showTheme(document.documentElement.dataset.theme !== 'dark');
  try {
    localStorage.setItem(
      'voltwatch-theme',
      document.documentElement.dataset.theme,
    );
  } catch {
    // Private browsing may allow only an in-memory preference.
  }
};
window.addEventListener('storage', (event) => {
  if (event.key === 'voltwatch-theme') showTheme(event.newValue === 'dark');
});
const esc = (value) =>
  String(value ?? 'Unavailable').replace(
    /[&<>"']/g,
    (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[
        c
      ],
  );
// Interpolate text only. Markup belongs in the literal portions of the template.
function html(parts, ...values) {
  return values.reduce(
    (result, value, index) => result + esc(value) + parts[index + 1],
    parts[0],
  );
}
const fmt = (t) =>
  new Date(t * 1000).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  });
const stamp = (t, seconds = false) =>
  new Date(t * 1000).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: seconds ? '2-digit' : undefined,
  });
let tab = 'Overview',
  hours = 24,
  series = 'load',
  data,
  seq = 0;
const paths = {
  temperature: '<path d="M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v10"/>',
  source_voltage: '<path d="M13 2 4 14h7l-1 8 10-13h-8z"/>',
  charge:
    '<rect x="2" y="6" width="18" height="12" rx="2"/><path d="M22 10v4M6 10v4m4-4v4m4-4v4"/>',
  runtime: '<circle cx="12" cy="13" r="8"/><path d="M12 8v5l3 2M9 2h6"/>',
  load: '<path d="M3 17a9 9 0 1118 0M12 15l5-6M5 17h14"/>',
  input: '<path d="M2 13h5l3-8 4 15 3-8h5"/>',
};
const specs = {
  charge: ['Battery charge', '%', 'Charge level', '#288567', '#e8f6ef'],
  runtime: ['Est. runtime', 'min', 'At current load', '#4e82be', '#eaf1fc'],
  load: ['UPS load', '%', 'Output capacity', '#9a6db8', '#f3ebfa'],
  input: ['Input voltage', 'V', 'Utility supply', '#d37637', '#fff1e4'],
  battery_voltage: ['Battery voltage', 'V'],
  temperature: [
    'Internal temperature',
    '°C',
    'Reported by UPS',
    '#b56b45',
    '#fff1e4',
  ],
  source_voltage: [
    'Power source voltage',
    'V',
    'Reported by macOS',
    '#9a6db8',
    '#f3ebfa',
  ],
  output: ['Output voltage', 'V'],
};
const usbSeries = ['charge', 'runtime', 'source_voltage', 'temperature'];
function metric(key, r) {
  const [name, unit, note, color, tint] = specs[key],
    values = data.rows
      .slice(-30)
      .map((p) => p[key])
      .filter(Number.isFinite);
  const lo = Math.min(...values),
    hi = Math.max(...values),
    points = values
      .map((v, i) =>
        [
          (i * 88) / Math.max(1, values.length - 1),
          20 - ((v - lo) / Math.max(hi - lo, 1)) * 14,
        ].join(','),
      )
      .join(' ');
  return (
    '<article class="metric" style="--color:' +
    color +
    ';--tint:' +
    tint +
    '"><label><span class="icon"><svg viewBox="0 0 24 24">' +
    paths[key] +
    '</svg></span>' +
    name +
    '</label><div class="value">' +
    esc(r[key] ?? '—') +
    '<em>' +
    unit +
    '</em></div><small>' +
    (key === 'runtime' && data.vendor === 'macos' ? 'While on battery' : note) +
    '</small><svg class="spark" aria-hidden="true" viewBox="0 0 90 26"><polyline points="' +
    points +
    '" fill="none" stroke="' +
    color +
    '" stroke-width="2"/></svg></article>'
  );
}
function range(log = false) {
  return (
    '<select aria-label="History time range" id="period">' +
    [
      [1, '1 hour'],
      [6, '6 hours'],
      [24, '24 hours'],
      [168, '7 days'],
      [720, '30 days'],
      ...(log ? [[2160, '90 days']] : []),
    ]
      .map(
        ([n, s]) =>
          '<option value="' +
          n +
          '" ' +
          ((log ? eventHours : hours) === n ? 'selected' : '') +
          '>' +
          s +
          '</option>',
      )
      .join('') +
    '</select>'
  );
}
function history() {
  const keys =
    data.vendor === 'macos'
      ? usbSeries
      : Object.keys(specs).filter((k) => k !== 'source_voltage');
  if (!keys.includes(series)) series = 'charge';
  const pts = data.rows.filter((p) => Number.isFinite(p[series])),
    name = specs[series][0],
    unit = specs[series][1];
  let plot = '<p>Waiting for recorded readings.</p>';
  if (data.vendor === 'macos' && !pts.length) {
    plot =
      series === 'runtime'
        ? '<p>Runtime appears when the UPS is discharging and reports time remaining.</p>'
        : '<p>macOS has no readings for this measurement in the selected period.</p>';
  }
  if (pts.length) {
    const vals = pts.map((p) => p[series]),
      min = Math.min(...vals),
      max = Math.max(...vals),
      pad = Math.max((max - min) * 0.12, 1);
    const lo = Math.max(0, Math.floor(min - pad)),
      hi = Math.ceil(max + pad);
    const t0 = data.rows[0].t,
      t1 = data.rows.at(-1).t;
    const X = (t) => 39 + (541 * (t - t0)) / Math.max(1, t1 - t0),
      Y = (v) => 145 - (126 * (v - lo)) / (hi - lo);
    let grid = '',
      lines = '',
      area = '',
      previous = null;
    for (let i = 0; i < 5; i++) {
      const y = 19 + i * 31.5,
        v = hi - ((hi - lo) * i) / 4;
      grid +=
        '<path d="M39 ' +
        y +
        'H580" stroke="#e3e7eb" stroke-dasharray="3 4"/><text x="31" y="' +
        (y + 4) +
        '" text-anchor="end">' +
        Number(v.toFixed(1)) +
        '</text>';
    }
    for (let i = 0; i <= 4; i++) {
      const t = t0 + ((t1 - t0) * i) / 4;
      grid +=
        '<text x="' +
        (39 + (541 * i) / 4) +
        '" y="169" text-anchor="' +
        (i === 0 ? 'start' : i === 4 ? 'end' : 'middle') +
        '">' +
        (hours > 24
          ? new Date(t * 1000).toLocaleDateString([], {
              month: 'short',
              day: 'numeric',
            })
          : fmt(t)) +
        '</text>';
    }
    const gap = Math.max(180, Math.ceil((hours * 3600) / 500) * 3);
    for (const p of pts) {
      let split = !previous || p.t - previous.t > gap;
      if (split && previous) area += ' L' + X(previous.t) + ' 145 Z ';
      lines += (split ? ' M' : ' L') + X(p.t) + ' ' + Y(p[series]);
      area +=
        (split ? ' M' + X(p.t) + ' 145 L' : ' L') + X(p.t) + ' ' + Y(p[series]);
      previous = p;
    }
    area += ' L' + X(previous.t) + ' 145 Z';
    plot =
      '<svg role="img" aria-label="' +
      name +
      ' history in ' +
      unit +
      '" class="chart" viewBox="0 0 600 180" preserveAspectRatio="none"><defs><linearGradient id="fill" x2="0" y2="1" gradientUnits="objectBoundingBox"><stop stop-color="#ed844d" stop-opacity=".23"/><stop offset="1" stop-color="#ed844d" stop-opacity=".02"/></linearGradient></defs>' +
      grid +
      '<path d="' +
      area +
      '" fill="url(#fill)"/><path d="' +
      lines +
      '" fill="none" stroke="#e5743c" stroke-width="2" vector-effect="non-scaling-stroke"/><circle r="3" cx="' +
      X(previous.t) +
      '" cy="' +
      Y(previous[series]) +
      '" fill="#e5743c"/></svg>';
  }
  return (
    '<section class="card"><div class="cardhead"><h3>Telemetry history</h3><div class="controls"><select aria-label="Telemetry metric" id="series">' +
    keys
      .map(
        (k) =>
          '<option value="' +
          k +
          '" ' +
          (series === k ? 'selected' : '') +
          '>' +
          specs[k][0] +
          '</option>',
      )
      .join('') +
    '</select>' +
    range() +
    '</div></div><div class="legend"><i></i>' +
    name +
    ' (' +
    unit +
    ')</div>' +
    plot +
    '</section>'
  );
}
const pair = (key, value) =>
  html`<div>
    <dt>${key}</dt>
    <dd>${value}</dd>
  </div>`;
function health(r) {
  if (data.vendor === 'macos') {
    const state =
      { 2: 'Normal', 4: 'Fault' }[r.battery] ?? 'Health unavailable';
    const charging = r.charging == null ? null : r.charging ? 'Yes' : 'No';
    return (
      '<section class="card"><h3>Battery health</h3>' +
      html`<div class="health ${r.battery === 2 ? '' : 'neutral'}">
        ${state}
      </div>` +
      '<dl class="pairs">' +
      pair('Charging', charging) +
      pair(
        'Power source voltage',
        r.source_voltage == null ? null : r.source_voltage + ' V',
      ) +
      pair(
        'Internal temperature',
        r.temperature == null ? null : r.temperature + ' °C',
      ) +
      '</dl></section>'
    );
  }
  const alert =
      r.replace === 2 || r.test === 'Failed' || [3, 4, 5].includes(r.battery),
    good = r.replace === 1 && r.test === 'Passed' && r.battery === 2;
  return (
    '<section class="card"><h3>Battery health</h3><div class="health ' +
    (good ? '' : 'neutral') +
    '"><span aria-hidden="true">' +
    (good ? '✓' : '○') +
    '</span>' +
    (alert
      ? 'Attention required'
      : good
        ? 'No reported faults'
        : 'Limited diagnostics') +
    '</div><dl class="pairs">' +
    pair('Last self-test', data.self_test_display ?? r.test) +
    pair(
      'Internal temperature',
      r.temperature != null ? r.temperature + ' °C' : null,
    ) +
    pair('UPS replace-battery alarm', data.replace_display) +
    '</dl></section>'
  );
}
function maintenance(r) {
  const p = data.battery_plan || {};
  const runtimeRows =
    pair('Estimation test result', r.runtime_test) +
    pair('Last estimation test date', p.test_date) +
    pair(
      'Current estimate at this load',
      r.runtime != null ? r.runtime + ' min' : null,
    );
  const note = p.prior_battery
    ? 'The dated test predates the current battery.'
    : 'PowerPanel and PowerChute report the test status and date separately from the current runtime estimate.';
  const schedule =
    pair('Suggested replacement', data.schedule_display) +
    pair('Schedule status', p.state) +
    pair('Days remaining', p.days) +
    pair('Battery start date', p.anchor) +
    pair('Start date source', p.origin) +
    pair('Schedule source', p.basis) +
    (data.vendor === 'cyberpower'
      ? pair('Last replacement reported by SNMP', r.replaced) +
        pair(
          'Service interval reported by SNMP',
          r.service_months == null ? null : r.service_months + ' months',
        )
      : '');
  if (data.vendor === 'macos') {
    return (
      '<section class="card detail"><h3>Replacement schedule</h3>' +
      (p.due || p.estimated_window
        ? '<dl class="pairs">' + schedule + '</dl>'
        : '<p>macOS does not supply a battery installation date. You can add a known installation date or service history in the data folder.</p>') +
      '<p>Available readings depend on the USB device. Runtime appears while discharging. Self-test results and replacement alarms require a compatible SNMP agent.</p></section>'
    );
  }
  return (
    '<section class="card detail"><h3>Runtime estimation test</h3><dl class="pairs">' +
    runtimeRows +
    '</dl><p>' +
    note +
    '</p></section><section class="card detail"><h3>Replacement schedule</h3><dl class="pairs">' +
    schedule +
    '</dl><p>' +
    (p.estimated_window
      ? 'The estimated window uses the battery start date shown above. PowerChute did not report a usable prediction over SNMP.'
      : p.due
        ? 'Use this date for planning. Check the live replacement indicator and self-test result for battery faults.'
        : data.vendor === 'apc'
          ? 'Voltwatch checks for a prediction on each poll. A battery start date and a recognized Smart-UPS model allow an automatic service-life estimate.'
          : 'No usable due date could be calculated. If PowerPanel displays a suggested date, enter it as suggested_replacement under [battery] in connection.toml. See BATTERY.md.') +
    '</p></section>'
  );
}
const eventSources = {
  powerchute: 'PowerChute log',
  status: 'APC status',
  telemetry: 'Minute reading',
  monitor: 'Voltwatch',
  demo: 'Simulation',
};
let eventData,
  eventError = false,
  eventHours = 2160,
  category = '',
  visibleEvents = 50;

function selectedEvents() {
  if (!eventData) return [];
  return category
    ? eventData.filter((e) => e.category === category)
    : eventData;
}

function eventRow(e) {
  return html`<div class="event" role="listitem">
    <strong data-level="${e.level}">${e.name}</strong>
    <span class="event-detail">${e.detail}</span>
    <span class="event-source">${eventSources[e.source]}</span>
    <time datetime="${new Date(e.t * 1000).toISOString()}"
      >${stamp(e.t, true)}</time
    >
  </div>`;
}

function events(all) {
  const list = all
    ? eventData
      ? selectedEvents()
      : []
    : data.events.slice(0, 3);
  const controls = all
    ? '<div class="controls"><select id="eventType" aria-label="Event category">' +
      ['', 'Power', 'Battery', 'Tests', 'Monitoring']
        .map(
          (key) =>
            '<option value="' +
            key +
            '"' +
            (category === key ? ' selected' : '') +
            '>' +
            (key || 'All activity') +
            '</option>',
        )
        .join('') +
      '</select>' +
      range(true) +
      '</div>'
    : '<button id="allEvents" class="link" style="margin:0">View all →</button>';
  let content;
  if (all && eventError)
    content =
      '<p role="alert">Could not load the event log. Refresh to retry.</p>';
  else if (all && !eventData) content = '<p>Loading activity…</p>';
  else if (!list.length)
    content =
      all && category
        ? '<p>No matching events. Select All activity or change the time range.</p>'
        : '<p>No events recorded in this time range.</p>';
  else
    content =
      '<div role="list" class="event-list">' +
      list.slice(0, visibleEvents).map(eventRow).join('') +
      '</div>' +
      (list.length > visibleEvents
        ? html`<button class="link" id="moreEvents">
            Show more · ${list.length - visibleEvents} remaining
          </button>`
        : '');
  return (
    '<section class="card detail"><div class="cardhead"><h3>' +
    (all ? 'Event log' : 'Recent events') +
    (all && eventData && !eventError
      ? html`<span class="event-count">${list.length}</span>`
      : '') +
    '</h3>' +
    controls +
    '</div>' +
    (all && !data.demo && data.vendor === 'apc'
      ? '<p>To add earlier activity, select <strong>Import PowerChute log…</strong> in the desktop app and choose the full EventLog.txt export.</p>'
      : '') +
    content +
    '</section>'
  );
}
let outageData,
  outageError = '';
function outageHistory() {
  if (outageError)
    return '<section class="card"><h3>Outage history</h3><p role="alert">Could not load outage history. Refresh to retry.</p></section>';
  if (!outageData)
    return '<section class="card"><h3>Outage history</h3><p>Loading recorded readings…</p></section>';
  const measurement = (v, unit) => (Number.isFinite(v) ? v + unit : '—');
  const rows = outageData.episodes
    .map((e) => {
      const seconds = (e.restored ?? e.last) - e.start;
      const duration =
        seconds === 0
          ? 'One sample'
          : seconds < 60
            ? measurement(seconds, ' s')
            : measurement(Math.round(seconds / 6) / 10, ' min');
      const source =
        e.source === 'powerchute'
          ? 'PowerChute log'
          : e.source === 'status'
            ? 'APC status'
            : 'Minute sample';
      return (
        '<tr><td>' +
        stamp(e.start, true) +
        html`<br /><small>${source}</small>` +
        (e.observed_transfer ? '' : '<br><small>Start unknown</small>') +
        '</td><td>' +
        esc(e.outcome) +
        '<br><small>' +
        stamp(e.restored ?? e.last, true) +
        '</small></td><td>' +
        duration +
        '</td><td>' +
        (e.first_charge == null && e.last_charge == null
          ? '—'
          : measurement(e.first_charge, '%') +
            ' → ' +
            measurement(e.last_charge, '%')) +
        '</td><td>' +
        measurement(e.average_load, '%') +
        '</td><td>' +
        measurement(e.initial_runtime, ' min') +
        '</td></tr>'
      );
    })
    .join('');
  return (
    '<section class="card"><h3>Outage history</h3><p>On-battery periods in the past ' +
    outageData.days +
    ' days. Duration ends at the observed return to utility power or the last battery reading. ' +
    (data.status_check === 'Active'
      ? 'Voltwatch checks local APC status about once a second. Charge and load are sampled once a minute.'
      : data.status_check
        ? 'One-second APC checks are waiting for a response. Full readings are scheduled once a minute.'
        : 'Voltwatch samples once a minute.') +
    '</p>' +
    (!data.demo && data.vendor === 'apc'
      ? '<p>Missing a short transfer? In the Voltwatch desktop window, select <strong>Import PowerChute log…</strong> and choose your EventLog.txt export. Refresh this page after importing.</p>'
      : '') +
    (rows
      ? '<div class="outage-scroll"><table class="outages"><thead><tr><th>First observed</th><th>Outcome / last seen</th><th>Observed duration</th><th>Battery charge</th><th>Avg. load</th><th>Initial runtime estimate</th></tr></thead><tbody>' +
        rows +
        '</tbody></table></div>'
      : '<p>No on-battery readings recorded in this period.</p>') +
    '</section>'
  );
}
const views = {
  Overview: (r, agent) =>
    '<div class="metrics">' +
    (data.vendor === 'macos'
      ? usbSeries
      : ['charge', 'runtime', 'load', 'input']
    )
      .map((k) => metric(k, r))
      .join('') +
    '</div><div class="panels">' +
    history() +
    health(r) +
    '</div>' +
    events(false),
  'Battery health': (r, agent) =>
    '<div class="panels">' +
    history() +
    health(r) +
    (data.vendor === 'macos'
      ? '</div>'
      : '</div><section class="card detail"><h3>Battery diagnostics</h3><dl class="pairs">' +
        pair(
          'Battery status',
          {
            1: 'Unknown',
            2: 'Normal',
            3: 'Low',
            4: 'Fault',
            5: 'Battery absent',
          }[r.battery],
        ) +
        pair(
          'Battery bus voltage',
          r.battery_voltage != null ? r.battery_voltage + ' V' : null,
        ) +
        pair(
          'Recorded replacement date',
          data.battery_plan?.reported_replacement,
        ) +
        pair('Last diagnostic date', r.test_date) +
        '</dl><p>Charge shows how full the battery is. Compare runtime at similar loads over time, alongside self-test results and the replacement indicator, to assess aging.</p></section>') +
    maintenance(r),
  'Outage history': (r, agent) => outageHistory(),
  'Event log': (r, agent) => events(true),
  Connection: (r, agent) =>
    data.vendor === 'macos'
      ? '<section class="card"><h3>USB connection</h3><dl class="pairs">' +
        pair('Data source', 'macOS power sources') +
        pair('Manufacturer', r.manufacturer) +
        pair('Model', r.model) +
        pair('Voltwatch version', data.version) +
        pair('Collection interval', '60 seconds') +
        '</dl><p>Connect one UPS to this Mac using its USB data cable. Voltwatch reads the UPS detected by macOS and retries automatically. Open Connection Setup in the desktop app to test or change this connection.</p></section>'
      : '<section class="card"><h3>' +
        esc(agent) +
        ' connection</h3><dl class="pairs">' +
        pair('Data source', data.demo ? 'Simulated UPS' : agent + ' SNMP') +
        pair('Agent', data.host) +
        pair('Voltwatch version', data.version) +
        pair('Collection interval', '60 seconds') +
        (data.status_check
          ? pair('APC status check', data.status_check + ' · 1 second')
          : '') +
        '</dl><p>' +
        (data.demo
          ? 'To see live readings, open Connection Setup in the Voltwatch desktop window. Import your existing connection.toml or choose APC PowerChute or CyberPower PowerPanel. Select Test Connection, then Save &amp; Connect.'
          : 'Keep the UPS connected by USB to the computer running ' +
            esc(agent) +
            '. Open Connection Setup in the Voltwatch desktop window to test or change settings.') +
        '</p>' +
        (data.bundle
          ? '<a class="link" href="/voltwatch.zip" download>Download local monitor ↓</a>'
          : '') +
        '</section>',
};
function render() {
  if (!data) return;
  const focused = document.activeElement?.id;
  const r = data.rows.at(-1) || {},
    stale = !data.demo && (data.error || !r.t || Date.now() / 1000 - r.t > 150);
  $('mode').textContent = data.demo ? 'Demo mode' : 'Local monitor';
  const brand =
      data.vendor === 'macos'
        ? r.manufacturer || ''
        : data.vendor === 'cyberpower'
          ? 'CyberPower'
          : 'APC',
    agent = data.agent || 'PowerChute';
  const model = r.model || (brand === 'APC' ? 'Smart-UPS' : 'UPS');
  $('model').textContent = model.toLowerCase().startsWith(brand.toLowerCase())
    ? model
    : brand + ' ' + model;
  document.querySelector('.product').style.display =
    data.vendor === 'apc' ? '' : 'none';
  $('deviceMeta').textContent =
    (data.demo
      ? 'Simulated telemetry'
      : data.vendor === 'macos'
        ? agent
        : agent + ' · SNMP') +
    '   /   ' +
    (r.serial || 'Serial unavailable');
  $('status').textContent = stale
    ? 'Awaiting telemetry'
    : r.status || 'Source unknown';
  $('status').className =
    'pill ' + (stale || r.status !== 'On utility' ? 'warn' : '');
  $('updated').textContent = r.t
    ? 'Last reading ' + fmt(r.t)
    : 'Waiting for first reading';
  $('message').innerHTML = stale
    ? '<div class="banner">' +
      esc(data.error || 'Waiting for a fresh sample.') +
      (r.t ? ' Showing readings from ' + stamp(r.t) + '.' : '') +
      '</div>'
    : '';
  $('foot').textContent = data.demo
    ? 'Simulated readings · Use Connection Setup in the desktop app for live data'
    : 'Local collection · 60 s refresh';
  const inLog = tab === 'Event log';
  $('export').textContent = inLog ? '↓  Export events' : '↓  Export data';
  $('export').disabled = inLog && (eventError || !selectedEvents().length);
  const view = $('view');
  const controls = Array.from(view.querySelectorAll('select'));
  const content = document.createElement('template');
  content.innerHTML = views[tab](r, agent);
  for (const select of controls) {
    const next = content.content.querySelector('#' + select.id);
    if (next && next.innerHTML === select.innerHTML) next.replaceWith(select);
  }
  view.replaceChildren(content.content);
  if ($('period'))
    $('period').onchange = (e) => {
      if (tab === 'Event log') {
        eventHours = +e.target.value;
        visibleEvents = 50;
        eventData = undefined;
        $('export').disabled = true;
      } else hours = +e.target.value;
      refresh();
    };
  if ($('eventType'))
    $('eventType').onchange = (e) => {
      category = e.target.value;
      visibleEvents = 50;
      render();
    };
  if ($('moreEvents'))
    $('moreEvents').onclick = () => {
      visibleEvents += 50;
      render();
    };
  if ($('series'))
    $('series').onchange = (e) => {
      series = e.target.value;
      render();
    };
  if (focused && $(focused) && document.activeElement.id !== focused)
    $(focused).focus({ preventScroll: true });
  if ($('allEvents')) $('allEvents').onclick = () => switchTab('Event log');
}
function switchTab(name) {
  tab = name;
  if (name === 'Outage history' || name === 'Event log') refresh();
  if (name === 'Battery health')
    series = data?.vendor === 'macos' ? 'charge' : 'runtime';
  if (name === 'Overview')
    series = data?.vendor === 'macos' ? 'charge' : 'load';
  document.querySelectorAll('nav button').forEach((b) => {
    b.classList.toggle('active', b.dataset.tab === name);
    b.setAttribute('aria-pressed', String(b.dataset.tab === name));
    if (
      b.dataset.tab === name &&
      b.parentElement.scrollWidth > b.parentElement.clientWidth
    )
      b.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  });
  render();
}
async function refresh() {
  const n = ++seq;
  try {
    const resp = await fetch('/api?hours=' + hours);
    if (!resp.ok) throw Error();
    const result = await resp.json();
    if (n !== seq) return;
    data = result;
    render();
    if (tab === 'Event log' || tab === 'Outage history') {
      const log = tab === 'Event log';
      try {
        const response = await fetch(
          log ? '/api/events?hours=' + eventHours : '/api/outages',
        );
        if (!response.ok) throw Error();
        const payload = await response.json();
        if (n !== seq) return;
        if (log) {
          eventData = payload.events;
          eventError = false;
        } else {
          outageData = payload;
          outageError = '';
        }
      } catch {
        if (n !== seq) return;
        if (log) eventError = true;
        else outageError = 'unavailable';
      }
      render();
    }
  } catch {
    if (n !== seq) return;
    $('message').innerHTML =
      '<div class="banner">Monitor unreachable. Retrying in one minute.</div>';
    $('status').textContent = 'Disconnected';
    $('status').className = 'pill warn';
  }
}
document
  .querySelectorAll('nav button')
  .forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
$('export').onclick = () => {
  const a = document.createElement('a');
  if (tab === 'Event log') {
    const rows = selectedEvents().map((e) => [
      new Date(e.t * 1000).toISOString(),
      e.category,
      e.name,
      e.detail,
      eventSources[e.source],
    ]);
    const cell = (v) => {
      const value = String(v).replace(/^([=+@-])/, "'$1");
      return '"' + value.replaceAll('"', '""') + '"';
    };
    const csv = [
      'Time (UTC),Category,Event,Detail,Source',
      ...rows.map((r) => r.map(cell).join(',')),
    ].join('\r\n');
    const url = URL.createObjectURL(
      new Blob([csv], { type: 'text/csv;charset=utf-8' }),
    );
    a.href = url;
    a.download = (data?.demo ? 'sample-' : '') + 'ups-events.csv';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return;
  }
  a.href = '/export.csv?hours=' + hours;
  a.download = (data?.demo ? 'sample-' : '') + 'ups-readings.csv';
  a.click();
};
if (location.hash === '#outages') switchTab('Outage history');
else if (location.hash === '#events') switchTab('Event log');
else refresh();
window.addEventListener('focus', () => {
  if (data?.demo || tab === 'Event log' || tab === 'Outage history') refresh();
});
setInterval(refresh, 60000);
