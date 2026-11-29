/* Prop Streak Lab — Christmas, from Nov 27 through December 31, 2026 (US Eastern), like thanksgiving.js before it.
   From January 1 this does nothing and the site looks as it always does, so nobody has to remember to take
   it down (the file and its <script> tags can be deleted any time after).
   Loaded in each page's <head>: it adds class "christmas" to <html> and christmas.css (an evergreen
   background), then once the page is parsed: a holiday banner under the header with a string of lights
   (one line, with an x that hides it for that browser), snow drifting down behind the content, and a row of
   a tree, presents, candy canes and ornaments above the footer.
   Every page is recolored: the brand green turns gold and the navy turns deep evergreen (style sheets, then
   attributes, then anything drawn later; the pages hard-code both in ~200 places). Green that MEANS something
   stays green (christmas.css), and the Pick of the Day's Last 10 dots become check and x marks, so a hit never
   depends on telling colors apart.
   ?christmas=1 or ?christmas=0 on any page forces it on or off, for checking. */
(function () {
  var START = Date.UTC(2026, 10, 27, 5);     // November 27, 2026, midnight EST (Thanksgiving is over)
  var END = Date.UTC(2027, 0, 1, 5);         // January 1, 2027, midnight EST
  var q = /[?&]christmas=([01])/.exec(location.search);
  if (q ? q[1] === '0' : (Date.now() < START || Date.now() >= END)) return;

  var root = document.documentElement;
  root.classList.add('christmas');
  var css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = '/christmas.css?v=20261129a';
  document.head.appendChild(css);

  // ---- the site's colors -> holiday colors: style sheets, then attributes, then anything drawn later
  // the brand green, its mint highlight and the dark text on green buttons, by name
  var SWAP = { '34,208,127': [242, 193, 78], '134,230,182': [248, 222, 150], '6,33,11': [42, 28, 4], '7,19,13': [30, 20, 6] };
  // every navy and blue-gray (backgrounds, cards, borders, gray text; dozens of shades): green and blue trade
  // places, so navy turns evergreen and blue-gray turns sage. Purples, real blues, the pink-red misses and the
  // green hits don't pass the test.
  function holiday(r, g, b) {
    var k = SWAP[r + ',' + g + ',' + b];
    if (k) return k;
    if (b - r > 12 && b - r < 110 && b >= g && g >= r && b <= 245) return [r, b, g];
  }
  var HEX = /#([0-9a-f]{6})\b/gi, RGBA = /(rgba?\(\s*)(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/g;
  function swap(v) {
    return v.replace(HEX, function (m, h) {
      var n = holiday(parseInt(h.substr(0, 2), 16), parseInt(h.substr(2, 2), 16), parseInt(h.substr(4, 2), 16));
      return n ? '#' + n.map(function (c) { return (c < 16 ? '0' : '') + c.toString(16); }).join('') : m;
    }).replace(RGBA, function (m, a, r, g, b) { var n = holiday(+r, +g, +b); return n ? a + n.join(', ') : m; });
  }
  // a style attribute: everything but the team colors (--tc1 and friends on the pick cards)
  function swapStyle(v) {
    return v.split(';').map(function (d) { return /^\s*--tc/.test(d) ? d : swap(d); }).join(';');
  }
  var SHORT = ['background', 'border', 'border-top', 'border-right', 'border-bottom', 'border-left', 'outline'];
  function recolorRules(rules) {
    for (var i = 0; i < rules.length; i++) {
      var r = rules[i];
      if (r.style) {
        for (var j = 0; j < r.style.length; j++) {
          var p = r.style[j], v = r.style.getPropertyValue(p), n = swap(v);
          if (n !== v) r.style.setProperty(p, n, r.style.getPropertyPriority(p));
        }
        // a shorthand with a var() in it (the pick cards' team-color backgrounds) isn't split into
        // longhands, so it only shows up under its own name
        SHORT.forEach(function (p) {
          var v = r.style.getPropertyValue(p), n = v && swap(v);
          if (n && n !== v) r.style.setProperty(p, n, r.style.getPropertyPriority(p));
        });
      }
      if (r.cssRules) recolorRules(r.cssRules);
    }
  }
  var done = [];
  function recolorSheets() {         // sheets not seen yet (christmas.css and late ones arrive after the rest)
    for (var i = 0; i < document.styleSheets.length; i++) {
      var s = document.styleSheets[i];
      if (done.indexOf(s) >= 0) continue;
      try { if (s.cssRules.length) { recolorRules(s.cssRules); done.push(s); } } catch (e) { /* another site's sheet, or still loading */ }
    }
  }
  var ATTRS = ['style', 'fill', 'stroke', 'stop-color', 'content'];   // content: <meta name="theme-color">
  function recolorNode(el) {
    if (!el.getAttribute) return;
    ATTRS.forEach(function (a) {
      var v = el.getAttribute(a);
      if (v) { var n = a === 'style' ? swapStyle(v) : swap(v); if (n !== v) el.setAttribute(a, n); }
    });
  }
  function recolorTree(el) {
    if (el.nodeType !== 1) return;
    recolorNode(el);
    el.querySelectorAll('[style],[fill],[stroke],[stop-color]').forEach(recolorNode);
  }

  var HIDE = 'ps-xm-banner-hidden';
  function hidden() { try { return localStorage.getItem(HIDE) === '1'; } catch (e) { return false; } }

  function flake() {        // a six-armed snowflake
    return '<svg viewBox="0 0 40 40" aria-hidden="true"><g stroke="#ffffff" stroke-width="2.4" stroke-linecap="round" fill="none">' +
      '<path d="M20 3v34M5.3 11.5l29.4 17M5.3 28.5l29.4-17"/>' +
      '<path d="M20 9l-4-4M20 9l4-4M20 31l-4 4M20 31l4 4M10 14.2l-5.4-1.4M10 14.2l-1.4 5.4M30 25.8l5.4 1.4M30 25.8l1.4-5.4' +
      'M10 25.8l-5.4 1.4M10 25.8l-1.4-5.4M30 14.2l5.4-1.4M30 14.2l1.4 5.4"/></g></svg>';
  }
  function star(c) {        // a five-point star
    return '<svg viewBox="0 0 40 40" aria-hidden="true"><path fill="' + c + '" d="M20 2l5.3 11.6 12.7 1.4-9.5 8.6 2.7 12.5' +
      'L20 29.7 8.8 36.1l2.7-12.5L2 15l12.7-1.4z"/></svg>';
  }
  function ornament(c) {    // a round bauble with its cap
    return '<svg viewBox="0 0 40 46" aria-hidden="true"><path d="M20 2v6" stroke="#d9b45a" stroke-width="2"/>' +
      '<rect x="15" y="7" width="10" height="6" rx="1.5" fill="#d9b45a"/>' +
      '<circle cx="20" cy="29" r="16" fill="' + c + '"/><ellipse cx="14" cy="23" rx="4" ry="6" fill="#ffffff" opacity=".28"/>' +
      '<path d="M5 29c5 4 25 4 30 0" stroke="#ffffff" stroke-width="1.6" opacity=".35" fill="none"/></svg>';
  }
  var TREE =
    '<svg viewBox="0 0 60 80" aria-hidden="true">' +
    '<path d="M30 6L12 34h10L6 54h12L2 74h56L42 54h12L38 34h10z" fill="#1f7a45"/>' +
    '<path d="M30 6L12 34h10L6 54h12L2 74h28z" fill="#24914f"/>' +
    '<rect x="25" y="74" width="10" height="6" fill="#7a4a24"/>' +
    '<circle cx="24" cy="40" r="2.6" fill="#ff6b6b"/><circle cx="37" cy="46" r="2.6" fill="#ffd877"/>' +
    '<circle cx="20" cy="60" r="2.6" fill="#7fb2ff"/><circle cx="41" cy="64" r="2.6" fill="#ff6b6b"/>' +
    '<circle cx="31" cy="56" r="2.6" fill="#ffd877"/><circle cx="29" cy="26" r="2.4" fill="#7fb2ff"/>' +
    '<path fill="#ffd877" d="M30 0l2 4.4 4.8.5-3.6 3.3 1 4.7L30 10.5 25.8 12.9l1-4.7-3.6-3.3 4.8-.5z"/></svg>';
  function present(box, ribbon) {
    return '<svg viewBox="0 0 50 46" aria-hidden="true">' +
      '<rect x="4" y="16" width="42" height="28" rx="2" fill="' + box + '"/>' +
      '<rect x="2" y="10" width="46" height="9" rx="2" fill="' + box + '"/>' +
      '<rect x="21" y="10" width="8" height="34" fill="' + ribbon + '"/>' +
      '<path d="M25 10c-6-9-15-6-11 0M25 10c6-9 15-6 11 0" stroke="' + ribbon + '" stroke-width="3" fill="none"/></svg>';
  }
  var CANE =
    '<svg viewBox="0 0 30 60" aria-hidden="true">' +
    '<path d="M20 58V16a7 7 0 0 0-14 0" fill="none" stroke="#ffffff" stroke-width="6" stroke-linecap="round"/>' +
    '<path d="M20 58V16a7 7 0 0 0-14 0" fill="none" stroke="#d62839" stroke-width="6" stroke-linecap="round" stroke-dasharray="5 6"/></svg>';

  function banner() {
    if (hidden()) return;
    // under the full-width header (boards, home); content pages keep their bar inside a narrow
    // column, so there it goes across the very top of the page instead
    var top = document.querySelector('.apptop, header.top');
    var b = document.createElement('div');
    b.className = 'xm-banner';
    b.setAttribute('role', 'note');
    b.innerHTML = '<span class="xm-star" aria-hidden="true">' + star('#ffd877') + '</span>' +
      '<p><b>Merry Christmas!</b> Happy holidays from all of us at Prop Streak Lab. ' +
      '<span>Thank you for being here this year.</span></p>' +
      '<button type="button" class="xm-x" aria-label="Hide this message">×</button>';
    b.querySelector('.xm-x').addEventListener('click', function () {
      b.remove();
      try { localStorage.setItem(HIDE, '1'); } catch (e) { /* private window: hidden for this page only */ }
    });
    if (top) top.parentNode.insertBefore(b, top.nextSibling);
    else document.body.insertBefore(b, document.body.firstChild);
  }

  function decorate() {
    recolorSheets();
    document.querySelectorAll('meta[name="theme-color"]').forEach(recolorNode);
    recolorTree(document.body);
    new MutationObserver(function (ms) {
      ms.forEach(function (m) {
        if (m.type === 'attributes') recolorNode(m.target);
        else m.addedNodes.forEach(function (n) { if (n.nodeName === 'STYLE' || n.nodeName === 'LINK') setTimeout(recolorSheets, 0); else recolorTree(n); });
      });
    }).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ATTRS });
    window.addEventListener('load', recolorSheets);
    css.addEventListener('load', recolorSheets);

    banner();

    // snow drifting down behind the content: left edge, seconds per fall, start offset, size
    var deco = document.createElement('div');
    deco.className = 'xm-deco';
    deco.setAttribute('aria-hidden', 'true');
    var html = '';
    [[3, 19, -3, .9], [11, 25, -15, .6], [22, 21, -8, .75, ' xm-m'], [34, 28, -20, .5, ' xm-m'], [47, 23, -5, .7, ' xm-m'],
     [58, 20, -12, .55, ' xm-m'], [69, 26, -2, .8, ' xm-m'], [80, 22, -17, .65], [89, 18, -9, .85], [95, 27, -23, .5]
    ].forEach(function (v, i) {
      html += '<span class="xm-fall' + (v[4] || '') + (i % 2 ? ' rev' : '') + '" style="--x:' + v[0] + '%;--d:' + v[1] +
        's;--delay:' + v[2] + 's;--s:' + v[3] + '">' + flake() + '</span>';
    });
    deco.innerHTML = html;
    document.body.appendChild(deco);

    // a holiday row at the bottom of the page, above the footer: never under any text
    var row = document.createElement('div');
    row.className = 'xm-row';
    row.setAttribute('aria-hidden', 'true');
    row.innerHTML = [[CANE, 22, ' xm-m'], [present('#c4283a', '#f2c14e'), 46], [ornament('#d62839'), 26], [TREE, 64],
                     [present('#1f7a45', '#f4f1e8'), 54], [ornament('#f2c14e'), 24, ' xm-m'], [present('#2a5fb0', '#f2c14e'), 40],
                     [CANE, 22, ' xm-m']].map(function (v) {
      return '<span class="' + (v[2] || '').trim() + '" style="--w:' + v[1] + 'px">' + v[0] + '</span>';
    }).join('');
    var feet = document.querySelectorAll('footer'), foot = feet[feet.length - 1];
    if (foot) foot.parentNode.insertBefore(row, foot);
    else (document.querySelector('main') || document.body).appendChild(row);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', decorate);
  else decorate();
})();
