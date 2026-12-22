/* ═══════════════════════════════════════════════════════════════════
   Inicio del sitio público (nov-2026) — templates/public/index.html
   Compañero de static/css/inicio.css.

   - El menú, el botón de redes, la barra de avance, la barra "Reservar" del
     celular y el buzón de sugerencias viven en static/js/sitio.js (común a
     todas las páginas públicas). Aquí queda lo propio del inicio:
   - Sonido del video.
   - Barra de datos del hero: horario de hoy (lo lee de la tabla de
     "Visítanos", una sola fuente) y la PRÓXIMA HORA LIBRE real, con las
     mismas APIs públicas de /reservar/. Si algo falla, la celda queda en
     "Reserva en línea" y nunca muestra un dato inventado.
   - Servicios destacados, fotos de la galería y reseñas.
   ═══════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function getJSON(url) {
    return fetch(url, { headers: { Accept: 'application/json' } }).then(function (r) {
      if (!r.ok) throw new Error(url + ' ' + r.status);
      return r.json();
    });
  }
  function pad(n) { return String(n).padStart(2, '0'); }
  function bogotaNow() { return new Date(new Date().toLocaleString('en-US', { timeZone: 'America/Bogota' })); }
  function ymd(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function hourLabel(t) {
    var p = t.split(':').map(Number);
    return (p[0] % 12 || 12) + ':' + pad(p[1]) + (p[0] >= 12 ? ' p. m.' : ' a. m.');
  }
  function money(n) { return '$' + Math.round(Number(n)).toLocaleString('es-CO'); }
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var DOW = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];

  // ─── Sonido del video del club ──────────────────────────────────
  var video = $('club-video'), muteBtn = $('unmute-btn');
  if (video && muteBtn) {
    muteBtn.addEventListener('click', function () {
      video.muted = !video.muted;
      $('mute-icon').hidden = !video.muted;
      $('unmute-icon').hidden = video.muted;
      muteBtn.setAttribute('aria-pressed', String(!video.muted));
    });
  }

  // ─── Contadores de El Club ──────────────────────────────────────
  function animateCounter(span, target) {
    if (reduced) { span.textContent = target.toLocaleString('es-CO'); return; }
    var start = performance.now(), dur = 1600;
    (function step(now) {
      var t = Math.min(1, (now - start) / dur);
      span.textContent = Math.round(target * (1 - Math.pow(1 - t, 3))).toLocaleString('es-CO');
      if (t < 1) requestAnimationFrame(step);
    })(start);
  }
  if ('IntersectionObserver' in window) {
    var counterIO = new IntersectionObserver(function (entries, obs) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        var span = en.target.querySelector('.counter');
        if (span) animateCounter(span, parseInt(en.target.dataset.countTo, 10) || 0);
        obs.unobserve(en.target);
      });
    }, { threshold: 0.4 });
    document.querySelectorAll('[data-count-to]').forEach(function (n) { counterIO.observe(n); });
  } else {
    document.querySelectorAll('[data-count-to]').forEach(function (n) {
      var span = n.querySelector('.counter'); if (span) span.textContent = n.dataset.countTo;
    });
  }

  // ─── Horario de hoy (se lee de la tabla de "Visítanos") ─────────
  (function () {
    var dow = String(bogotaNow().getDay());
    document.querySelectorAll('#in-hours [data-dow]').forEach(function (row) {
      if (row.dataset.dow.split(',').indexOf(dow) === -1) return;
      row.classList.add('is-today');
      var out = $('in-dock-hours'), dd = row.querySelector('dd');
      if (out && dd) out.textContent = dd.textContent.trim();
    });
  })();

  // ─── Servicios destacados (tarjetas por nivel) ──────────────────
  // Keratina (sin nivel) cae en 'Club', crema neutro, como en /reservar/ y
  // /services/; igual el inicio no muestra los servicios a consulta.
  function tierOf(name) {
    var n = name.toLowerCase();
    if (n.indexOf('diamond') !== -1 || n.indexOf('diamante') !== -1 || n.indexOf('vip') !== -1) return ['is-diamond', 'Diamond'];
    if (n.indexOf('silver') !== -1 || n.indexOf('plata') !== -1) return ['is-silver', 'Silver'];
    if (n.indexOf('gold') !== -1 || n.indexOf('oro') !== -1) return ['is-gold', 'Gold'];
    return ['is-club', 'Club'];
  }
  function featured(all) {
    var bookable = all.filter(function (s) { return !s.requires_consultation; });
    var levels = bookable.filter(function (s) {
      var n = s.name.toLowerCase();
      return (n.indexOf('silver') !== -1 || n.indexOf('gold') !== -1 || n.indexOf('diamond') !== -1) && n.indexOf('dama') === -1;
    });
    // Uno por nivel (Silver, Gold, Diamond); si no hay niveles, los tres primeros.
    var seen = {}, out = [];
    levels.forEach(function (s) {
      var t = tierOf(s.name)[1];
      if (!seen[t]) { seen[t] = true; out.push(s); }
    });
    if (out.length < 3) levels.forEach(function (s) { if (out.length < 3 && out.indexOf(s) === -1) out.push(s); });
    if (!out.length) out = bookable.slice(0, 3);
    return out.slice(0, 3).sort(function (a, b) { return Number(a.price) - Number(b.price); });
  }
  function renderTiers(list) {
    var box = $('services-grid');
    if (!box) return;
    if (!list.length) { box.innerHTML = '<p class="in-tiers-note">No hay servicios disponibles por ahora.</p>'; return; }
    box.innerHTML = list.map(function (s, i) {
      var t = tierOf(s.name);
      return '<a class="in-tier ' + t[0] + '" href="/reservar/?servicio=' + s.id + '">' +
        '<span class="in-tier-top"><span class="in-tier-tag">' + t[1] + '</span><span class="in-tier-num">' + pad(i + 1) + '</span></span>' +
        '<h3 class="in-tier-name">' + esc(s.name) + '</h3>' +
        (s.description ? '<p class="in-tier-desc">' + esc(s.description) + '</p>' : '') +
        '<span class="in-tier-price"><b>' + money(s.price) + '</b><span>' + s.duration_minutes + ' min</span></span>' +
        '<span class="in-tier-cta">Reservar <i aria-hidden="true">→</i></span></a>';
    }).join('');
  }

  // ─── Próxima hora libre (hero) ──────────────────────────────────
  function nextFreeSlot(svc, barbers, closed) {
    var list = svc.exclusive_barber_id ? barbers.filter(function (b) { return b.id === svc.exclusive_barber_id; }) : barbers;
    // La hora del hero lleva a "El primero libre": el perfil independiente no cuenta (spec 005).
    list = list.filter(function (b) { return !b.independiente; });
    if (!list.length) return Promise.resolve(null);
    var today = bogotaNow(); today.setHours(0, 0, 0, 0);
    var i = 0, MAX = 6;
    function tryDay() {
      if (i >= MAX) return Promise.resolve(null);
      var d = new Date(today); d.setDate(today.getDate() + i);
      var date = ymd(d), idx = i; i++;
      if (closed[date]) return tryDay();
      return Promise.allSettled(list.map(function (b) {
        return getJSON('/api/barbers/' + b.id + '/availability/?date=' + date + '&service_id=' + svc.id);
      })).then(function (results) {
        var now = bogotaNow(), nowMin = now.getHours() * 60 + now.getMinutes(), best = null;
        results.forEach(function (res) {
          if (res.status !== 'fulfilled' || res.value.day_off) return;
          (res.value.slots || []).forEach(function (slot) {
            if (!slot.available) return;
            var p = slot.time.split(':').map(Number);
            if (idx === 0 && p[0] * 60 + p[1] <= nowMin) return;
            if (!best || slot.time < best) best = slot.time;
          });
        });
        if (!best) return tryDay();
        var day = idx === 0 ? 'Hoy' : idx === 1 ? 'Mañana' : DOW[d.getDay()] + ' ' + d.getDate();
        return { label: day + ' · ' + hourLabel(best) };
      });
    }
    return tryDay();
  }
  function showNextSlot(svc, barbers, closed) {
    var cell = $('in-dock-next'), val = $('in-dock-next-val');
    if (!cell || !val) return;
    nextFreeSlot(svc, barbers, closed).then(function (found) {
      if (!found) return;
      val.innerHTML = '<span class="in-live" aria-hidden="true"></span>' + esc(found.label);
      cell.href = '/reservar/?servicio=' + svc.id;
    }).catch(function () { /* la celda se queda en "Reserva en línea" */ });
  }

  getJSON('/api/servicios-nativos/').then(function (data) {
    var all = (data.servicios || []);
    var list = featured(all);
    renderTiers(list);
    if (!list.length) return;
    Promise.all([
      getJSON('/api/barberos-nativos/'),
      getJSON('/api/blocked-dates/').catch(function () { return []; })
    ]).then(function (res) {
      var closed = {};
      (Array.isArray(res[1]) ? res[1] : []).forEach(function (b) { if (!b.start_time) closed[b.date] = true; });
      showNextSlot(list[0], res[0].barberos || [], closed);
    }).catch(function () { /* sin barberos: no se muestra hora */ });
  }).catch(function () {
    var box = $('services-grid');
    if (box) box.innerHTML = '<p class="in-tiers-note">No pudimos cargar los servicios. Intenta de nuevo más tarde.</p>';
  });

  // ─── Fotos de la galería (si hay) ───────────────────────────────
  getJSON('/api/gallery/').then(function (items) {
    var film = $('in-film');
    if (!film || !Array.isArray(items) || !items.length) return;
    film.innerHTML = items.slice(0, 10).map(function (g) {
      // Fotos livianas (dic-2026): versión del tamaño de la tarjeta, no el original.
      return '<a href="/gallery/"><img src="' + esc(g.image_src || g.image) + '"' +
        (g.image_srcset ? ' srcset="' + esc(g.image_srcset) + '" sizes="(min-width: 523px) 230px, 44vw"' : '') +
        ' alt="' + esc(g.title || 'Trabajo de Área 30') + '" loading="lazy" decoding="async"></a>';
    }).join('');
    film.hidden = false;
  }).catch(function () { /* sin galería: solo quedan los botones */ });

  // ─── Reseñas ────────────────────────────────────────────────────
  getJSON('/api/reviews/').then(function (data) {
    var track = $('reviews-track'), loader = $('reviews-loader'), empty = $('reviews-empty');
    if (loader) loader.hidden = true;
    var reviews = data.reviews || [];
    if (!reviews.length) { if (empty) empty.hidden = false; return; }
    track.innerHTML = reviews.map(function (r) {
      var stars = '';
      for (var i = 0; i < 5; i++) stars += i < r.barber_rating ? '★' : '<i>★</i>';
      var meta = [r.service_name, r.barber_name].filter(Boolean).map(esc).join(' · ');
      return '<article class="in-review">' +
        '<div class="in-review-stars" aria-label="' + r.barber_rating + ' de 5 estrellas">' + stars + '</div>' +
        (r.comment ? '<blockquote>“' + esc(r.comment) + '”</blockquote>'
                   : '<blockquote class="is-empty">Sin comentario adicional.</blockquote>') +
        '<div class="in-review-who"><span class="in-review-ava" aria-hidden="true">' +
        esc(String(r.client_name || '?').charAt(0).toUpperCase()) + '</span><div><b>' + esc(r.client_name) + '</b>' +
        (meta ? '<small>' + meta + '</small>' : '') + '</div><time>' + esc(r.date) + '</time></div></article>';
    }).join('');
    track.hidden = false;
  }).catch(function () {
    if ($('reviews-loader')) $('reviews-loader').hidden = true;
    if ($('reviews-empty')) $('reviews-empty').hidden = false;
  });
})();
