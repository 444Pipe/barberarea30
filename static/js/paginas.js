/* ═══════════════════════════════════════════════════════════════════
   Páginas interiores del sitio público (nov-2026). Compañero de
   static/css/paginas.css. Cada bloque corre solo si la página tiene su
   contenedor:

   - /services/      #pg-svcs  → catálogo con filtro por nivel (Silver, Gold,
                     Diamond…), color por nombre y botón directo a /reservar/.
                     Cada sede tiene su carta: con más de una sede en uso
                     aparece el selector de sede (?sede=cumaral llega elegida).
   - /profesionales/ #pg-team  → equipo; cada tarjeta reserva con ese barbero.
                     Con más de una sede aparece el filtro por sede.
   - /gallery/       #pg-gal   → fotos con filtro por barbero y visor
                     (flechas, teclado y deslizar en celular).

   Todo lo que viene de la API se escapa antes de pintarse.
   ═══════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var WHATSAPP = '573112651032';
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
  function money(n) { return '$' + Math.round(Number(n)).toLocaleString('es-CO'); }
  function reveal(node) { if (window.A30 && window.A30.reveal) window.A30.reveal(node); }
  function failNote(box, text) {
    box.innerHTML = '<p class="pg-note">' + text + '<br><button type="button" class="in-more" data-retry>Intentar de nuevo</button></p>';
  }

  // Chips de filtro: una fila de botones con aria-pressed.
  function chips(box, items, current, onPick) {
    box.innerHTML = items.map(function (it) {
      return '<button type="button" class="pg-chip" data-key="' + esc(it.key) + '" aria-pressed="' + (it.key === current) + '"' +
        (it.dot ? ' style="--dot:' + it.dot + '"' : '') + '>' + (it.dot ? '<i aria-hidden="true"></i>' : '') +
        (it.img ? '<img src="' + esc(it.img) + '" alt="" width="28" height="28" loading="lazy" data-sede-logo="' + esc(it.key) + '">' : '') +
        esc(it.label) + (it.n != null ? ' <small>' + it.n + '</small>' : '') + '</button>';
    }).join('');
    box.onclick = function (e) {
      var b = e.target.closest('[data-key]');
      if (!b) return;
      Array.prototype.forEach.call(box.querySelectorAll('[data-key]'), function (x) {
        x.setAttribute('aria-pressed', String(x === b));
      });
      onPick(b.dataset.key);
    };
  }

  // ─── Servicios ──────────────────────────────────────────────────
  // Mismo criterio de color que /reservar/ y el inicio: por el nombre.
  var TIERS = [
    { key: 'silver', label: 'Silver', dot: '#c9ced6' },
    { key: 'gold', label: 'Gold', dot: '#C9A24A' },
    { key: 'diamond', label: 'Diamond', dot: '#8fd3e8' },
    { key: 'otros', label: 'Otros', dot: '#efe7d6' }
  ];
  function tierOf(s) {
    var n = String(s.name).toLowerCase();
    if (n.indexOf('diamond') !== -1 || n.indexOf('diamante') !== -1) return 'diamond';
    if (n.indexOf('silver') !== -1 || n.indexOf('plata') !== -1) return 'silver';
    if (n.indexOf('gold') !== -1 || n.indexOf('oro') !== -1) return 'gold';
    return 'otros';
  }
  function featuresOf(text) {
    return String(text || '').split(/[\n,;]+|\s+y\s+/i)
      .map(function (t) { return t.trim().replace(/\.$/, ''); })
      .filter(function (t) { return t.length > 1; })
      .map(function (t) { return t.charAt(0).toUpperCase() + t.slice(1); });
  }
  function serviceCard(s) {
    var consult = !!s.requires_consultation, tier = tierOf(s);
    var label = consult ? 'A consulta' : (tier === 'otros' ? 'Club' : tier.charAt(0).toUpperCase() + tier.slice(1));
    var body = '';
    if (s.description && consult) body = '<p>' + esc(s.description) + '</p>';
    else if (s.description) {
      var f = featuresOf(s.description);
      body = f.length > 1 ? '<ul>' + f.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>'
                          : '<p>' + esc(s.description) + '</p>';
    }
    var wa = 'https://wa.me/' + WHATSAPP + '?text=' + encodeURIComponent(
      'Hola Área 30 👋 Quiero agendar el servicio *' + s.name + '* (a consulta). ¿Me podrían indicar disponibilidad y precio?');
    return '<article class="pg-svc ' + (consult ? 'is-consult' : 'is-' + tier) + '" data-reveal>' +
      '<div class="pg-svc-top"><span class="pg-svc-tag">' + label + '</span>' +
      (consult ? '' : '<span class="pg-svc-time">' + esc(s.duration_minutes) + ' min</span>') + '</div>' +
      '<h2>' + esc(s.name) + '</h2>' + body +
      '<div class="pg-svc-foot"><div class="pg-svc-price">' +
      (consult ? '<small>Precio</small>Según el trabajo' : '<small>Precio</small>' + money(s.price)) + '</div>' +
      (consult
        ? '<a class="pg-svc-go" href="' + wa + '" target="_blank" rel="noopener">WhatsApp <span aria-hidden="true">→</span></a>'
        : '<a class="pg-svc-go" href="/reservar/?servicio=' + s.id + '" aria-label="Reservar ' + esc(s.name) + '">Reservar <span aria-hidden="true">→</span></a>') +
      '</div></article>';
  }
  function initServices() {
    var grid = $('pg-svcs'), bar = $('pg-svc-chips'), count = $('pg-svc-count'), sedeBar = $('pg-svc-sedes');
    if (!grid) return;
    // Cada sede tiene su carta. `sede` es la que se está mostrando; con una sola
    // sede en uso (sin barberos activos en la otra) no hay nada que elegir.
    var every = [], all = [], current = 'todos', sede = 'restrepo', hashBound = false;
    function tierItems() {
      return [{ key: 'todos', label: 'Todos', n: all.length }].concat(TIERS.map(function (t) {
        return { key: t.key, label: t.label, dot: t.dot, n: all.filter(function (s) { return tierOf(s) === t.key; }).length };
      }).filter(function (t) { return t.n > 0; }));
    }
    function paint() {
      var list = all.filter(function (s) { return current === 'todos' || tierOf(s) === current; });
      grid.innerHTML = list.length ? list.map(serviceCard).join('')
                                   : '<p class="pg-note">No hay servicios disponibles por ahora.</p>';
      if (count) count.textContent = list.length + (list.length === 1 ? ' servicio' : ' servicios');
      reveal(grid);
    }
    function draw() {
      // Tema por sede (tema_sede.css): Cumaral = urbano. Solo si hay selector de sede.
      if (sedeBar && !sedeBar.hidden) document.documentElement.dataset.sede = sede;
      all = every.filter(function (s) { return !s.sede || s.sede === sede; });
      var items = tierItems();
      if (!items.some(function (t) { return t.key === current; })) current = 'todos';
      // Con un solo nivel (la carta de Cumaral no tiene Silver/Gold/Diamond) sobran los filtros.
      if (bar) {
        bar.hidden = items.length <= 2;
        chips(bar, items, current, function (key) {
          current = key;
          history.replaceState(null, '', key === 'todos' ? location.pathname + location.search : '#' + key);
          paint();
        });
      }
      paint();
    }
    function load() {
      grid.innerHTML = '<div class="in-spin" role="status" aria-label="Cargando servicios"></div>';
      Promise.all([
        getJSON('/api/servicios-nativos/?sede=todas'),
        getJSON('/api/barberos-nativos/?sede=todas').catch(function () { return {}; })
      ]).then(function (res) {
        every = (res[0].servicios || []).slice().sort(function (a, b) {
          return (!!a.requires_consultation - !!b.requires_consultation) || (Number(a.price) - Number(b.price));
        });
        // Sedes con barberos activos: solo esas se ofrecen al público.
        var sedes = res[1].sedes || [];
        sede = res[1].sede_principal || 'restrepo';
        var want = (new URLSearchParams(location.search).get('sede') || '').toLowerCase();
        if (sedes.some(function (x) { return x.slug === want; })) sede = want;
        else if (sedes.length === 1) sede = sedes[0].slug;
        if (sedeBar && sedes.length > 1) {
          sedeBar.hidden = false;
          chips(sedeBar, sedes.map(function (x) { return { key: x.slug, label: 'Sede ' + x.nombre, img: x.logo }; }), sede, function (key) {
            sede = key; current = 'todos';
            history.replaceState(null, '', location.pathname + '?sede=' + key);
            draw();
          });
        }
        // Enlace directo: /services/#gold abre ese nivel.
        current = location.hash.slice(1).toLowerCase() || 'todos';
        draw();
        // Si cambia el #nivel con la página ya abierta (enlace del menú, atrás/adelante).
        if (!hashBound) {
          hashBound = true;
          window.addEventListener('hashchange', function () {
            var h = location.hash.slice(1).toLowerCase() || 'todos';
            if (h !== current) { current = h; draw(); }
          });
        }
      }).catch(function () {
        failNote(grid, 'No pudimos cargar los servicios.');
        grid.querySelector('[data-retry]').onclick = load;
      });
    }
    load();
  }

  // ─── Profesionales ──────────────────────────────────────────────
  function proCard(b, showSede) {
    var name = b.display_name || 'Barbero';
    var first = name.trim().split(/\s+/)[0];
    var role = Array.isArray(b.specialties) && b.specialties.length
      ? b.specialties.slice(0, 3).map(function (s) { return s.name; }).join(' · ') : 'Barbero del club';
    var rating = Number(b.rating);
    return '<article class="pg-pro" data-reveal>' +
      '<div class="pg-pro-photo">' + (b.avatar
        ? '<img src="' + esc(b.avatar) + '" alt="' + esc(name) + '" loading="lazy">'
        : '<span class="pg-pro-mono" aria-hidden="true">' + esc(name.charAt(0).toUpperCase()) + '</span>') + '</div>' +
      '<div class="pg-pro-txt">' +
        '<span class="pg-pro-role">' + esc(role) + '</span>' +
        '<h2>' + esc(name) + '</h2>' +
        '<div class="pg-pro-meta">' +
          (rating > 0 ? '<span class="pg-pro-rate" aria-label="Calificación ' + rating.toFixed(1) + ' de 5">' + rating.toFixed(1) + '</span>' : '') +
          (b.total_cuts > 0 ? '<span>' + Number(b.total_cuts).toLocaleString('es-CO') + ' cortes</span>' : '') +
          (showSede && b.sede_label ? '<span>Sede ' + esc(b.sede_label) + '</span>' : '') +
        '</div>' +
        (b.bio ? '<p>' + esc(b.bio) + '</p>' : '') +
        '<a class="in-more" href="/reservar/?barbero=' + b.id + '">Reservar con ' + esc(first) + '</a>' +
      '</div></article>';
  }
  function initTeam() {
    var grid = $('pg-team'), bar = $('pg-team-chips');
    if (!grid) return;
    var all = [], current = 'todas', multi = false;
    function paint() {
      var list = all.filter(function (b) { return current === 'todas' || b.sede === current; });
      grid.classList.toggle('is-many', list.length > 3);
      grid.innerHTML = list.map(function (b) { return proCard(b, multi && current === 'todas'); }).join('');
      reveal(grid);
    }
    function load() {
      grid.innerHTML = '<div class="in-spin" role="status" aria-label="Cargando el equipo"></div>';
      getJSON('/api/barbers/').then(function (list) {
        all = Array.isArray(list) ? list : [];
        if (!all.length) { grid.innerHTML = '<p class="pg-note">No hay profesionales disponibles en este momento.</p>'; return; }
        var sedes = [];
        all.forEach(function (b) {
          if (b.sede && !sedes.some(function (s) { return s.key === b.sede; })) sedes.push({ key: b.sede, label: b.sede_label || b.sede });
        });
        multi = sedes.length > 1;
        if (bar && multi) {
          bar.hidden = false;
          chips(bar, [{ key: 'todas', label: 'Todas las sedes', n: all.length }].concat(sedes.map(function (s) {
            s.n = all.filter(function (b) { return b.sede === s.key; }).length; return s;
          })), current, function (key) { current = key; paint(); });
        }
        paint();
      }).catch(function () {
        failNote(grid, 'No pudimos cargar el equipo.');
        grid.querySelector('[data-retry]').onclick = load;
      });
    }
    load();
  }

  // ─── Galería ────────────────────────────────────────────────────
  function initGallery() {
    var grid = $('pg-gal'), bar = $('pg-gal-chips'), empty = $('pg-gal-empty'), lb = $('pg-lb');
    if (!grid) return;
    var all = [], shown = [], current = 'todos', index = 0, opener = null;
    var el = { img: $('pg-lb-img'), pos: $('pg-lb-pos'), title: $('pg-lb-title'), who: $('pg-lb-who'),
               prev: $('pg-lb-prev'), next: $('pg-lb-next'), close: $('pg-lb-close'), stage: $('pg-lb-stage') };

    function paint() {
      shown = all.filter(function (g) { return current === 'todos' || String(g.barber) === current; });
      grid.innerHTML = shown.map(function (g, i) {
        var alt = g.title || (g.barber_name ? 'Trabajo de ' + g.barber_name : 'Trabajo de Área 30');
        return '<button type="button" class="pg-shot" data-i="' + i + '" data-reveal aria-label="Ampliar: ' + esc(alt) + '">' +
          '<img src="' + esc(g.image) + '" alt="' + esc(alt) + '" loading="lazy">' +
          (g.title || g.barber_name ? '<span>' + esc(g.title || '') +
            (g.barber_name ? '<small>' + esc(g.barber_name) + '</small>' : '') + '</span>' : '') + '</button>';
      }).join('');
      reveal(grid);
    }
    function show(i) {
      index = (i + shown.length) % shown.length;
      var g = shown[index];
      el.img.src = g.image;
      el.img.alt = g.title || (g.barber_name ? 'Trabajo de ' + g.barber_name : 'Trabajo de Área 30');
      el.pos.textContent = (index + 1) + ' / ' + shown.length;
      el.title.textContent = g.title || '';
      el.who.textContent = g.barber_name || '';
      var one = shown.length < 2;
      el.prev.disabled = one; el.next.disabled = one;
      // La siguiente se precarga para que pasar de foto sea inmediato.
      if (!one) { var pre = new Image(); pre.src = shown[(index + 1) % shown.length].image; }
    }
    function open(i, from) {
      opener = from || null;
      lb.hidden = false;
      document.body.classList.add('pg-lb-open');
      show(i);
      el.close.focus();
    }
    function close() {
      if (lb.hidden) return;
      lb.hidden = true;
      document.body.classList.remove('pg-lb-open');
      el.img.removeAttribute('src');
      if (opener && document.contains(opener)) opener.focus();
    }

    grid.addEventListener('click', function (e) {
      var b = e.target.closest('[data-i]');
      if (b) open(Number(b.dataset.i), b);
    });
    if (lb) {
      el.close.addEventListener('click', close);
      el.prev.addEventListener('click', function () { show(index - 1); });
      el.next.addEventListener('click', function () { show(index + 1); });
      lb.addEventListener('click', function (e) { if (e.target === lb || e.target === el.stage) close(); });
      document.addEventListener('keydown', function (e) {
        if (lb.hidden) return;
        if (e.key === 'Escape') close();
        else if (e.key === 'ArrowLeft') show(index - 1);
        else if (e.key === 'ArrowRight') show(index + 1);
        else if (e.key === 'Tab') {
          // El foco no sale del visor mientras está abierto.
          var f = [el.close, el.prev, el.next].filter(function (x) { return !x.disabled; });
          var pos = f.indexOf(document.activeElement);
          e.preventDefault();
          f[(pos + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus();
        }
      });
      // Deslizar en celular
      var x0 = null;
      el.stage.addEventListener('touchstart', function (e) { x0 = e.touches[0].clientX; }, { passive: true });
      el.stage.addEventListener('touchend', function (e) {
        if (x0 == null) return;
        var dx = e.changedTouches[0].clientX - x0; x0 = null;
        if (Math.abs(dx) > 48 && shown.length > 1) show(index + (dx < 0 ? 1 : -1));
      });
    }

    function load() {
      grid.innerHTML = '<div class="in-spin" role="status" aria-label="Cargando fotos"></div>';
      getJSON('/api/gallery/').then(function (items) {
        all = Array.isArray(items) ? items : [];
        grid.innerHTML = '';
        if (!all.length) { if (empty) empty.hidden = false; return; }
        var who = [];
        all.forEach(function (g) {
          if (g.barber && g.barber_name && !who.some(function (w) { return w.key === String(g.barber); })) {
            who.push({ key: String(g.barber), label: g.barber_name });
          }
        });
        if (bar && who.length > 1) {
          bar.hidden = false;
          chips(bar, [{ key: 'todos', label: 'Todos', n: all.length }].concat(who.map(function (w) {
            w.n = all.filter(function (g) { return String(g.barber) === w.key; }).length; return w;
          })), current, function (key) { current = key; paint(); });
        }
        paint();
      }).catch(function () {
        failNote(grid, 'No pudimos cargar las fotos.');
        grid.querySelector('[data-retry]').onclick = load;
      });
    }
    load();
  }

  initServices();
  initTeam();
  initGallery();
})();
