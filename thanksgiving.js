/* Prop Streak Lab — Thanksgiving, November 2026 (US Eastern), like halloween.js.
   From December 1 this does nothing and the site looks as it always does, so nobody has to
   remember to take it down (the file and its <script> tags can be deleted any time after).
   Loaded in each page's <head>: it adds class "thanksgiving" to <html> and thanksgiving.css
   (a warm harvest background), then once the page is parsed: a thank-you banner under the
   header (one line, with an x that hides it for that browser), autumn leaves drifting down
   behind the content, and a row of pumpkins, pie and corn above the footer.
   Every page is recolored: the brand green turns harvest amber and the navy turns warm brown
   (style sheets, then attributes, then anything drawn later; the pages hard-code both in
   ~200 places). Green that MEANS something stays green (thanksgiving.css), and the Pick of the
   Day's Last 10 dots become check and x marks, so a hit never depends on telling colors apart.
   ?thanksgiving=1 or ?thanksgiving=0 on any page forces it on or off, for checking. */
(function () {
  var END = Date.UTC(2026, 10, 27, 5);       // November 27, 2026, midnight EST: christmas.js takes over (was Dec 1)
  var q = /[?&]thanksgiving=([01])/.exec(location.search);
  if (q ? q[1] === '0' : Date.now() >= END) return;

  var root = document.documentElement;
  root.classList.add('thanksgiving');
  var css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = '/thanksgiving.css?v=20261117a';
  document.head.appendChild(css);

  // ---- the site's colors -> harvest colors: style sheets, then attributes, then anything drawn later
  // the brand green, its mint highlight and the dark text on green buttons, by name
  var SWAP = { '34,208,127': [240, 163, 58], '134,230,182': [247, 207, 142], '6,33,11': [42, 22, 6], '7,19,13': [31, 16, 7] };
  // every navy and blue-gray (backgrounds, cards, borders, gray text; dozens of shades): red and blue
  // trade places, so navy turns brown and blue-gray turns cream. Purples, real blues, the pink-red
  // misses and the green hits don't pass the test.
  function harvest(r, g, b) {
    var k = SWAP[r + ',' + g + ',' + b];
    if (k) return k;
    if (b - r > 12 && b - r < 110 && b >= g && g >= r && b <= 245) return [b, g, r];
  }
  var HEX = /#([0-9a-f]{6})\b/gi, RGBA = /(rgba?\(\s*)(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/g;
  function swap(v) {
    return v.replace(HEX, function (m, h) {
      var n = harvest(parseInt(h.substr(0, 2), 16), parseInt(h.substr(2, 2), 16), parseInt(h.substr(4, 2), 16));
      return n ? '#' + n.map(function (c) { return (c < 16 ? '0' : '') + c.toString(16); }).join('') : m;
    }).replace(RGBA, function (m, a, r, g, b) { var n = harvest(+r, +g, +b); return n ? a + n.join(', ') : m; });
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
  function recolorSheets() {         // sheets not seen yet (thanksgiving.css and late ones arrive after the rest)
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

  var HIDE = 'ps-tg-banner-hidden';
  function hidden() { try { return localStorage.getItem(HIDE) === '1'; } catch (e) { return false; } }

  // leaf colors: amber, rust, deep red, gold
  var COLORS = ['#e8892b', '#c4521c', '#a8321e', '#e6b23a'];
  function leaf(c) {        // a maple leaf
    return '<svg viewBox="0 0 40 40" aria-hidden="true"><path fill="' + c + '" d="M20 2l3.2 7 4.8-2.2-1.2 8.6 6.4-5.2' +
      '.8 3.8 4.8-.6-2.4 6.8 3.6 1.6-7.6 6 1 3.2-8.2-1.4.4 9.4h-3.2l.4-9.4-8.2 1.4 1-3.2-7.6-6 3.6-1.6L1.2 9.4l4.8.6' +
      '.8-3.8 6.4 5.2-1.2-8.6L16.8 9z"/><path d="M20 22v16" stroke="#5a2a10" stroke-width="1.2"/></svg>';
  }
  function oak(c) {         // a rounder oak leaf, for variety
    return '<svg viewBox="0 0 40 40" aria-hidden="true"><path fill="' + c + '" d="M20 3c3 2 2 5 5 5s3 4 1 6c3 0 5 2 3 5' +
      ' 3 1 3 4 0 6 1 3-2 5-5 4-1 2-3 3-4 5-1-2-3-3-4-5-3 1-6-1-5-4-3-2-3-5 0-6-2-3 0-5 3-5-2-2-2-6 1-6s2-3 5-5z"/>' +
      '<path d="M20 8v30" stroke="#5a2a10" stroke-width="1.2"/></svg>';
  }
  var PUMPKIN =
    '<svg viewBox="0 0 64 50" aria-hidden="true">' +
    '<path d="M33 9c0-5 3-7 7-8" fill="none" stroke="#6b8e3a" stroke-width="4" stroke-linecap="round"/>' +
    '<ellipse cx="20" cy="30" rx="13" ry="18" fill="#c9600f"/><ellipse cx="44" cy="30" rx="13" ry="18" fill="#c9600f"/>' +
    '<ellipse cx="32" cy="30" rx="15" ry="20" fill="#e8852b"/></svg>';
  var PIE =
    '<svg viewBox="0 0 64 34" aria-hidden="true">' +
    '<path d="M4 14h56l-5 18H9z" fill="#b8742f"/>' +
    '<ellipse cx="32" cy="14" rx="28" ry="9" fill="#c9601f"/>' +
    '<path d="M4 14c4 4 8 4 12 0 4 4 8 4 12 0 4 4 8 4 12 0 4 4 8 4 12 0 4 4 6 3 8 0" fill="none" stroke="#e9b26a" stroke-width="3" stroke-linecap="round"/>' +
    '<ellipse cx="32" cy="11" rx="7" ry="3" fill="#fff3e0"/></svg>';
  var CORN =
    '<svg viewBox="0 0 30 60" aria-hidden="true">' +
    '<path d="M15 6c7 0 9 10 9 22s-4 22-9 22-9-10-9-22S8 6 15 6z" fill="#e6b23a"/>' +
    '<path d="M10 16h10M9 24h12M9 32h12M10 40h10M15 8v40" stroke="#b8862a" stroke-width="1.4"/>' +
    '<path d="M15 58C8 50 2 40 4 28c4 8 8 14 11 30zM15 58c7-8 13-18 11-30-4 8-8 14-11 30z" fill="#9a7a3a"/></svg>';

  function banner() {
    if (hidden()) return;
    // under the full-width header (boards, home); content pages keep their bar inside a narrow
    // column, so there it goes across the very top of the page instead
    var top = document.querySelector('.apptop, header.top');
    var b = document.createElement('div');
    b.className = 'tg-banner';
    b.setAttribute('role', 'note');
    b.innerHTML = '<span class="tg-leaf" aria-hidden="true">' + leaf('#e8892b') + '</span>' +
      '<p><b>Happy Thanksgiving!</b> We’re thankful for each and every one of you who uses Prop Streak Lab. ' +
      '<span>Thank you for being here.</span></p>' +
      '<button type="button" class="tg-x" aria-label="Hide this message">×</button>';
    b.querySelector('.tg-x').addEventListener('click', function () {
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

    // leaves drifting down behind the content: left edge, seconds per fall, start offset, size, shape
    var deco = document.createElement('div');
    deco.className = 'tg-deco';
    deco.setAttribute('aria-hidden', 'true');
    var html = '';
    [[4, 17, -2, 1, 0], [13, 23, -14, .7, 1], [27, 20, -7, .8, 0, ' tg-m'], [45, 26, -19, .6, 1, ' tg-m'],
     [62, 19, -4, .75, 0, ' tg-m'], [78, 24, -11, .9, 1], [91, 18, -16, .8, 0], [86, 28, -24, .6, 1, ' tg-m']
    ].forEach(function (v, i) {
      var c = COLORS[i % COLORS.length];
      html += '<span class="tg-fall' + (v[5] || '') + (i % 2 ? ' rev' : '') + '" style="--x:' + v[0] + '%;--d:' + v[1] +
        's;--delay:' + v[2] + 's;--s:' + v[3] + '">' + (v[4] ? oak(c) : leaf(c)) + '</span>';
    });
    deco.innerHTML = html;
    document.body.appendChild(deco);

    // a harvest row at the bottom of the page, above the footer: never under any text
    var row = document.createElement('div');
    row.className = 'tg-harvest';
    row.setAttribute('aria-hidden', 'true');
    row.innerHTML = [[CORN, 26, ' tg-m'], [PUMPKIN, 52], [leaf('#c4521c'), 26], [PIE, 70], [PUMPKIN, 66],
                     [oak('#e6b23a'), 24], [PUMPKIN, 44], [CORN, 26, ' tg-m']].map(function (v) {
      return '<span class="' + (v[2] || '').trim() + '" style="--w:' + v[1] + 'px">' + v[0] + '</span>';
    }).join('');
    var feet = document.querySelectorAll('footer'), foot = feet[feet.length - 1];
    if (foot) foot.parentNode.insertBefore(row, foot);
    else (document.querySelector('main') || document.body).appendChild(row);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', decorate);
  else decorate();
})();
