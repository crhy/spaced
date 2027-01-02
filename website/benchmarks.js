/* Benchmarks section: draws inline SVG charts from assets/bench/live-desktops-2027-01-02.json.
   No external libraries; charts resize with the window. */
(function () {
  'use strict';
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var DATA_URL = 'assets/bench/live-desktops-2027-01-02.json';

  var IDLE_METRICS = [
    { key: 'ram_mib', title: 'Memory in use', unit: ' MiB' },
    { key: 'ctxt_per_s', title: 'Context switches per second', unit: '' }
  ];

  function fmt(value) {
    if (Number.isInteger(value)) return String(value);
    return String(Math.round(value * 100) / 100);
  }

  function el(name, attrs, text) {
    var node = document.createElementNS(SVG_NS, name);
    for (var key in attrs) node.setAttribute(key, attrs[key]);
    if (text != null) node.textContent = text;
    return node;
  }

  function isSpaced(name) { return name.indexOf('Spaced') === 0; }
  // Not released yet: every text that uses it says so.
  function isPreview(name) { return /preview| RC\d/.test(name); }

  /* One horizontal bar chart (lower or higher is better) inside a card. */
  function barChart(container, opts) {
    var rows = opts.rows.slice().sort(function (a, b) {
      return opts.better === 'higher' ? b.value - a.value : a.value - b.value;
    });
    var card = document.createElement('div');
    card.className = 'bench-chart';
    var h4 = document.createElement('h4');
    h4.textContent = opts.title;
    var sub = document.createElement('p');
    sub.className = 'sub';
    sub.textContent = opts.subtitle;
    card.appendChild(h4);
    card.appendChild(sub);

    container.appendChild(card);
    // The card, not the grid around it, is what the chart has to fill.
    var width = Math.max(300, (card.clientWidth || 360) - 40);
    var rowH = 34, padTop = 6, labelW = 184, valueW = 96;
    var height = padTop + rows.length * rowH + 6;
    var max = 0;
    rows.forEach(function (r) { if (r.value > max) max = r.value; });
    // One value far off the rest would flatten every other bar: cut that bar short.
    var sorted = rows.map(function (r) { return r.value; }).sort(function (a, b) { return b - a; });
    if (sorted[1] > 0 && sorted[0] > sorted[1] * 5) max = sorted[1] * 1.3;
    var barMax = Math.max(40, width - labelW - valueW);

    var svg = el('svg', {
      viewBox: '0 0 ' + width + ' ' + height,
      role: 'img',
      'aria-label': opts.aria
    });
    rows.forEach(function (r, i) {
      var y = padTop + i * rowH;
      svg.appendChild(el('text', { x: 0, y: y + 22, 'class': isSpaced(r.name) ? 'bench-value' : 'bench-label' }, r.name));
      var w = max > 0 ? Math.max(2, Math.round(Math.min(1, r.value / max) * barMax)) : 2;
      svg.appendChild(el('rect', {
        x: labelW, y: y + 8, width: w, height: 18, rx: 4,
        'class': isPreview(r.name) ? 'bench-preview' : isSpaced(r.name) ? 'bench-spaced' : 'bench-other'
      }));
      svg.appendChild(el('text', {
        x: labelW + w + 8, y: y + 22, 'class': 'bench-value'
      }, fmt(r.value) + opts.unit + (r.value > max ? ' \u2192' : '')));
    });
    card.appendChild(svg);
    return card;
  }

  // Installed on the disk: the preview of the next release against the others.
  function split(data) {
    return {
      own: data.installed.filter(function (d) { return isPreview(d.distro); })[0],
      others: data.installed.filter(function (d) { return !isSpaced(d.distro); })
    };
  }

  /* "3.2x" when Spaced is ahead; no claim at all when it is not. */
  function ahead(mine, theirs) {
    var times = theirs / mine;
    return times >= 1.05 ? times.toFixed(1) + '\u00d7' : '';
  }

  function takeaway(data) {
    var s = split(data);
    var beaten = s.others.filter(function (d) { return s.own.boot_s < d.boot_s; })
      .map(function (d) { return d.distro + ' takes ' + Math.round(d.boot_s); });
    document.getElementById('bench-takeaway').textContent = 'Installed on the same virtual machine, Spaced 1.27 is on your desktop in ' +
      Math.round(s.own.boot_s) + ' seconds.' + (beaten.length ? ' ' + beaten.join(' and ') + '.' : '') +
      ' 1.27 comes out in January, and this is its second release candidate.';
  }

  /* One row per installed system: how long it takes, how many times faster Spaced is, and the rest. */
  function summary(container, data) {
    var s = split(data);
    var table = document.createElement('table');
    var head = table.createTHead().insertRow();
    ['', 'Starts in', '1.27 is', 'Context switches per second'].forEach(function (t) {
      var th = document.createElement('th');
      th.scope = 'col';
      th.textContent = t;
      head.appendChild(th);
    });
    var body = table.createTBody();
    [s.own].concat(s.others.slice().sort(function (a, b) { return a.boot_s - b.boot_s; })).forEach(function (d) {
      var row = body.insertRow();
      if (isSpaced(d.distro)) row.className = 'own';
      var th = document.createElement('th');
      th.scope = 'row';
      th.textContent = d.distro;
      row.appendChild(th);
      var b = d === s.own ? '' : ahead(s.own.boot_s, d.boot_s);
      [Math.round(d.boot_s) + ' s', b && b + ' faster', String(Math.round(d.ctxt_per_s))].forEach(function (t, i) {
        var cell = row.insertCell();
        cell.textContent = t;
        if (i === 1) cell.className = 'win';
      });
    });
    container.appendChild(table);
  }

  function hero(container, data) {
    barChart(container, {
      title: 'Seconds from start to your desktop',
      subtitle: 'Installed on the same virtual machine. Shorter is better.',
      unit: ' s',
      better: 'lower',
      aria: 'Seconds to start when installed, per system, fastest first.',
      rows: data.installed.map(function (d) { return { name: d.distro, value: Math.round(d.boot_s) }; })
    });
  }

  function render(data) {
    takeaway(data);
    [['hero-bench', hero], ['bench-summary', summary]].forEach(function (part) {
      var box = document.getElementById(part[0]);
      box.textContent = '';
      part[1](box, data);
    });
    var idle = document.getElementById('bench-idle');
    idle.textContent = '';
    IDLE_METRICS.forEach(function (m) {
      barChart(idle, {
        title: m.title,
        subtitle: 'From a USB stick, doing nothing. Shorter is better.',
        unit: m.unit,
        better: 'lower',
        aria: m.title + ' per distro, lower is better, best first.',
        rows: data.distros.map(function (d) { return { name: d.distro, value: d[m.key] }; })
      });
    });
  }

  function load() {
    fetch(DATA_URL).then(function (res) {
      if (!res.ok) throw new Error('benchmarks data unavailable');
      return res.json();
    }).then(function (data) {
      render(data);
      var timer = null;
      addEventListener('resize', function () {
        clearTimeout(timer);
        timer = setTimeout(function () { render(data); }, 200);
      });
    }).catch(function (err) {
      var note = document.querySelector('.bench-note');
      if (note) note.textContent = 'Charts could not load: ' + err.message + '.';
    });
  }

  load();
})();
