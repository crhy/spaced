/* Benchmarks section: draws inline SVG charts from assets/bench/live-desktops-2026-12-27.json.
   No external libraries; charts resize with the window. */
(function () {
  'use strict';
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var DATA_URL = 'assets/bench/live-desktops-2026-12-27.json';

  var IDLE_METRICS = [
    { key: 'boot_s', title: 'Power on to desktop', unit: ' s' },
    { key: 'ram_mib', title: 'Memory in use', unit: ' MB' },
    { key: 'processes', title: 'Programs running', unit: '' },
    { key: 'idle_cpu_pct', title: 'Processor in use', unit: ' %' },
    { key: 'ctxt_per_s', title: 'Wake-ups a second', unit: '' }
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
  // Not released yet: shown, but no claim is based on it.
  function isPreview(name) { return name.indexOf('preview') > 0; }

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
    var rowH = 34, padTop = 6, labelW = 162, valueW = 92;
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

  /* Heatmap: distro rows (sorted by RAM), metric columns, each column shaded best->worst. */
  function heatmap(container, distros) {
    var rows = distros.slice().sort(function (a, b) { return a.ram_mib - b.ram_mib; });
    var labelW = 180, cellW = 138, cellH = 42, headH = 34;
    var width = labelW + IDLE_METRICS.length * cellW;
    var height = headH + rows.length * cellH + 6;
    var svg = el('svg', {
      viewBox: '0 0 ' + width + ' ' + height,
      role: 'img',
      'aria-label': 'Idle benchmark heatmap: ' + rows.length + ' distros by ' +
        IDLE_METRICS.length + ' metrics. Rows are sorted by RAM, lightest cell per column is best, darkest is worst.'
    });
    IDLE_METRICS.forEach(function (m, c) {
      svg.appendChild(el('text', {
        x: labelW + c * cellW + cellW / 2, y: 21, 'text-anchor': 'middle', 'class': 'bench-label'
      }, m.title));
    });
    IDLE_METRICS.forEach(function (m, c) {
      // Shaded by place, so one extreme value does not make the others look alike.
      var order = rows.map(function (r) { return r[m.key]; }).sort(function (a, b) { return a - b; });
      rows.forEach(function (r, i) {
        var t = order.indexOf(r[m.key]) / Math.max(1, rows.length - 1);
        var alpha = 0.5 - t * 0.46;
        var y = headH + i * cellH;
        svg.appendChild(el('rect', {
          x: labelW + c * cellW + 3, y: y, width: cellW - 6, height: cellH - 6, rx: 4,
          fill: 'rgba(146,203,255,' + alpha.toFixed(3) + ')'
        }));
        svg.appendChild(el('text', {
          x: labelW + c * cellW + cellW / 2, y: y + 24, 'text-anchor': 'middle', 'class': 'bench-value'
        }, fmt(r[m.key])));
      });
    });
    rows.forEach(function (r, i) {
      svg.appendChild(el('text', {
        x: 0, y: headH + i * cellH + 24, 'class': isSpaced(r.distro) ? 'bench-value' : 'bench-label'
      }, r.distro));
    });
    container.appendChild(svg);
  }

  // The Spaced row (listed first) against every other distro.
  function split(data) {
    return {
      spaced: data.distros.filter(function (d) { return isSpaced(d.distro) && !isPreview(d.distro); })[0],
      preview: data.distros.filter(function (d) { return isPreview(d.distro); }),
      others: data.distros.filter(function (d) { return !isSpaced(d.distro); })
    };
  }

  /* "3.2x" when Spaced is ahead; no claim at all when it is not. */
  function ahead(mine, theirs) {
    var times = theirs / mine;
    return times >= 1.05 ? times.toFixed(1) + '\u00d7' : '';
  }

  function takeaway(data) {
    var s = split(data);
    var boot = s.others.filter(function (d) { return s.spaced.boot_s < d.boot_s; }).length;
    var ram = s.others.filter(function (d) { return s.spaced.ram_mib < d.ram_mib; }).length;
    var n = s.others.length;
    function count(k) { return k === n ? 'all ' + n : k + ' of the ' + n; }
    document.getElementById('bench-takeaway').textContent = 'Same computer, same test, ' + n +
      ' other distros. ' + s.spaced.distro + ' starts faster than ' + count(boot) +
      (ram > n / 2 ? ' and uses less memory than ' + count(ram) : '') + '.';
  }

  /* One row per distro, in words: how long it takes, and how many times faster Spaced is, and the memory. */
  function summary(container, data) {
    var s = split(data);
    var table = document.createElement('table');
    var head = table.createTHead().insertRow();
    ['', 'Starts in', 'Spaced is', 'Memory in use'].forEach(function (t) {
      var th = document.createElement('th');
      th.scope = 'col';
      th.textContent = t;
      head.appendChild(th);
    });
    var body = table.createTBody();
    [s.spaced].concat(s.preview, s.others.sort(function (a, b) { return b.boot_s - a.boot_s; })).forEach(function (d) {
      var row = body.insertRow(), own = isSpaced(d.distro);
      if (own) row.className = 'own';
      var th = document.createElement('th');
      th.scope = 'row';
      th.textContent = d.distro;
      row.appendChild(th);
      var b = own ? '' : ahead(s.spaced.boot_s, d.boot_s);
      [Math.round(d.boot_s) + ' s', b && b + ' faster', Math.round(d.ram_mib) + ' MB'].forEach(function (t, i) {
        var cell = row.insertCell();
        cell.textContent = t;
        if (i % 2) cell.className = 'win';
      });
    });
    container.appendChild(table);
  }

  function hero(container, data) {
    barChart(container, {
      title: 'Seconds from power on to a working desktop',
      subtitle: 'Shorter is better. Same computer for all of them.',
      unit: ' s',
      better: 'lower',
      aria: 'Seconds to start, per distro, fastest first.',
      rows: data.distros.map(function (d) { return { name: d.distro, value: Math.round(d.boot_s) }; })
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
        subtitle: 'Shorter is better.',
        unit: m.unit,
        better: 'lower',
        aria: m.title + ' per distro, lower is better, best first.',
        rows: data.distros.map(function (d) { return { name: d.distro, value: d[m.key] }; })
      });
    });

    var heat = document.getElementById('bench-heatmap');
    heat.textContent = '';
    heatmap(heat, data.distros);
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
