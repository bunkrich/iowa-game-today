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

  // Header pill: "Checked today" / "Checked yesterday" in the viewer's own day (the date stays otherwise)
  document.querySelectorAll('[data-day]').forEach(function (el) {
    var today = dayKey(new Date(), viewer), y = new Date(); y.setDate(y.getDate() - 1);
    var d = el.getAttribute('data-day');
    if (d === today) el.textContent = 'today'; else if (d === dayKey(y, viewer)) el.textContent = 'yesterday';
  });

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
      note: function (r) { return r === 0 ? 'Today’s game' : r === -1 ? 'Yesterday’s game' : null; }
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
    // Home, built on a day with no game: once the next game's day arrives, "No Iowa game today" is wrong.
    var lead = document.querySelector('[data-no-game-before]');
    if (lead && today >= lead.getAttribute('data-no-game-before')) {
      lead.hidden = true;
      var nh = document.querySelector('[data-next-h]'); if (nh) nh.hidden = true;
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
    if (sameZone(d)) el.hidden = true; else el.textContent = clock(d, IOWA) + ' in Iowa';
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

  // Count key taps (only when Umami is loaded on the real site)
  document.addEventListener('click', function (ev) {
    var t = ev.target.closest && ev.target.closest('[data-track]');
    if (!t) return;
    try { if (window.umami) umami.track(t.getAttribute('data-track'), { game: t.getAttribute('data-game') || '' }); } catch (e) {}
  });


  // Game-state look: "Starts in 25 min" → "On now" → "Likely final".
  // Based on the scheduled start + a typical game length (no live data),
  // so the label says "On now", not a score. Re-checks every 30 seconds.
  var subEl = document.querySelector('[data-hero-sub]');
  var subOrig = subEl ? subEl.textContent : '';
  function ago(ms) {
    var m = Math.max(0, Math.round(ms / 60000));
    return m < 60 ? m + ' min ago' : Math.floor(m / 60) + 'h ' + (m % 60) + 'm ago';
  }
  function pillFor(el) {
    var p = el.querySelector('.state');
    if (!p) {
      p = document.createElement('span'); p.className = 'state';
      if (el.classList.contains('row')) {
        var line = document.createElement('div'); line.className = 'state-line';
        line.appendChild(p); el.insertBefore(line, el.firstChild);
      } else el.insertBefore(p, el.firstChild);
    }
    return p;
  }
  // Which home card to show: a game on now, else the next one that hasn't ended,
  // else the last card (tomorrow's game). Status line gets a countdown or "On now".
  function span(ms) {
    var m = Math.max(1, Math.round(ms / 60000)), h = Math.floor(m / 60);
    return h ? h + 'H ' + ('0' + (m % 60)).slice(-2) + 'M' : m + ' MIN';
  }
  function heroTick(now) {
    var cards = [].slice.call(document.querySelectorAll('[data-hc]'));
    if (!cards.length) return;
    var info = cards.map(function (c) {
      var st = new Date(c.getAttribute('data-live-start')).getTime();
      var en = new Date(c.getAttribute('data-live-end')).getTime();
      var s = isNaN(st) ? 'later' : now >= en ? 'ended' : now >= st ? 'live' : 'later';
      return { el: c, st: st, s: s };
    });
    var pick = info.filter(function (x) { return x.s === 'live'; })[0] ||
               info.filter(function (x) { return x.s === 'later'; })[0] || info[info.length - 1];
    var anyEnded = info.some(function (x) { return x.s === 'ended'; });
    var note = document.querySelector('[data-ended-note]');
    if (note) note.hidden = !(anyEnded && pick.s !== 'live' && info.indexOf(pick) === info.length - 1 && cards.length > 1);
    info.forEach(function (x) {
      var c = x.el, show = x === pick;
      if (cards.length > 1) c.hidden = !show;
      c.classList.toggle('is-live', x.s === 'live');
      var status = c.querySelector('[data-status]'), label = c.querySelector('[data-label]');
      var big = c.querySelector('[data-big-time]');
      if (!status.hasAttribute('data-orig')) status.setAttribute('data-orig', status.textContent);
      if (label && !label.hasAttribute('data-orig')) label.setAttribute('data-orig', label.textContent);
      if (x.s === 'live') {
        status.innerHTML = '<i class="dot" aria-hidden="true"></i>On now · started ' + span(now - x.st).toLowerCase() + ' ago';
        if (label && !label.classList.contains('warn')) label.textContent = 'On now';
        if (big) big.textContent = 'Started ' + big.getAttribute('data-orig');
      } else {
        var left = x.st - now;
        status.textContent = (!isNaN(left) && left > 0 && left <= 24 * 3600000)
          ? (status.getAttribute('data-orig').split(' · ')[0] + ' · ' + (c.getAttribute('data-status-verb') || 'Starts') + ' in ' + span(left))
          : status.getAttribute('data-orig');
        if (label) label.textContent = label.getAttribute('data-orig');
        if (big && big.getAttribute('data-orig')) big.textContent = big.getAttribute('data-orig');
      }
    });
    // Only one visible h1 at a time: the card on screen holds it
    cards.forEach(function (c) {
      var h = c.querySelector('.hc-match');
      if (h && h.tagName === 'H1' && c.hidden) {
        var vis = cards.filter(function (k) { return !k.hidden; })[0], vh = vis && vis.querySelector('.hc-match');
        if (vh && vh.tagName !== 'H1') {
          var n1 = document.createElement('h1'); n1.className = vh.className; n1.textContent = vh.textContent; vh.replaceWith(n1);
          var n2 = document.createElement('h2'); n2.className = h.className; n2.textContent = h.textContent; h.replaceWith(n2);
        }
      }
    });
    document.querySelectorAll('.strip-row[data-live-start]').forEach(function (r) {
      var st = new Date(r.getAttribute('data-live-start')).getTime(), en = new Date(r.getAttribute('data-live-end')).getTime();
      r.classList.toggle('is-live', now >= st && now < en);
      r.classList.toggle('is-ended', now >= en);
    });
  }

  function tick() {
    var now = (window.__IGT_NOW ? new Date(window.__IGT_NOW).getTime() : Date.now()), liveRows = [];
    heroTick(now);
    document.querySelectorAll('.row[data-live-start], .answer[data-live-start]').forEach(function (el) {
      var st = new Date(el.getAttribute('data-live-start')).getTime();
      var en = new Date(el.getAttribute('data-live-end')).getTime();
      if (isNaN(st) || isNaN(en) || el.querySelector('.score.pending, .final.pending')) return;   // already in Results
      var state = now >= en ? 'ended' : now >= st ? 'live' : (st - now) <= 3600000 ? 'soon' : '';
      el.classList.toggle('is-live', state === 'live');
      el.classList.toggle('is-soon', state === 'soon');
      el.classList.toggle('is-ended', state === 'ended');
      if (!state) { var old = el.querySelector('.state-line') || el.querySelector('.state'); if (old) old.remove(); var k0 = el.querySelector('[data-label][data-orig]'); if (k0) k0.textContent = k0.getAttribute('data-orig'); return; }
      var p = pillFor(el), verb = el.getAttribute('data-verb') || 'Started';
      if (state === 'live') {
        p.innerHTML = '<i class="dot" aria-hidden="true"></i>On now <span class="since">· ' + verb + ' ' + ago(now - st) + '</span>';
        if (el.classList.contains('row') && el.classList.contains('big')) liveRows.push(el);
      } else if (state === 'soon') {
        var m = Math.max(1, Math.round((st - now) / 60000));
        p.textContent = 'Starts in ' + m + ' min';
      } else {
        p.textContent = 'Likely final · score coming';
      }
      var k = el.querySelector('[data-label]');
      if (k && !k.classList.contains('warn')) { if (!k.hasAttribute('data-orig')) k.setAttribute('data-orig', k.textContent); k.textContent = state === 'live' ? 'On now' : state === 'ended' ? 'Aired on' : k.getAttribute('data-orig'); }
      el.classList.toggle('is-live-answer', state === 'live');
    });
    // Live games float to the top of Today, and the subtitle says so
    liveRows.slice().reverse().forEach(function (r) {
      var first = r.parentNode.querySelector('.row.big');
      if (first && first !== r) r.parentNode.insertBefore(r, first);
    });
    if (subEl) {
      var n = liveRows.length;
      subEl.textContent = n ? (n === 1 ? '1 Iowa game on now.' : n + ' Iowa games on now.') + ' Tap one for the watch link, radio and sources.' : subOrig;
    }
  }
  tick();
  setInterval(tick, 30000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) tick(); });

  // Prefill the correction form from ?game=
  var g = document.getElementById('game');
  if (g) { var q = new URLSearchParams(location.search).get('game'); if (q) g.value = q; }
  // The big answer + glass sheet (home and game pages).
  // --above: how far down the answer starts, so it fills exactly the rest of the first screen.
  // --p: 0 at the top, 1 once the sheet covers the answer; the answer fades back as it rises.
  // Rows in the sheet glide up into place as they scroll in (skipped for reduced motion).
  (function () {
    var sheet = document.querySelector('.sheet');
    var hero = document.querySelector('.hero-full');   // home only: game pages have no full-screen hero
    if (!sheet || !hero) return;
    var root = document.documentElement, ticking = false;
    // The answer is the first thing in <main>, and <main> never moves, so its top is where the answer starts.
    function measure() {
      var m = hero.parentNode, pad = parseFloat(getComputedStyle(m).paddingTop) || 0;
      root.style.setProperty('--above', Math.round(m.getBoundingClientRect().top + scrollY + pad) + 'px');
    }
    function fade() {
      ticking = false;
      var p = Math.max(0, Math.min(1, 1 - sheet.getBoundingClientRect().top / innerHeight));
      p = p * p * (3 - 2 * p); // ease in and out so the fade starts and settles gently
      hero.style.setProperty('--p', p.toFixed(3));
    }
    measure(); fade();
    addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(fade); } }, { passive: true });
    addEventListener('resize', function () { measure(); fade(); });

    var cue = document.querySelector('.scroll-cue');
    if (cue) cue.addEventListener('click', function (ev) { ev.preventDefault(); sheet.scrollIntoView({ behavior: 'smooth', block: 'start' }); });

    if (!('IntersectionObserver' in window)) return;
    if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var items = sheet.querySelectorAll('section > h2, .row, nav.sports, section.facts, .back');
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
      var i = sec && sec !== el ? Array.prototype.indexOf.call(sec.querySelectorAll('h2, .row, nav.sports'), el) : 0;
      el.style.setProperty('--d', Math.max(0, Math.min(i, 5)) * 60 + 'ms'); // small stagger within each section
      el.classList.add('reveal');
      io.observe(el);
    });
  })();
  // "TV & stream" card: local FOX/CBS/NBC/ABC station from the visitor's approximate area
  // (asked for only when the card is opened) or a ZIP they type, saved only in this browser.
  (function () {
    var card = document.querySelector('[data-chnum][data-has-local]');
    var dataEl = document.getElementById('local-tv');
    if (!card || !dataEl) return;
    var LT; try { LT = JSON.parse(dataEl.textContent); } catch (e) { return; }
    var KEY = 'igt.zip';
    var areaEl = card.querySelector('[data-area]');
    var form = card.querySelector('[data-zip-form]');
    var input = form.querySelector('input');
    var asked = false;
    function saved() { try { return localStorage.getItem(KEY) || ''; } catch (e) { return ''; } }
    function save(z) { try { localStorage.setItem(KEY, z); } catch (e) {} }
    function fill(zip, how) {
      var mid = zip ? LT.z[zip.slice(0, 3)] : null, m = mid ? LT.m[mid] : null;
      card.querySelectorAll('[data-local]').forEach(function (el) {
        var net = el.getAttribute('data-local'), out = el.querySelector('[data-local-out]');
        if (m && m.s[net]) { out.textContent = m.s[net]; out.classList.remove('dim'); }
        else { out.textContent = zip ? 'look for your local ' + net + ' station in your guide' : 'enter your ZIP below'; out.classList.add('dim'); }
      });
      if (!zip) { areaEl.textContent = 'We couldn’t tell your area.'; form.hidden = false; return; }
      areaEl.textContent = (m ? m.n + ' area' : 'ZIP ' + zip + ': we don’t list stations there yet') + ' · ' + how + '.';
      input.value = zip;
    }
    function guess() {
      if (asked) return; asked = true;
      var z = saved();
      if (z) return fill(z, 'from the ZIP you saved');
      areaEl.textContent = 'Finding your area…';
      fetch('/api/where', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : {}; })
        .then(function (d) {
          if (d && /^\d{5}$/.test(d.zip || '')) fill(d.zip, 'best guess from your connection' + (d.city ? ' (' + d.city + (d.region ? ', ' + d.region : '') + ')' : ''));
          else fill('', '');
        })
        .catch(function () { fill('', ''); });
    }
    if (card.tagName !== 'DETAILS' || card.open) guess();
    else card.addEventListener('toggle', function () { if (card.open) guess(); });
    card.querySelector('[data-area-change]').addEventListener('click', function () {
      form.hidden = !form.hidden; if (!form.hidden) input.focus();
    });
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var z = (input.value || '').replace(/\D/g, '').slice(0, 5);
      if (z.length !== 5) { input.setCustomValidity('Enter a 5-digit ZIP code'); input.reportValidity(); return; }
      input.setCustomValidity('');
      save(z); fill(z, 'from your ZIP'); form.hidden = true;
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
      var flips = 0;
      front.removeAttribute('data-open-tvs');
      front.removeAttribute('aria-controls');
      var ch = (front.querySelector('.wc-ch') || {}).textContent || '';
      front.setAttribute('aria-label', ('Show every way to watch ' + ch).trim());
      w.classList.add('flip-on');
      function setFaces() {
        var showBack = flips % 2 === 1;
        inner.style.setProperty('--flips', flips);
        front.inert = showBack; back.inert = !showBack;
        w.classList.toggle('flipped', showBack);
      }
      setFaces();
      function flip(ev) {
        if (ev) ev.preventDefault();
        flips += 1; setFaces();
        if (navigator.vibrate) { try { navigator.vibrate(8); } catch (e) {} }
        setTimeout(function () { (flips % 2 ? back.querySelector('a, button') : front).focus({ preventScroll: true }); }, 450);
      }
      front.addEventListener('click', flip);
      back.querySelector('[data-flip-back]').addEventListener('click', flip);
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
  // Game page: tapping the answer card jumps to TV & stream in The details (opening it if closed).
  (function () {
    var card = document.querySelector('[data-chnum]');
    if (!card) return;
    document.querySelectorAll('[data-open-tvs]').forEach(function (t) {
      t.addEventListener('click', function () {
        card.open = true;
        card.scrollIntoView({ behavior: 'smooth', block: 'start' });
        card.classList.add('flash'); setTimeout(function () { card.classList.remove('flash'); }, 1200);
      });
    });
  })();
})();
