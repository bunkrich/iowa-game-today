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

  // Start times in the viewer's own zone, with Iowa time beside it
  document.querySelectorAll('[data-start]').forEach(function (el) {
    var d = new Date(el.getAttribute('data-start'));
    if (isNaN(d)) return;
    var mine = clock(d, viewer), iowa = clock(d, IOWA);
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

  // Share button
  document.querySelectorAll('.share').forEach(function (b) {
    b.addEventListener('click', function () {
      var data = { title: document.title, url: location.href };
      if (navigator.share) { navigator.share(data).catch(function () {}); return; }
      if (navigator.clipboard) navigator.clipboard.writeText(location.href).then(function () { b.textContent = 'Link copied'; });
    });
  });

  // Count key taps (only when Umami is loaded on the real site)
  document.addEventListener('click', function (ev) {
    var t = ev.target.closest && ev.target.closest('[data-track]');
    if (!t) return;
    try { if (window.umami) umami.track(t.getAttribute('data-track'), { game: t.getAttribute('data-game') || '' }); } catch (e) {}
  });

  // Prefill the correction form from ?game=
  var g = document.getElementById('game');
  if (g) { var q = new URLSearchParams(location.search).get('game'); if (q) g.value = q; }
})();
