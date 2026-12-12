// Small, optional enhancements. The site works without this file.
(function () {
  var IOWA = 'America/Chicago';
  var viewer;
  try { viewer = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (e) { return; }

  function clock(d, tz) {
    var p = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', timeZone: tz }).formatToParts(d);
    var h = '', m = '', ap = '';
    p.forEach(function (x) { if (x.type === 'hour') h = x.value; if (x.type === 'minute') m = x.value; if (x.type === 'dayPeriod') ap = x.value.toUpperCase(); });
    return h + (m === '00' ? '' : ':' + m) + ' ' + ap; // "6 PM", "6:30 PM" — never "p.m."
  }
  function tzShort(d, tz) {
    var p = new Intl.DateTimeFormat('en-US', { timeZoneName: 'short', timeZone: tz }).formatToParts(d);
    var n = p.filter(function (x) { return x.type === 'timeZoneName'; })[0];
    return n ? n.value.replace(/^(E|C|M|P)[SD]T$/, '$1T') : '';
  }

  function dayKey(d, tz) { return new Intl.DateTimeFormat('en-CA', { timeZone: tz }).format(d); }
  function weekday(d, tz) { return new Intl.DateTimeFormat('en-US', { weekday: 'short', timeZone: tz }).format(d); }

  // Start times in the viewer's own zone, with Iowa time beside it.
  // The date on the page is Iowa's, so when the viewer's clock is already on the
  // next (or previous) day, say which day: "Tue 12 AM UTC · 6 PM Iowa".
  document.querySelectorAll('[data-start]').forEach(function (el) {
    var d = new Date(el.getAttribute('data-start'));
    if (isNaN(d)) return;
    var mine = clock(d, viewer), iowa = clock(d, IOWA);
    if (dayKey(d, viewer) !== dayKey(d, IOWA)) mine = weekday(d, viewer) + ' ' + mine;
    if (mine === iowa && tzShort(d, viewer) === tzShort(d, IOWA)) {
      el.textContent = iowa + ' ' + tzShort(d, IOWA);
    } else {
      el.innerHTML = mine + ' ' + tzShort(d, viewer) + ' <span class="dim">· ' + iowa + ' Iowa</span>';
    }
  });

  // "Checked 2 hours ago"
  document.querySelectorAll('[data-checked]').forEach(function (el) {
    var mins = Math.round((Date.now() - new Date(el.getAttribute('data-checked'))) / 60000);
    if (isNaN(mins) || mins < 0) return;
    el.textContent = mins < 2 ? 'just now' : mins < 60 ? mins + ' min ago'
      : mins < 1440 ? Math.round(mins / 60) + (Math.round(mins / 60) === 1 ? ' hour ago' : ' hours ago')
      : el.textContent;
  });

  function nowMs() { return window.__IGT_NOW ? new Date(window.__IGT_NOW).getTime() : Date.now(); }

  // Header pill: "Checked today" / "Checked yesterday" in the viewer's own day (the date stays otherwise)
  function dayWord(el) {
    var n = new Date(nowMs()), today = dayKey(n, viewer), y = new Date(n); y.setDate(y.getDate() - 1);
    var d = el.getAttribute('data-day'), at = el.getAttribute('data-at') ? new Date(el.getAttribute('data-at')) : null;
    // A check written with its time, made today: say the time ("Checked 9:12 AM"), in the viewer's zone
    if (at && !isNaN(at) && dayKey(at, viewer) === today) el.textContent = clock(at, viewer);
    else if (d === today) el.textContent = 'today'; else if (d === dayKey(y, viewer)) el.textContent = 'yesterday';
  }
  document.querySelectorAll('[data-day]').forEach(dayWord);
  // Home: the pill follows the card on screen. It shows that game's own check date, goes gray when the
  // game needs a fresh check, and hides when the game has no check date (never another game's date).
  var pillCard = null;
  function syncPill(card) {
    var pill = document.querySelector('[data-pill]');
    if (!pill || !card || card === pillCard) return;
    pillCard = card;
    var d = card.getAttribute('data-checked-day') || '', el = pill.querySelector('[data-day]');
    pill.hidden = !d;
    pill.classList.toggle('stale', card.hasAttribute('data-stale'));
    if (!d || !el) return;
    el.setAttribute('data-day', d);
    if (card.getAttribute('data-checked-at')) el.setAttribute('data-at', card.getAttribute('data-checked-at')); else el.removeAttribute('data-at');
    el.textContent = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(d + 'T12:00:00Z'));
    dayWord(el);
  }

  // Day words from the visitor's clock, never the build's: the nightly can start hours late, so the
  // HTML holds the plain date ("Wed, Dec 9") and this adds "Today" / "Tonight" / "Tomorrow".
  // Game dates are Iowa dates, so "today" is Iowa's date right now.
  (function () {
    var now = window.__IGT_NOW ? new Date(window.__IGT_NOW) : new Date();
    var today = dayKey(now, IOWA);
    function shift(key, n) { var d = new Date(key + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
    var tomorrow = shift(today, 1), yesterday = shift(today, -1);
    function rel(key) { return key === today ? 0 : key === tomorrow ? 1 : key === yesterday ? -1 : null; }
    function fmt(key, long) {
      return new Intl.DateTimeFormat('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: long ? 'numeric' : undefined, timeZone: 'UTC' })
        .format(new Date(key + 'T12:00:00Z'));
    }
    // Returns the new text, or null to keep the plain date.
    var forms = {
      label: function (r) { return r === 0 ? 'Today' : r === 1 ? 'Tomorrow' : null; },
      status: function (r, key, el) {
        if (r === 0) return el.hasAttribute('data-dw-eve') ? 'Tonight' : 'Today';
        return r === 1 ? 'Tomorrow · ' + fmt(key) : null;
      },
      cap: function (r) { return r === 0 ? 'Today' : r === 1 ? 'Tomorrow' : r === -1 ? 'Yesterday' : null; },
      lower: function (r) { return r === 0 ? 'today' : r === 1 ? 'tomorrow' : r === -1 ? 'yesterday' : null; },
      note: function (r) { return r === 0 ? 'Today’s game' : r === -1 ? 'Yesterday’s game' : null; },
      notes: function (r) { return r === 0 ? 'Today’s games' : r === -1 ? 'Yesterday’s games' : null; }
    };
    document.querySelectorAll('[data-dw]').forEach(function (el) {
      var key = el.getAttribute('data-dw'), f = forms[el.getAttribute('data-dw-form')] || forms.label;
      var t = f(rel(key), key, el);
      if (t) el.textContent = t;
    });
    // Multi-day events: "Through tomorrow" while one is under way
    document.querySelectorAll('[data-dw-from]').forEach(function (el) {
      var a = el.getAttribute('data-dw-from'), b = el.getAttribute('data-dw-to'), long = el.hasAttribute('data-dw-long');
      if (a <= today && today <= b) {
        el.textContent = 'Through ' + (b === today ? 'today' : b === tomorrow ? 'tomorrow' : fmt(b, long));
      } else if (rel(a) !== null || rel(b) !== null) {
        el.textContent = (forms.label(rel(a)) || fmt(a)) + ' – ' + (forms.label(rel(b)) || fmt(b, long));
      }
    });
    // Desktop week guide: today's column, from the visitor's clock (a multi-day event marks its whole run)
    document.querySelectorAll('[data-gday]').forEach(function (el) {
      var a = el.getAttribute('data-gday'), b = el.getAttribute('data-gto') || a;
      if (a <= today && today <= b) el.classList.add('is-today');
    });
    // Home, built after today's last game went final: once the next game's day arrives, the result card
    // steps aside for that game's card (the build can be a day old by then).
    var fin = document.querySelector('[data-final-before]'), nx = document.querySelector('.hc[data-hc]');
    if (fin && nx && today >= fin.getAttribute('data-final-before')) {
      fin.hidden = true; nx.hidden = false;
      var hint = document.querySelector('[data-hint]'); if (hint) hint.textContent = 'This week';
    }
  })();

  // Home hero: big time in the viewer's zone, Iowa time small (hidden when they match)
  var sameZone = function (d) { return tzShort(d, viewer) === tzShort(d, IOWA); };
  document.querySelectorAll('[data-big-time]').forEach(function (el) {
    var d = new Date(el.getAttribute('data-big-time')); if (isNaN(d)) return;
    var t = clock(d, viewer);
    if (dayKey(d, viewer) !== dayKey(d, IOWA)) t = weekday(d, viewer) + ' ' + t;
    el.textContent = t + ' ' + tzShort(d, viewer);
    el.setAttribute('data-orig', el.textContent);
  });
  document.querySelectorAll('[data-iowa-time]').forEach(function (el) {
    var d = new Date(el.getAttribute('data-iowa-time')); if (isNaN(d)) return;
    if (sameZone(d)) el.hidden = true; else el.textContent = clock(d, IOWA) + ' Iowa';
  });
  // A start time on its own, in the viewer's zone: "7 PM ET" (rows, the card back, "Next up")
  document.querySelectorAll('[data-vtime]').forEach(function (el) {
    var d = new Date(el.getAttribute('data-vtime')); if (isNaN(d)) return;
    var t = clock(d, viewer);
    if (dayKey(d, viewer) !== dayKey(d, IOWA)) t = weekday(d, viewer) + ' ' + t;
    el.textContent = t + ' ' + tzShort(d, viewer);
  });
  document.querySelectorAll('[data-short-time]').forEach(function (el) {
    var d = new Date(el.getAttribute('data-short-time')); if (!isNaN(d)) el.textContent = clock(d, viewer);
  });

  // Share button
  document.querySelectorAll('.share').forEach(function (b) {
    b.addEventListener('click', function () {
      var data = { title: document.title, url: b.getAttribute('data-share-url') || location.href };
      if (navigator.share) { navigator.share(data).catch(function () {}); return; }
      if (navigator.clipboard) navigator.clipboard.writeText(data.url).then(function () {
        if (b.querySelector('svg')) { b.classList.add('copied'); b.setAttribute('aria-label', 'Link copied'); b.title = 'Link copied'; }
        else b.textContent = 'Link copied';
      });
    });
  });

  // Sport links light up the moment they're tapped (the next page can take a beat to arrive).
  document.querySelectorAll('nav.sports, nav.topnav').forEach(function (nav) {
    nav.addEventListener('pointerdown', function (ev) {
      var a = ev.target.closest('a'); if (!a || ev.button > 0) return;
      nav.querySelectorAll('a.on').forEach(function (x) { x.classList.remove('on'); });
      a.classList.add('on'); nav.classList.add('picking');
    });
    nav.addEventListener('pointercancel', function () { nav.classList.remove('picking'); nav.querySelectorAll('a.on').forEach(function (x) { x.classList.remove('on'); }); });
  });
  // Coming back with the Back button shows the old page from memory: let go of the tapped look.
  addEventListener('pageshow', function (ev) {
    if (!ev.persisted) return;
    document.querySelectorAll('nav.picking').forEach(function (n) { n.classList.remove('picking'); });
    document.querySelectorAll('nav a.on').forEach(function (a) { a.classList.remove('on'); });
  });
  // Home opens clean: the brand slides back into the header once you start scrolling.
  if (document.body.classList.contains('home')) {
    var onScroll = function () { document.body.classList.toggle('scrolled', window.pageYOffset > 40); };
    addEventListener('scroll', onScroll, { passive: true }); onScroll();
  }

  // Count key taps (only when Umami is loaded on the real site)
  document.addEventListener('click', function (ev) {
    var t = ev.target.closest && ev.target.closest('[data-track]');
    if (!t) return;
    try { if (window.umami) umami.track(t.getAttribute('data-track'), { game: t.getAttribute('data-game') || '' }); } catch (e) {}
  });


  // Game-state look: "Starts in 25 min" → "On now" → "Likely final".
  // Based on the scheduled start + a typical game length (no live data),
  // so the label says "On now", not a score. Re-checks every 30 seconds.
  function ago(ms) {
    var m = Math.max(0, Math.round(ms / 60000));
    return m < 60 ? m + ' min ago' : Math.floor(m / 60) + 'h ' + (m % 60) + 'm ago';
  }
  function pillFor(el) {
    var p = el.querySelector('.state');
    if (!p) {
      var line = document.createElement('div'); line.className = 'state-line';
      p = document.createElement('span'); p.className = 'state';
      line.appendChild(p); el.insertBefore(line, el.firstChild);
    }
    return p;
  }
  // The on-air look of a card: the label reads "On now" and the time label "Tipped off" / "Kicked off".
  // It comes from the scheduled start and a typical game length. There is no live feed.
  function look(box, s) {
    box.classList.toggle('is-live', s === 'live');
    box.classList.toggle('is-ended', s === 'ended');   // the pre-game "fresh check" chip and strip step aside
    var label = box.querySelector('[data-label]'), tl = box.querySelector('[data-time-label]');
    if (label && !label.hasAttribute('data-orig')) label.setAttribute('data-orig', label.textContent);
    if (tl && !tl.hasAttribute('data-orig')) tl.setAttribute('data-orig', tl.textContent);
    if (label && !label.classList.contains('warn')) {
      label.textContent = s === 'live' ? 'On now' : (s === 'ended' && box.classList.contains('answer')) ? 'Aired on' : label.getAttribute('data-orig');
    }
    if (tl) tl.textContent = s === 'live' ? (box.getAttribute('data-verb') || 'Started') : tl.getAttribute('data-orig');
  }
  // Only one visible h1 at a time: the card on screen holds it
  function swapTag(el, tag) { var n = document.createElement(tag); n.className = el.className; n.innerHTML = el.innerHTML; el.replaceWith(n); }
  function oneH1() {
    var all = [].slice.call(document.querySelectorAll('.hc')), vis = all.filter(function (c) { return !c.hidden; })[0];
    var vh = vis && vis.querySelector('.hc-match');
    if (!vh || vh.tagName === 'H1') return;
    all.forEach(function (c) { var h = c.querySelector('.hc-match'); if (h && h.tagName === 'H1') swapTag(h, 'h2'); });
    swapTag(vh, 'h1');
  }
  // Which home card to show: a game on now, else the next one that hasn't ended, else the last card.
  // The build bakes a card for each game left today, each game on the next game day and the one after,
  // so a page built yesterday still moves from game to game. The countdown slot is filled by countTick().
  function heroTick(now) {
    var cards = [].slice.call(document.querySelectorAll('[data-hc]'));
    if (!cards.length) return;
    var info = cards.map(function (c) {
      // A game with no start time yet has no window: it is still to come, not over.
      var a = c.getAttribute('data-live-start'), b = c.getAttribute('data-live-end');
      var st = a ? new Date(a).getTime() : NaN, en = b ? new Date(b).getTime() : NaN;
      var s = isNaN(st) ? 'later' : now >= en ? 'ended' : now >= st ? 'live' : 'later';
      return { el: c, st: st, s: s };
    });
    var pick = info.filter(function (x) { return x.s === 'live'; })[0] ||
               info.filter(function (x) { return x.s === 'later'; })[0] || info[info.length - 1];
    // "Today's game is over. Score coming soon." once every game the note speaks for (data-of-note) has
    // ended and a later game holds the card.
    var note = document.querySelector('[data-ended-note]');
    var of = info.filter(function (x) { return x.el.hasAttribute('data-of-note'); });
    if (note) note.hidden = !(of.length && pick.s !== 'live' && of.indexOf(pick) < 0 &&
                              of.every(function (x) { return x.s === 'ended'; }));
    // A result card (today's game has a score) holds the screen until the next game's day: leave it be.
    var held = !!document.querySelector('.hc.final:not([hidden])');
    info.forEach(function (x) {
      if (cards.length > 1 && !held) x.el.hidden = x !== pick;
      look(x.el, x.s);
    });
    oneH1();
    syncPill(document.querySelector('.hc:not([hidden])'));
    // The hint under the card says "2 games today" while more than one of today's games is still to come
    // (today = Iowa's date right now, never the build's).
    var hint = document.querySelector('[data-hint]');
    if (hint) {
      if (!hint.hasAttribute('data-orig')) hint.setAttribute('data-orig', hint.textContent);
      var today = dayKey(new Date(now), IOWA);
      var n = info.filter(function (x) { return x.s !== 'ended' && x.el.getAttribute('data-game-day') === today; }).length;
      hint.textContent = n > 1 ? n + ' games today' : hint.getAttribute('data-orig');
    }
    document.querySelectorAll('.hrow[data-live-start], .g-c[data-live-start]').forEach(function (r) {
      var st = new Date(r.getAttribute('data-live-start')).getTime(), en = new Date(r.getAttribute('data-live-end')).getTime();
      r.classList.toggle('is-live', now >= st && now < en);
      r.classList.toggle('is-ended', now >= en);
    });
  }

  // The countdown slot in the card's top row: T–02:14:09 under a day, T–1D 02H beyond, and a red ON AIR
  // light while the game window is open. Ticks every second; the rest of the page re-checks every 30.
  var COLON = '<span class="blink" aria-hidden="true">:</span>';
  function two(n) { return (n < 10 ? '0' : '') + n; }
  function countTick() {
    var now = nowMs(), flipped = false;
    document.querySelectorAll('[data-count]').forEach(function (el) {
      var st = new Date(el.getAttribute('data-count')).getTime(); if (isNaN(st)) return;
      var box = el.closest('[data-live-end]');
      var en = box ? new Date(box.getAttribute('data-live-end')).getTime() : NaN;
      var left = st - now, html, cls = 'wc-count', say, state;
      if (left > 0) {
        var sec = Math.floor(left / 1000), d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
        var verb = (box && box.getAttribute('data-status-verb')) || 'Starts';
        state = 'later';
        if (d >= 1) { html = 'T–' + d + 'D ' + two(h) + 'H'; say = verb + ' in ' + d + (d === 1 ? ' day ' : ' days ') + h + ' h'; }
        else { html = 'T–' + two(h) + COLON + two(m) + COLON + two(sec % 60); say = verb + ' in ' + (h ? h + ' h ' : '') + m + ' min'; }
      } else if (isNaN(en) || now < en) {
        state = 'live'; cls += ' word on-air'; html = '<i class="tally" aria-hidden="true"></i>On air'; say = 'On air now';
      } else { state = 'ended'; cls += ' word'; html = 'Likely final'; say = 'Likely final'; }
      if (el.getAttribute('data-shown') !== html) { el.innerHTML = html; el.className = cls; el.setAttribute('data-shown', html); }
      if (el.getAttribute('aria-label') !== say) el.setAttribute('aria-label', say);
      if (el.getAttribute('data-state') && el.getAttribute('data-state') !== state) flipped = true;
      el.setAttribute('data-state', state);
    });
    return flipped;
  }

  function tick() {
    var now = (window.__IGT_NOW ? new Date(window.__IGT_NOW).getTime() : Date.now());
    heroTick(now);
    document.querySelectorAll('.row[data-live-start], .answer[data-live-start]').forEach(function (el) {
      var st = new Date(el.getAttribute('data-live-start')).getTime();
      var en = new Date(el.getAttribute('data-live-end')).getTime();
      if (isNaN(st) || isNaN(en)) return;
      var state = now >= en ? 'ended' : now >= st ? 'live' : (st - now) <= 3600000 ? 'soon' : '';
      el.classList.toggle('is-live', state === 'live');
      el.classList.toggle('is-soon', state === 'soon');
      el.classList.toggle('is-ended', state === 'ended');
      if (el.classList.contains('answer')) {   // game page: the card shows the state itself (countdown slot, ON AIR)
        look(el, state === 'soon' ? '' : state);
        return;
      }
      // a schedule row (sport pages, the 404's next game): a small line above it
      if (!state) { var old = el.querySelector('.state-line'); if (old) old.remove(); return; }
      var p = pillFor(el), verb = el.getAttribute('data-verb') || 'Started';
      if (state === 'live') {
        p.innerHTML = '<i class="dot" aria-hidden="true"></i>On now <span class="since">· ' + verb + ' ' + ago(now - st) + '</span>';
      } else if (state === 'soon') {
        var m = Math.max(1, Math.round((st - now) / 60000));
        p.textContent = 'Starts in ' + m + ' min';
      } else {
        p.textContent = 'Likely final · score coming';
      }
    });
  }
  tick();
  setInterval(tick, 30000);
  if (document.querySelector('[data-count]')) {
    countTick();
    setInterval(function () { if (!document.hidden && countTick()) tick(); }, 1000);   // a game just started or ended: update the look now
  }
  document.addEventListener('visibilitychange', function () { if (!document.hidden) { tick(); countTick(); } });

  // Sport pages: a long list of upcoming games opens on its first 10, with "Show all N upcoming games"
  // under them. Without JS the button stays hidden and every row shows.
  (function () {
    var btn = document.querySelector('[data-show-all]');
    if (!btn) return;
    var more = [].slice.call(document.querySelectorAll('[data-more]'));
    more.forEach(function (el) { el.hidden = true; });
    btn.hidden = false;
    btn.addEventListener('click', function () {
      more.forEach(function (el) { el.hidden = false; });
      btn.hidden = true;
      var first = more.filter(function (el) { return el.tagName === 'A'; })[0];
      if (first) first.focus({ preventScroll: true });   // keyboard and screen readers carry on from the first new row
    });
  })();

  // Prefill the correction form from ?game=
  var g = document.getElementById('game');
  if (g) { var q = new URLSearchParams(location.search).get('game'); if (q) g.value = q; }
  // Home: the hint under the card scrolls down to the rows, and the rows glide up into place as they
  // scroll in (skipped for reduced motion).
  (function () {
    var sheet = document.querySelector('.sheet');
    var hero = document.querySelector('.hero-full');   // home only
    if (!sheet || !hero) return;
    var calm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    var cue = document.querySelector('.scroll-cue');
    if (cue) cue.addEventListener('click', function (ev) { ev.preventDefault(); sheet.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' }); });

    if (!('IntersectionObserver' in window)) return;
    if (calm) return;
    var items = sheet.querySelectorAll('section > h2, .hrow, nav.sports a, .g-h, .g-c, .g-foot > *');
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (!e.isIntersecting) return;
        e.target.classList.add('in');
        io.unobserve(e.target);
      });
      // a fast flick can skip past an item: show anything that's already above the screen
      sheet.querySelectorAll('.reveal:not(.in)').forEach(function (el) {
        if (el.getBoundingClientRect().bottom < 0) { el.classList.add('in'); io.unobserve(el); }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 });
    items.forEach(function (el) {
      if (el.getBoundingClientRect().top < innerHeight) return; // already visible: no animation
      var sec = el.closest('section');
      var box = el.closest('section, .g-foot, nav');
      var i = box && box !== el ? Array.prototype.indexOf.call(box.querySelectorAll('h2, .hrow, nav.sports a, .g-h, .g-c, .g-foot > *'), el) : 0;
      el.style.setProperty('--d', Math.max(0, Math.min(i, 8)) * 70 + 'ms'); // a playful stagger within each block
      el.classList.add('reveal');
      io.observe(el);
    });
  })();
  // Game page, TV panel: the local FOX/CBS/NBC/ABC station from the visitor's approximate area or a ZIP
  // they type (saved only in this browser). Without JS the box just says "Your local ABC station".
  (function () {
    var card = document.querySelector('[data-chnum][data-has-local]');
    var dataEl = document.getElementById('local-tv');
    if (!card || !dataEl) return;
    var LT; try { LT = JSON.parse(dataEl.textContent); } catch (e) { return; }
    var KEY = 'igt.zip';
    var areaEl = card.querySelector('[data-area]');
    var box = card.querySelector('[data-area-box]');
    var zipOut = card.querySelector('[data-zip-out]');
    var change = card.querySelector('[data-area-change]');
    var form = card.querySelector('[data-zip-form]');
    var input = form.querySelector('input');
    var asked = false;
    function saved() { try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; } }
    function save(z) { try { localStorage.setItem(KEY, z); } catch (e) {} }
    function showForm(on) { form.hidden = !on; change.setAttribute('aria-expanded', on ? 'true' : 'false'); }
    function fill(zip, how) {
      var mid = zip ? LT.z[zip.slice(0, 3)] : null, m = mid ? LT.m[mid] : null;
      card.querySelectorAll('[data-local]').forEach(function (el) {
        var net = el.getAttribute('data-local'), out = el.querySelector('[data-local-out]'), k = el.querySelector('[data-local-k]');
        var st = m && m.s[net];   // [call letters, over-the-air channel]
        if (st) {
          out.textContent = st[0] + ' ';
          var w = document.createElement('span'); w.className = 'vh'; w.textContent = 'channel '; out.appendChild(w);
          var n = document.createElement('b'); n.textContent = st[1]; out.appendChild(n);
          out.className = 'lt-st' + ((st[0] + st[1]).length > 7 ? ' long' : '');
          k.textContent = net + ' near ' + m.n;
        } else {
          out.textContent = 'Your local ' + net + ' station'; out.className = 'lt-st txt';
          k.textContent = net + ' near you';
        }
      });
      box.hidden = false; areaEl.hidden = false;
      zipOut.textContent = zip || 'Set';
      if (!zip) { areaEl.textContent = 'We couldn’t tell your area. Enter your ZIP to see your station.'; showForm(true); return; }
      areaEl.textContent = (m ? '' : 'ZIP ' + zip + ': we don’t list stations there yet. ') + how.charAt(0).toUpperCase() + how.slice(1) + '.';
      input.value = zip;
    }
    function guess() {
      if (asked) return; asked = true;
      var z = saved();
      if (z) return fill(z, 'from the ZIP you saved');
      areaEl.hidden = false; areaEl.textContent = 'Finding your area…';
      fetch('/api/where', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (d) {
          if (d && /^\d{5}$/.test(d.zip || '')) fill(d.zip, 'best guess from your connection' + (d.city ? ' (' + d.city + (d.region ? ', ' + d.region : '') + ')' : ''));
          else fill('', '');
        })
        .catch(function () { fill('', ''); });
    }
    guess();
    change.addEventListener('click', function () {
      showForm(form.hidden); if (!form.hidden) input.focus();
    });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var z = (input.value || '').replace(/\D/g, '').slice(0, 5);
      if (z.length !== 5) { input.setCustomValidity('Enter a 5-digit ZIP code'); input.reportValidity(); return; }
      input.setCustomValidity('');
      save(z); fill(z, 'from your ZIP'); showForm(false);
    });
    input.addEventListener('input', function () { input.setCustomValidity(''); });
  })();
  // Flip card: tap the answer card to spin it to the back (every way to watch). Fine pointers get a
  // tilt that follows the mouse with a soft gold shine; touch gets a small press-tilt. Runs before the
  // jump-to-TV-&-stream code below, so the front flips instead of jumping (the back keeps that link).
  (function () {
    var cards = document.querySelectorAll('[data-flip]');
    if (!cards.length) return;
    var hover = window.matchMedia && matchMedia('(hover: hover) and (pointer: fine)').matches;
    cards.forEach(function (w) {
      var inner = w.querySelector('.wflip-in'), tilt = w.querySelector('.wflip-tilt');
      var front = inner.querySelector('.wcard'), back = inner.querySelector('.wback');
      if (!front || !back) return;
      var hit = front.querySelector('.wc-hit') || front;   // the link stretched over the card
      var flips = 0;
      hit.removeAttribute('data-open-tvs');
      hit.removeAttribute('aria-controls');
      var ch = (front.querySelector('.wc-ch') || {}).textContent || '';
      var at = (front.querySelector('[data-big-time]') || {}).textContent || '';
      hit.setAttribute('aria-label', ((ch ? ch + (at ? ', ' + at : '') + '. ' : '') + 'Show every way to watch').trim());
      w.classList.add('flip-on');
      function setFaces() {
        var showBack = flips % 2 === 1;
        inner.style.setProperty('--flips', flips);
        front.inert = showBack; back.inert = !showBack;
        w.classList.toggle('flipped', showBack);
        // The back lists every way to watch and can be taller than the front: the card grows while it shows.
        inner.style.minHeight = '';
        if (showBack) inner.style.minHeight = back.offsetHeight + 'px';
      }
      setFaces();
      addEventListener('resize', function () { if (flips % 2) setFaces(); });
      function flip(ev) {
        if (ev) ev.preventDefault();
        flips += 1; setFaces();
        if (navigator.vibrate) { try { navigator.vibrate(8); } catch (e) {} }
        setTimeout(function () { (flips % 2 ? back.querySelector('a, button') : hit).focus({ preventScroll: true }); }, 450);
      }
      front.addEventListener('click', flip);
      back.querySelector('[data-flip-back]').addEventListener('click', flip);
      // A tap anywhere on the back that isn't a link or button turns it back to the front
      // (selecting text doesn't count).
      back.addEventListener('click', function (ev) {
        if (ev.target.closest('a, button, input, select, textarea, label')) return;
        if (window.getSelection && String(getSelection()).length) return;
        flip(ev);
      });
      function lean(x, y, strength) {
        var r = w.getBoundingClientRect();
        var px = Math.min(1, Math.max(0, (x - r.left) / r.width)), py = Math.min(1, Math.max(0, (y - r.top) / r.height));
        w.style.setProperty('--ry', ((px - 0.5) * strength).toFixed(2) + 'deg');
        w.style.setProperty('--rx', ((0.5 - py) * strength).toFixed(2) + 'deg');
        w.style.setProperty('--mx', (px * 100).toFixed(1) + '%');
        w.style.setProperty('--my', (py * 100).toFixed(1) + '%');
      }
      function rest() { w.style.setProperty('--rx', '0deg'); w.style.setProperty('--ry', '0deg'); w.classList.remove('lit'); }
      if (hover) {
        tilt.addEventListener('pointermove', function (ev) { w.classList.add('lit'); lean(ev.clientX, ev.clientY, 12); });
        tilt.addEventListener('pointerleave', rest);
      } else {
        tilt.addEventListener('pointerdown', function (ev) { w.classList.add('lit'); lean(ev.clientX, ev.clientY, 8); });
        ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (t) { tilt.addEventListener(t, rest); });
      }
    });
  })();
  // Game page: "All the details" on the card (or the card itself, when it has no back) glides down to
  // Every way to watch, in two calm beats (Brent, Dec 11: the old version still felt like it popped):
  // 1. the card eases up the screen while the details wait, hidden, so nothing races the scroll;
  // 2. once the card has nearly settled, the details fade up a short way, one block after another.
  // Our own easing, not the browser's smooth scroll, which is quick and differs by browser.
  (function () {
    var card = document.querySelector('[data-chnum]');
    if (!card) return;
    var T = { scroll: 1000, fade: 200, riseAt: 820, rise: 900, gap: 150, lift: 28 };   // ms, ms, ms, ms, ms, px
    var inOut = function (x) { return -(Math.cos(Math.PI * x) - 1) / 2; };   // a soft ease in and out
    function glide(to) {
      var from = window.pageYOffset, dist = to - from, t0 = null, stop = false;
      if (Math.abs(dist) < 2) return;
      var halt = function () { stop = true; };   // a swipe or wheel takes over at once
      ['wheel', 'touchstart', 'keydown'].forEach(function (n) { window.addEventListener(n, halt, { passive: true, once: true }); });
      (function step(ts) {
        if (stop) return;
        if (t0 === null) t0 = ts;
        var p = Math.min(1, (ts - t0) / T.scroll);
        window.scrollTo({ top: from + dist * inOut(p), behavior: 'instant' });
        if (p < 1) requestAnimationFrame(step);
      })(performance.now());
    }
    document.querySelectorAll('[data-open-tvs]').forEach(function (t) {
      t.addEventListener('click', function (ev) {
        ev.preventDefault();   // a link to #tv-stream without JS; with JS it glides there
        var calm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
        var sheet = card.closest('.sheet');
        // Where to stop, measured before the details are lowered (scroll-margin keeps it clear of the header).
        var top = Math.max(0, card.getBoundingClientRect().top + window.pageYOffset - (parseFloat(getComputedStyle(card).scrollMarginTop) || 0));
        if (calm || !sheet) { window.scrollTo({ top: top, behavior: 'instant' }); return; }
        var kids = Array.prototype.filter.call(sheet.children, function (k) { return k.offsetParent !== null; });
        // Beat 1: whatever of the details already shows fades out softly (no blink), then waits lowered.
        kids.forEach(function (k) { k.style.transition = 'opacity ' + T.fade + 'ms ease'; k.style.opacity = '0'; });
        setTimeout(function () {
          kids.forEach(function (k) { k.style.transition = 'none'; k.style.transform = 'translateY(' + T.lift + 'px)'; });
          void sheet.offsetHeight;   // start from the lowered spot
          // Beat 2: as the card settles, the blocks drift up into place one after another.
          kids.forEach(function (k, i) {
            var d = (T.riseAt - T.fade + i * T.gap) + 'ms';
            k.style.transition = 'transform ' + T.rise + 'ms cubic-bezier(.22,1,.36,1) ' + d + ', opacity ' + Math.round(T.rise * .75) + 'ms ease ' + d;
            k.style.transform = ''; k.style.opacity = '';
          });
        }, T.fade);
        var end = T.riseAt + (kids.length - 1) * T.gap + T.rise;
        setTimeout(function () { kids.forEach(function (k) { k.style.transition = ''; }); }, end + 50);
        glide(top);
        setTimeout(function () { card.classList.add('flash'); setTimeout(function () { card.classList.remove('flash'); }, 1200); }, T.riseAt);
      });
    });
  })();
})();
