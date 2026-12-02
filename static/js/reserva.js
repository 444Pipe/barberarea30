/* ═══════════════════════════════════════════════════════════════════
   Página de reserva de Área 30 — /reservar/ (nov-2026)

   Reemplaza el asistente de 4 pasos de /booking/. Todo en una pantalla,
   guiada en tres pasos que se abren solos:
     1 Servicio → 2 Día y hora (con quién —opcional, "El primero libre"—,
     día —ya viene el primero con cupo— y hora) → 3 Nombre y WhatsApp.
   El paso que aún no toca queda plegado; al resolver uno la página baja al
   siguiente. Los días sin cupo se marcan "Lleno" (consulta en segundo plano).

   - SEDES (Restrepo / Cumaral): cuando hay barberos activos en más de una,
     arriba aparece "¿En qué sede te atendemos?" y el paso 1 espera esa
     respuesta. Barberos, horas y "El primero libre" son solo de esa sede.
     Con una sola sede en uso no se muestra nada. ?sede=cumaral llega elegida.
   - ?servicio=<id|slug> y ?barbero=<id|nombre> llegan ya elegidos (enlace
     directo de Google / Instagram). El #ancla de los enlaces viejos
     (/booking/#gold-exclusive) también elige el servicio.
   - Recuerda al cliente SOLO en su propio navegador (localStorage) para
     ofrecerle "¿Lo de siempre?".
   - Reserva por el mismo POST /api/bookings/ de siempre: el servidor
     vuelve a validar todo y, con barber_id "any", asigna el barbero.
   ═══════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  var root = document.getElementById('rsv');
  if (!root) return;

  var WHATSAPP = '573112651032';
  var STORE_KEY = 'a30.cliente';
  var DAYS_AHEAD = 14;
  var DOW = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];
  var MON = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

  function $(id) { return document.getElementById(id); }
  var el = {
    layout: $('rsv-layout'),
    sede: $('rsv-sede'), sedeBox: $('rsv-sede-box'),
    again: $('rsv-again'), againName: $('rsv-again-name'), againWhat: $('rsv-again-what'),
    svcBox: $('rsv-svc-box'), days: $('rsv-days'), slots: $('rsv-slots'), timeNote: $('rsv-time-note'),
    barbers: $('rsv-barbers'), barbersHint: $('rsv-barbers-hint'), data: $('rsv-blk-data'),
    name: $('rsv-name'), phone: $('rsv-phone'), more: $('rsv-more'), extra: $('rsv-extra'),
    email: $('rsv-email'), notes: $('rsv-notes'), optin: $('rsv-optin'), forget: $('rsv-forget'),
    err: $('rsv-err'), sumWhat: $('rsv-sum-what'), sumPrice: $('rsv-sum-price'), book: $('rsv-book'),
    sSvc: $('rsv-s-svc'), sDay: $('rsv-s-day'), sTime: $('rsv-s-time'), sBarber: $('rsv-s-barber'), sPrice: $('rsv-s-price'),
    done: $('rsv-done'), prog: $('rsv-prog'), vWhen: $('rsv-v-when'), vData: $('rsv-v-data'),
    aside: document.querySelector('.rsv-aside')
  };

  var S = {
    services: [], barbers: [], closedDays: {},
    sedes: [], sede: null, sedeOpen: true,   // sede elegida (slug); null con varias = falta elegir
    svc: null, svcOpen: true,
    day: null, dayByUser: false, seeking: false,
    time: null, barber: 'any',
    avail: {},            // "svcId|fecha" → { status, times: {hora: [ids libres]}, listed: [horas] }
    sending: false, againDismissed: false
  };

  // ─── Utilidades ───────────────────────────────────────────────
  function pad(n) { return String(n).padStart(2, '0'); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function bogotaNow() { return new Date(new Date().toLocaleString('en-US', { timeZone: 'America/Bogota' })); }
  function ymd(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function parseYmd(s) { var p = s.split('-').map(Number); return new Date(p[0], p[1] - 1, p[2]); }
  function money(n) { return '$' + Math.round(Number(n)).toLocaleString('es-CO'); }
  function hm(t) { var p = t.split(':').map(Number); return { h: p[0], m: p[1] }; }
  function hourLabel(t) { var x = hm(t); return (x.h % 12 || 12) + ':' + pad(x.m) + (x.h >= 12 ? ' p. m.' : ' a. m.'); }
  function hourShort(t) { var x = hm(t); return (x.h % 12 || 12) + ':' + pad(x.m); }
  function firstName(n) { return String(n || '').trim().split(/\s+/)[0] || ''; }
  // Slug del asistente viejo (enlaces /booking/#gold-exclusive) y uno limpio sin tildes
  function legacySlug(s) { return String(s).toLowerCase().replace(/[\s\W-]+/g, '-'); }
  function niceSlug(s) {
    return String(s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
      .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  }
  // Color del servicio según su nombre: Silver = plata, Gold = oro, Diamond = diamante.
  // Los demás (cejas, barba…) quedan neutros. Mismo criterio que inicio.js y /services/.
  function tierClass(name) {
    var n = String(name).toLowerCase();
    if (n.indexOf('diamond') !== -1 || n.indexOf('diamante') !== -1) return ' is-diamond';
    if (n.indexOf('silver') !== -1 || n.indexOf('plata') !== -1) return ' is-silver';
    if (n.indexOf('gold') !== -1 || n.indexOf('oro') !== -1) return ' is-gold';
    return '';
  }
  function phoneDigits() { return el.phone.value.replace(/\D/g, ''); }
  function calmo() { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; }
  function smooth() { return calmo() ? 'auto' : 'smooth'; }

  // ─── Respuesta al toque ───────────────────────────────────────
  // Lo recién elegido da un salto (.is-pop), el celular vibra apenas (Android) y,
  // si se eligió con el teclado, el foco vuelve a la opción (pintar la reemplaza).
  function picked(sel, e) {
    try { if (navigator.vibrate) navigator.vibrate(8); } catch (err) { /* sin vibración */ }
    var n = root.querySelector(sel);
    if (!n) return;
    var kb = !!(e && e.detail === 0);
    n.classList.add('is-pop');
    if (kb) n.focus({ preventScroll: true });
    // Si las horas de ese día ya estaban consultadas se vuelve a pintar enseguida
    // y la opción es un elemento nuevo: se le repite la marca.
    setTimeout(function () {
      var m = root.querySelector(sel);
      if (!m || m === n) return;
      m.classList.add('is-pop');
      if (kb) m.focus({ preventScroll: true });
    }, 0);
  }
  // Un dato del resumen que cambia entra con una animación corta (.is-new)
  function setVal(node, text) {
    if (node.textContent === text) return;
    node.textContent = text;
    node.classList.remove('is-new');
    if (!text || text === '—') return;
    void node.offsetWidth;
    node.classList.add('is-new');
  }
  // El precio cuenta desde el valor anterior hasta el nuevo
  function setPrice(node, value, empty) {
    cancelAnimationFrame(node._raf || 0);
    if (value == null) { node.textContent = empty; node._v = 0; return; }
    var from = node._v || 0, t0 = 0;
    node._v = value;
    if (from === value || calmo()) { node.textContent = money(value); return; }
    (function tick(now) {
      if (!t0) t0 = now;
      var k = Math.min(1, (now - t0) / 450), ease = 1 - Math.pow(1 - k, 3);
      node.textContent = money(from + (value - from) * ease);
      if (k < 1) node._raf = requestAnimationFrame(tick);
    })(performance.now());
  }

  function dayList() {
    var t = bogotaNow(); t.setHours(0, 0, 0, 0);
    var out = [];
    for (var i = 0; i < DAYS_AHEAD; i++) {
      var d = new Date(t); d.setDate(t.getDate() + i);
      var date = ymd(d);
      out.push({
        date: date,
        label: i === 0 ? 'Hoy' : i === 1 ? 'Mañana' : DOW[d.getDay()],
        num: d.getDate(),
        mon: MON[d.getMonth()],
        closed: !!S.closedDays[date]
      });
    }
    return out;
  }
  function dayIndex(date) {
    var l = dayList();
    for (var i = 0; i < l.length; i++) if (l[i].date === date) return i;
    return -1;
  }
  function dayShort(date) {
    var i = dayIndex(date), d = parseYmd(date);
    if (i === 0) return 'Hoy';
    if (i === 1) return 'Mañana';
    return DOW[d.getDay()] + ' ' + d.getDate() + ' ' + MON[d.getMonth()];
  }
  function dayLong(date) {
    var s = parseYmd(date).toLocaleDateString('es-CO', { weekday: 'long', day: 'numeric', month: 'long' });
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  // ─── Memoria del cliente (solo en su navegador) ───────────────
  function recall() { try { return JSON.parse(localStorage.getItem(STORE_KEY) || 'null'); } catch (e) { return null; } }
  function remember(rec) { try { localStorage.setItem(STORE_KEY, JSON.stringify(rec)); } catch (e) { /* modo privado */ } }
  function forget() { try { localStorage.removeItem(STORE_KEY); } catch (e) { /* nada */ } }

  // ─── Datos ────────────────────────────────────────────────────
  function getJSON(url) {
    return fetch(url, { headers: { Accept: 'application/json' } }).then(function (r) {
      if (!r.ok) throw new Error(url + ' ' + r.status);
      return r.json();
    });
  }
  function loadData() {
    return Promise.all([
      getJSON('/api/servicios-nativos/?sede=todas'),
      getJSON('/api/barberos-nativos/?sede=todas').catch(function () { return { barberos: [] }; }),
      getJSON('/api/blocked-dates/').catch(function () { return []; })
    ]).then(function (res) {
      S.services = (res[0].servicios || []).map(function (s) { s.price = Number(s.price); return s; });
      S.barbers = res[1].barberos || [];
      // Sedes con barberos activos. Con una sola queda elegida y no se pregunta.
      S.sedes = res[1].sedes || [];
      if (!multiSede()) S.sede = S.sedes.length ? S.sedes[0].slug : (res[1].sede_principal || 'restrepo');
      else if (S.sede && !sedeBySlug(S.sede)) S.sede = null;
      S.closedDays = {};
      (Array.isArray(res[2]) ? res[2] : []).forEach(function (b) {
        if (!b.start_time) S.closedDays[b.date] = true;   // con horario = día recortado, no cerrado
      });
    });
  }

  // ─── Sedes ────────────────────────────────────────────────────
  function multiSede() { return S.sedes.length > 1; }
  function needSede() { return multiSede() && !S.sede; }
  function sedeBySlug(slug) {
    for (var i = 0; i < S.sedes.length; i++) if (S.sedes[i].slug === slug) return S.sedes[i];
    return null;
  }
  // Un barbero atiende en su sede base y en las que tenga un traslado vigente
  // (`sedes`, lo manda el servidor): uno de Cumaral que va unos días a Restrepo
  // sale en las dos, y cada día solo tiene horas en la sede donde está.
  function inSede(b) {
    if (!S.sede) return true;
    if (b.sedes && b.sedes.length) return b.sedes.indexOf(S.sede) !== -1;
    return !b.sede || b.sede === S.sede;
  }
  // Cada sede tiene SU carta (Service.sede): en Cumaral no salen Silver, Gold,
  // Diamond ni dama, y en Restrepo no salen los de Cumaral. Además, un servicio
  // exclusivo de un barbero de OTRA sede no se ofrece en esta.
  function servicesForSede() {
    return S.services.filter(function (s) {
      if (S.sede && s.sede && s.sede !== S.sede) return false;
      if (!s.exclusive_barber_id) return true;
      // La sede del barbero exclusivo la dice el servidor (vale aunque él esté
      // inactivo): p. ej. los servicios de dama son solo de Restrepo.
      if (s.exclusive_sede) return !S.sede || s.exclusive_sede === S.sede;
      var b = barberById(s.exclusive_barber_id);
      return !b || inSede(b);
    });
  }

  function barbersFor(svc) {
    var list = S.barbers.filter(inSede);
    if (svc && svc.exclusive_barber_id) {
      return list.filter(function (b) { return b.id === svc.exclusive_barber_id; });
    }
    return list;
  }
  function barberById(id) {
    for (var i = 0; i < S.barbers.length; i++) if (S.barbers[i].id === id) return S.barbers[i];
    return null;
  }

  function availKey(svc, date) { return svc.id + '|' + date; }
  function loadDay(svc, date) {
    var key = availKey(svc, date);
    if (S.avail[key]) return S.avail[key].promise;
    var entry = { status: 'loading', times: {}, listed: [], away: {} };
    S.avail[key] = entry;
    if (S.closedDays[date]) {
      entry.status = 'ok';
      entry.promise = Promise.resolve(entry);
      return entry.promise;
    }
    var list = barbersFor(svc);
    entry.promise = Promise.allSettled(list.map(function (b) {
      return getJSON('/api/barbers/' + b.id + '/availability/?date=' + date + '&service_id=' + svc.id)
        .then(function (a) { return { b: b, a: a }; });
    })).then(function (results) {
      var anyOk = false, seen = {};
      results.forEach(function (res) {
        if (res.status !== 'fulfilled') return;
        anyOk = true;
        var b = res.value.b, a = res.value.a;
        // Ese día atiende en otra sede (traslado): aquí no tiene horas.
        if (a.away) entry.away[b.id] = a.away_sede_label || 'otra sede';
        if (a.day_off) return;
        (a.slots || []).forEach(function (slot) {
          if (!seen[slot.time]) { seen[slot.time] = true; entry.listed.push(slot.time); }
          if (slot.available) (entry.times[slot.time] = entry.times[slot.time] || []).push(b.id);
        });
      });
      entry.listed.sort();
      entry.status = (anyOk || !list.length) ? 'ok' : 'error';
      if (entry.status === 'error') delete S.avail[key];   // se puede reintentar
      return entry;
    });
    return entry.promise;
  }

  function isPast(date, t) {
    var now = bogotaNow();
    if (date !== ymd(now)) return false;
    var x = hm(t);
    return x.h * 60 + x.m <= now.getHours() * 60 + now.getMinutes();
  }
  function slotFree(entry, date, t) {
    if (isPast(date, t)) return false;
    var ids = entry.times[t] || [];
    return S.barber === 'any' ? ids.length > 0 : ids.indexOf(S.barber) !== -1;
  }
  function hasFree(entry, date) {
    for (var i = 0; i < entry.listed.length; i++) if (slotFree(entry, date, entry.listed[i])) return true;
    return false;
  }
  function currentEntry() { return S.svc && S.day ? S.avail[availKey(S.svc, S.day)] : null; }

  // El día viene marcado en el primero con cupo: se busca desde `from`.
  var seekToken = 0;
  function seekFirstFreeDay(from) {
    var token = ++seekToken, svc = S.svc, days = dayList();
    S.seeking = true; S.time = null; S.dayByUser = false;
    render();
    var i = Math.max(0, from || 0);
    function next() {
      if (token !== seekToken || S.svc !== svc) return;
      while (i < days.length && days[i].closed) i++;
      if (i >= days.length) {
        S.seeking = false; S.day = days[Math.max(0, from || 0)].date; render(); return;
      }
      var date = days[i].date;
      loadDay(svc, date).then(function (entry) {
        if (token !== seekToken || S.svc !== svc) return;
        if (entry.status === 'ok' && hasFree(entry, date)) {
          S.seeking = false; S.day = date; render(); scrollDayIntoView(); return;
        }
        i++; next();
      });
    }
    next();
  }
  function scrollDayIntoView() {
    var chip = el.days.querySelector('[aria-pressed="true"]');
    if (chip && el.days.scrollWidth > el.days.clientWidth) {
      el.days.scrollLeft = Math.max(0, chip.offsetLeft - el.days.offsetLeft - 12);
    }
  }

  // ─── Pintar ───────────────────────────────────────────────────
  // Tema por sede (static/css/tema_sede.css): Restrepo = elegante (el estilo base),
  // Cumaral = urbano. Solo se marca <html data-sede>; el CSS hace el resto con un fundido.
  var ESTILO = { restrepo: 'Estilo clásico', cumaral: 'Estilo urbano' };
  var TONO = { restrepo: '#06120e', cumaral: '#0b0b0d' };
  function applyTheme() {
    var root = document.documentElement, sede = S.sede || '';
    if (root.dataset.sede === sede) return;
    root.dataset.sede = sede;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', TONO[sede] || TONO.restrepo);
  }

  function render() {
    applyTheme();
    renderSede(); renderAgain(); renderServices(); renderDays(); renderSlots(); renderBarbers(); renderSummary();
  }

  // Cada sede tiene su propio logo (lo manda el servidor en `sedes[].logo`).
  function sedeLogo(s) {
    return s.logo ? '<img class="rsv-sede-logo" data-sede-logo="' + esc(s.slug) + '" src="' + esc(s.logo) +
      '" alt="" width="64" height="64" loading="lazy" decoding="async">' : '';
  }

  function renderSede() {
    if (!el.sede) return;
    el.sede.hidden = !multiSede();
    if (!multiSede()) return;
    var cur = S.sede ? sedeBySlug(S.sede) : null;
    if (cur && !S.sedeOpen) {
      el.sedeBox.innerHTML =
        '<div class="rsv-picked"><div class="rsv-picked-main">' + sedeLogo(cur) + '<div><b>Sede ' + esc(cur.nombre) + '</b>' +
        (cur.direccion ? '<small>' + esc(cur.direccion) + '</small>' : '') + '</div></div>' +
        '<button type="button" class="rsv-link" data-act="sede-change">Cambiar</button></div>';
      return;
    }
    el.sedeBox.innerHTML = '<div class="rsv-sedes" role="group" aria-label="Sedes">' + S.sedes.map(function (s) {
      return '<button type="button" class="rsv-sede-opt" data-sede="' + esc(s.slug) + '" aria-pressed="' +
        (S.sede === s.slug) + '">' + sedeLogo(s) + '<span class="rsv-sede-txt"><b>' + esc(s.nombre) + '</b><small>' +
        esc(s.direccion || 'Meta') + '</small>' + (ESTILO[s.slug] ? '<i>' + ESTILO[s.slug] + '</i>' : '') + '</span></button>';
    }).join('') + '</div>';
  }

  function againService(r) {
    if (!r || !r.svcId || S.againDismissed || S.svc || needSede()) return null;
    var list = servicesForSede();
    for (var i = 0; i < list.length; i++) {
      var s = list[i];
      if (s.id === r.svcId && !s.requires_consultation) return s;
    }
    return null;
  }
  function renderAgain() {
    var r = recall(), svc = againService(r);
    el.again.hidden = !svc;
    if (!svc) return;
    var b = r.barberId !== 'any' ? barberById(r.barberId) : null;
    if (b && !inSede(b)) b = null;
    el.againName.textContent = firstName(r.name);
    el.againWhat.textContent = svc.name + (b ? ' con ' + b.nombre : '');
  }

  function renderServices() {
    if (!S.services.length) return;
    if (S.svc && !S.svcOpen) {
      el.svcBox.innerHTML =
        '<div class="rsv-picked' + tierClass(S.svc.name) + '"><div><b>' + esc(S.svc.name) + '</b><small>' + money(S.svc.price) +
        ' · ' + S.svc.duration_minutes + ' min</small></div>' +
        '<button type="button" class="rsv-link" data-act="svc-change">Cambiar</button></div>';
      return;
    }
    var anyConsult = false;
    var cards = servicesForSede().map(function (s) {
      var c = !!s.requires_consultation; if (c) anyConsult = true;
      return '<button type="button" class="rsv-svc' + (c ? ' is-consult' : tierClass(s.name)) + '" data-svc="' + s.id +
        '" aria-pressed="' + !!(S.svc && S.svc.id === s.id) + '"><span class="rsv-svc-main"><b>' + esc(s.name) +
        '</b><small>' + (c ? 'A consulta' : s.duration_minutes + ' min') + '</small></span><span class="rsv-svc-price">' +
        (c ? 'WhatsApp' : money(s.price)) + '</span></button>';
    }).join('');
    el.svcBox.innerHTML = '<div class="rsv-svcs" role="group" aria-label="Servicios">' + cards + '</div>' +
      (anyConsult ? '<p class="rsv-hint">Los servicios a consulta se agendan por WhatsApp.</p>' : '');
  }

  function renderDays() {
    el.days.innerHTML = dayList().map(function (d) {
      // Día ya consultado y sin cupo (para el barbero elegido): se ve apagado y dice "Lleno".
      // Se puede tocar igual: muestra el aviso con el enlace al siguiente día libre.
      var entry = S.svc ? S.avail[availKey(S.svc, d.date)] : null;
      var known = !d.closed && !!entry && entry.status === 'ok', nFree = 0;
      if (known) entry.listed.forEach(function (t) { if (slotFree(entry, d.date, t)) nFree++; });
      var full = known && nFree === 0;
      // Quedan de 1 a 3 horas libres: se avisa "Últimas" para que no lo dejen para después.
      var few = known && nFree > 0 && nFree <= 3;
      return '<button type="button" class="rsv-chip rsv-day' + (full ? ' is-full' : few ? ' is-few' : '') + '" data-day="' + d.date +
        '" aria-pressed="' + (S.day === d.date && !S.seeking) + '"' + (d.closed ? ' disabled' : '') +
        (full || few ? ' aria-label="' + d.label + ' ' + d.num + ' ' + d.mon + (full ? ', sin cupo"' : ', últimas horas libres"') : '') +
        '><span class="rsv-d-w">' + d.label + '</span><span class="rsv-d-n">' + d.num + '</span><span class="rsv-d-m">' +
        (d.closed ? 'Cerrado' : full ? 'Lleno' : few ? 'Últimas' : d.mon) + '</span></button>';
    }).join('');
    syncRow(el.days);
  }

  var lastSlotsKey = '';
  function loadingHtml(text) {
    return '<p class="rsv-loading"><span class="rsv-spin" aria-hidden="true"></span>' + text + '</p>';
  }
  function renderSlots() {
    el.timeNote.textContent = '';
    if (!S.svc) {
      el.slots.innerHTML = '<p class="rsv-empty">Elige un servicio para ver las horas libres.</p>';
      return;
    }
    if (S.seeking || !S.day) { el.slots.innerHTML = loadingHtml('Buscando el primer día con horas libres…'); return; }
    var entry = currentEntry();
    if (!entry || entry.status === 'loading') { el.slots.innerHTML = loadingHtml('Consultando las horas…'); return; }
    var times = entry.listed.filter(function (t) { return !isPast(S.day, t); });
    var free = times.filter(function (t) { return slotFree(entry, S.day, t); });
    if (!free.length) {
      var b = S.barber !== 'any' ? barberById(S.barber) : null;
      var who = b ? ' con ' + esc(b.nombre) : '';
      el.slots.innerHTML = '<p class="rsv-empty">' +
        (S.closedDays[S.day] ? 'Este día el club está cerrado.' : 'No quedan horas libres' + who + ' este día.') +
        ' <button type="button" class="rsv-link" data-act="next-day">Ver el siguiente día con cupo</button></p>';
      return;
    }
    var groups = [
      ['Mañana', function (t) { return hm(t).h < 12; }],
      ['Tarde', function (t) { var h = hm(t).h; return h >= 12 && h < 18; }],
      ['Noche', function (t) { return hm(t).h >= 18; }]
    ];
    var html = '', n = 0;
    groups.forEach(function (g) {
      var ts = times.filter(g[1]);
      if (!ts.length) return;
      html += '<p class="rsv-group" style="--i:' + (n++) + '">' + g[0] + '</p>';
      ts.forEach(function (t) {
        var ok = slotFree(entry, S.day, t);
        html += '<button type="button" class="rsv-slot" style="--i:' + (n++) + '" data-time="' + t + '" aria-pressed="' +
          (S.time === t) + '" aria-label="' + hourLabel(t) + (ok ? '' : ', ocupada') + '"' + (ok ? '' : ' disabled') + '>' +
          hourShort(t) + '</button>';
      });
    });
    // Las horas entran en cascada solo cuando cambia la lista (otro día, servicio
    // o barbero), no cada vez que se vuelve a pintar al elegir una hora.
    var listKey = S.svc.id + '|' + S.day + '|' + S.barber;
    el.slots.classList.toggle('is-fresh', listKey !== lastSlotsKey);
    lastSlotsKey = listKey;
    el.slots.innerHTML = html;
    if (free.length < times.length) el.timeNote.textContent = 'Tachadas: ya ocupadas';
  }

  function renderBarbers() {
    var list = barbersFor(S.svc), entry = currentEntry();
    var freeAt = (S.time && entry && entry.times[S.time]) || null;
    // Quién tiene al menos una hora libre este día (descanso, bloqueo u
    // "horario a elección" sin franja → no aparece en ninguna hora).
    var dayFree = null;
    if (entry && entry.status === 'ok' && !S.seeking) {
      dayFree = {};
      Object.keys(entry.times).forEach(function (t) {
        if (isPast(S.day, t)) return;
        entry.times[t].forEach(function (id) { dayFree[id] = true; });
      });
    }
    var html = '<button type="button" class="rsv-chip rsv-barber" data-barber="any" aria-pressed="' +
      (S.barber === 'any') + '"><span class="rsv-ava" aria-hidden="true">★</span><span>El primero libre' +
      '<small>Te asignamos uno</small></span></button>';
    list.forEach(function (b) {
      var busy = !!(freeAt && freeAt.indexOf(b.id) === -1);
      var off = !busy && !!(dayFree && !dayFree[b.id]);
      // Textos cortos: en celular cada barbero es una tarjeta angosta.
      var fuera = off && entry.away && entry.away[b.id];
      var note = busy ? 'Ocupado a esa hora' : (fuera ? 'En ' + fuera + ' ese día' : (off ? 'Sin cupo este día' : ''));
      var ava = b.avatar ? '<img src="' + esc(b.avatar) + '" alt="" loading="lazy">' : esc(String(b.nombre || '?').charAt(0));
      html += '<button type="button" class="rsv-chip rsv-barber' + (off ? ' is-off' : '') + '" data-barber="' + b.id +
        '" aria-pressed="' + (S.barber === b.id) + '"' + (busy ? ' disabled' : '') + '><span class="rsv-ava" aria-hidden="true">' + ava +
        '</span><span>' + esc(b.nombre) + (note ? '<small>' + note + '</small>' : '') + '</span></button>';
    });
    el.barbers.innerHTML = html;
    // Si cambió el barbero elegido (enlace directo, "lo de siempre"), su tarjeta queda a la vista.
    if (S.barber !== shownBarber) { shownBarber = S.barber; showPicked(el.barbers); }
    syncRow(el.barbers);
    // Aviso de celular: cuántos hay y que la fila se desliza. Se va al primer deslizamiento.
    if (el.barbersHint) {
      var more = el.barbers.scrollWidth > el.barbers.clientWidth + 8;
      el.barbersHint.hidden = !more || swiped;
      if (more) el.barbersHint.textContent = 'Desliza para ver los ' + list.length + ' barberos';
    }
  }

  // ─── Filas deslizables (barberos y días en celular) ───────────
  // Marca de qué lado queda contenido por ver (el CSS difumina ese borde).
  var swiped = false, shownBarber = 'any';
  function syncRow(row) {
    if (!row) return;
    var max = row.scrollWidth - row.clientWidth;
    row.classList.toggle('can-left', row.scrollLeft > 6);
    row.classList.toggle('can-right', max > 6 && row.scrollLeft < max - 6);
  }
  // Deja a la vista la opción elegida sin mover la página (solo la fila).
  function showPicked(row) {
    var chip = row && row.querySelector('[aria-pressed="true"]');
    if (!chip || row.scrollWidth <= row.clientWidth) return;
    var left = chip.offsetLeft - row.offsetLeft, right = left + chip.offsetWidth;
    if (left < row.scrollLeft + 24 || right > row.scrollLeft + row.clientWidth - 24) {
      row.scrollTo({ left: Math.max(0, left - (row.clientWidth - chip.offsetWidth) / 2), behavior: smooth() });
    }
  }
  [el.barbers, el.days].forEach(function (row) {
    if (!row) return;
    row.addEventListener('scroll', function () {
      syncRow(row);
      if (row === el.barbers && row.scrollLeft > 12 && !swiped) {
        swiped = true;
        if (el.barbersHint) el.barbersHint.hidden = true;
      }
    }, { passive: true });
  });
  window.addEventListener('resize', function () { syncRow(el.barbers); syncRow(el.days); });

  function missing() {
    if (needSede()) return ['sede', 'Elige la sede'];
    if (!S.svc) return ['svc', 'Elige un servicio'];
    if (S.seeking || !S.day) return ['day', 'Buscando horas…'];
    if (!S.time) return ['time', 'Elige la hora'];
    if (!el.name.value.trim()) return ['name', 'Escribe tu nombre'];
    if (phoneDigits().length < 7) return ['phone', 'Escribe tu WhatsApp'];
    var em = el.email.value.trim();
    if (em && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(em)) return ['email', 'Revisa el correo'];
    return null;
  }
  function renderSummary() {
    var dayTxt = S.svc && S.day && !S.seeking ? dayShort(S.day) : '';
    var b = S.barber !== 'any' ? barberById(S.barber) : null;
    // Barra del celular: una línea
    var parts = [];
    if (S.svc) parts.push(S.svc.name);
    if (dayTxt) parts.push(dayTxt);
    if (S.time) parts.push(hourLabel(S.time));
    setVal(el.sumWhat, parts.length ? parts.join(' · ') : (needSede() ? 'Elige la sede' : 'Elige servicio y hora'));
    setPrice(el.sumPrice, S.svc ? S.svc.price : null, '');
    // Tarjeta del computador: el detalle
    setVal(el.sSvc, S.svc ? S.svc.name : '—');
    setVal(el.sDay, dayTxt || '—');
    setVal(el.sTime, S.time ? hourLabel(S.time) : '—');
    setVal(el.sBarber, b ? b.nombre : 'El primero libre');
    setPrice(el.sPrice, S.svc ? S.svc.price : null, '—');
    var m = missing();
    el.book.textContent = S.sending ? 'Reservando…' : (m ? m[1] : 'Reservar');
    el.book.classList.toggle('is-pending', !!m && !S.sending);
    // Con todo listo el botón llama la atención una sola vez
    var ready = !m && !S.sending;
    if (ready && !wasReady) { void el.book.offsetWidth; el.book.classList.add('is-ready'); }
    if (!ready) el.book.classList.remove('is-ready');
    wasReady = ready;
    // Visto junto a nombre y WhatsApp cuando ya sirven
    el.name.parentNode.classList.toggle('is-ok', el.name.value.trim().length >= 2);
    el.phone.parentNode.classList.toggle('is-ok', phoneDigits().length >= 7);
    // Los tres pasos: el que toca se abre, el resuelto muestra su resumen y el
    // que aún no toca queda plegado. El indicador de arriba refleja lo mismo.
    var doneSvc = !!S.svc;
    var doneWhen = !!(S.svc && S.day && !S.seeking && S.time);
    var doneData = doneWhen && !!el.name.value.trim() && phoneDigits().length >= 7;
    // Con varias sedes, el paso 1 espera a que se elija una (queda plegado).
    var waitSede = needSede();
    var active = waitSede ? '' : !doneSvc ? 'svc' : !doneWhen ? 'when' : !doneData ? 'data' : '';
    setStep('svc', doneSvc, waitSede, active);
    setStep('when', doneWhen, !doneSvc, active);
    setStep('data', doneData, !doneWhen, active);
    setVal(el.vWhen, doneWhen ? dayTxt + ' · ' + hourLabel(S.time) + (b ? ' · ' + b.nombre : '') : '');
    el.vData.textContent = doneData ? firstName(el.name.value) : '';
    // Celular: la línea de la barra de abajo avanza con los pasos resueltos
    if (el.aside) el.aside.style.setProperty('--rsv-prog', Math.round(((doneSvc ? 1 : 0) + (doneWhen ? 1 : 0) + (doneData ? 1 : 0)) / 3 * 100) + '%');
  }
  var wasReady = false;
  function setStep(key, done, locked, active) {
    var sec = $('rsv-blk-' + key), body = sec.querySelector('.rsv-body');
    sec.classList.toggle('is-done', done);
    sec.classList.toggle('is-locked', locked);
    sec.classList.toggle('is-active', key === active);
    if (body) body.inert = locked;                 // plegado: fuera del teclado y del lector de pantalla
    var li = el.prog && el.prog.querySelector('[data-step="' + key + '"]');
    if (li) {
      li.classList.toggle('is-done', done);
      li.classList.toggle('is-active', key === active);
      if (key === active) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
    }
  }
  function goToStep(key) {
    var sec = $('rsv-blk-' + key);
    if (sec) sec.scrollIntoView({ behavior: smooth(), block: 'start' });
  }

  // Tras elegir servicio se consultan en segundo plano los primeros días, uno a
  // la vez, para marcar "Lleno" los que no tienen cupo antes de que los toquen.
  var PREFETCH_DAYS = 10, prefetchToken = 0;
  function prefetchDays() {
    var token = ++prefetchToken, svc = S.svc, days = dayList().slice(0, PREFETCH_DAYS), i = 0;
    (function next() {
      if (token !== prefetchToken || S.svc !== svc || i >= days.length) return;
      var d = days[i++];
      if (d.closed) { next(); return; }
      loadDay(svc, d.date).then(function () {
        if (token !== prefetchToken || S.svc !== svc) return;
        renderDays();
        next();
      });
    })();
  }

  function showErr(msg) { el.err.textContent = msg; el.err.hidden = false; el.err.scrollIntoView({ behavior: smooth(), block: 'center' }); }
  function hideErr() { el.err.hidden = true; el.err.textContent = ''; }

  // ─── Acciones ─────────────────────────────────────────────────
  function openWhatsApp(text) {
    window.open('https://wa.me/' + WHATSAPP + '?text=' + encodeURIComponent(text), '_blank', 'noopener');
  }

  // Cambiar de sede cambia barberos y horas: se empieza de nuevo desde el servicio.
  function selectSede(slug, fromUser) {
    if (!sedeBySlug(slug)) return;
    var changed = S.sede !== slug;
    S.sede = slug; S.sedeOpen = false;
    if (changed) {
      seekToken++; prefetchToken++;
      S.avail = {}; S.barber = 'any'; S.time = null; S.day = null; S.dayByUser = false; S.seeking = false;
      var svc = S.svc;
      S.svc = null; S.svcOpen = true;
      hideErr();
      // Si el servicio que ya estaba elegido también se ofrece en esta sede, se conserva.
      if (svc && servicesForSede().indexOf(svc) !== -1) { selectService(svc); return; }
    }
    render();
    if (fromUser && !S.svc) goToStep('svc');
  }

  function selectService(svc, fromUser) {
    if (svc.requires_consultation) {
      openWhatsApp('Hola Área 30 👋\n\nQuiero agendar el servicio *' + svc.name +
        '* (a consulta). ¿Me podrían indicar disponibilidad, precio y condiciones?\n\n¡Gracias!');
      return;
    }
    var changed = !S.svc || S.svc.id !== svc.id;
    S.svc = svc; S.svcOpen = false; S.againDismissed = true;
    if (S.barber !== 'any' && !barbersFor(svc).some(function (b) { return b.id === S.barber; })) S.barber = 'any';
    if (changed) S.time = null;
    if (S.day && S.dayByUser) {
      loadDay(svc, S.day).then(render);
      render();
    } else if (changed || !S.day) {
      seekFirstFreeDay(0);
    } else {
      render();
    }
    prefetchDays();
    // Elegido a mano: la página baja sola al paso que se acaba de abrir.
    if (fromUser) goToStep('when');
  }

  function selectDay(date) {
    seekToken++; S.seeking = false;
    S.day = date; S.dayByUser = true; S.time = null;
    if (S.svc) loadDay(S.svc, date).then(render);
    render();
  }

  function selectBarber(v) {
    S.barber = v === 'any' ? 'any' : Number(v);
    var entry = currentEntry();
    if (S.time && entry && !slotFree(entry, S.day, S.time)) S.time = null;
    // Si ese barbero no tiene cupo este día, saltar al siguiente día en que sí.
    if (S.svc && S.day && !S.seeking && entry && entry.status === 'ok' && !hasFree(entry, S.day) && !S.dayByUser) {
      seekFirstFreeDay(Math.max(0, dayIndex(S.day)));
      return;
    }
    render();
  }

  function selectTime(t) {
    S.time = t;
    hideErr();
    render();
    // Se abre el paso de los datos: si faltan, la página baja hasta ahí.
    if (!el.name.value.trim() || phoneDigits().length < 7) goToStep('data');
  }

  function focusMissing(key) {
    var map = { sede: el.sede, svc: el.svcBox, day: el.days, time: el.slots, name: el.name, phone: el.phone, email: el.email };
    var target = map[key];
    if (!target) return;
    if (key === 'email') { el.extra.hidden = false; el.more.setAttribute('aria-expanded', 'true'); }
    target.scrollIntoView({ behavior: smooth(), block: 'center' });
    if (target.tagName === 'INPUT') {
      target.classList.add('is-bad');
      target.focus({ preventScroll: true });
    }
  }

  function csrfToken() {
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }
  function firstError(data) {
    if (!data || typeof data !== 'object') return 'No se pudo reservar. Intenta de nuevo.';
    if (typeof data.error === 'string') return data.error;
    if (typeof data.detail === 'string') return data.detail;
    var errs = data.errors || data;
    for (var k in errs) {
      var v = errs[k];
      if (typeof v === 'string') return v;
      if (Array.isArray(v) && typeof v[0] === 'string') return v[0];
    }
    return 'No se pudo reservar. Intenta de nuevo.';
  }

  function submit() {
    var svc = S.svc, day = S.day, time = S.time;
    var payload = {
      client_name: el.name.value.trim(),
      client_phone: el.phone.value.trim(),
      client_email: el.email.value.trim(),
      notes: el.notes.value.trim(),
      service_id: svc.id,
      barber_id: S.barber === 'any' ? 'any' : S.barber,
      sede: S.sede || '',              // "El primero libre" reparte solo en esta sede
      date: day,
      time: time,
      privacy_accepted: true,          // tocar Reservar = aceptar (texto bajo el botón)
      marketing_opt_in: el.optin.checked
    };
    var headers = { 'Content-Type': 'application/json', Accept: 'application/json' };
    var token = csrfToken(); if (token) headers['X-CSRFToken'] = token;

    S.sending = true; el.book.disabled = true; hideErr(); renderSummary();
    fetch('/api/bookings/', { method: 'POST', headers: headers, body: JSON.stringify(payload) })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (data) { return { ok: r.ok, data: data }; });
      })
      .then(function (res) {
        if (res.ok && (res.data.ok || res.data.id)) {
          remember({
            name: payload.client_name, phone: payload.client_phone, email: payload.client_email,
            svcId: svc.id, barberId: S.barber, sede: res.data.sede || S.sede || ''
          });
          showDone(res.data, payload, svc, day, time);
          return;
        }
        showErr(firstError(res.data));
        // Lo más común: alguien tomó esa hora mientras tanto. Se refrescan las horas.
        delete S.avail[availKey(svc, day)];
        S.time = null;
        loadDay(svc, day).then(render);
        render();
      })
      .catch(function () { showErr('No hay conexión. Revisa tu internet e intenta de nuevo.'); })
      .then(function () { S.sending = false; el.book.disabled = false; renderSummary(); });
  }

  function showDone(data, p, svc, day, time) {
    var who = data.barber_name ? esc(data.barber_name) : '';
    var waText = 'Hola Área 30, tengo una cita de ' + svc.name + ' el ' + dayLong(day).toLowerCase() +
      ' a las ' + hourLabel(time) + (multiSede() && data.sede_nombre ? ' en la sede ' + data.sede_nombre : '') +
      ' a nombre de ' + p.client_name + '.';
    // "Agregar a mi calendario": Google Calendar con la cita ya escrita (hora de Bogotá)
    var x = hm(time), ini = parseYmd(day);
    ini.setHours(x.h, x.m, 0, 0);
    var fin = new Date(ini.getTime() + (Number(svc.duration_minutes) || 60) * 60000);
    var cf = function (d) { return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + 'T' + pad(d.getHours()) + pad(d.getMinutes()) + '00'; };
    var sedeInfo = sedeBySlug(data.sede || S.sede || '');
    var lugar = 'Área 30 Barber Club' + (sedeInfo ? ', ' + (sedeInfo.direccion || sedeInfo.nombre) : '');
    var calUrl = 'https://calendar.google.com/calendar/render?action=TEMPLATE' +
      '&text=' + encodeURIComponent('Área 30 Barber Club · ' + svc.name) +
      '&dates=' + cf(ini) + '/' + cf(fin) + '&ctz=America/Bogota' +
      '&details=' + encodeURIComponent(data.barber_name ? 'Te atiende: ' + data.barber_name : 'Cita en Área 30 Barber Club') +
      '&location=' + encodeURIComponent(lugar);
    el.done.innerHTML =
      '<div class="rsv-check" aria-hidden="true">✓</div>' +
      '<h2>¡Listo, ' + esc(firstName(p.client_name)) + '!</h2>' +
      '<p>Tu cita quedó agendada.</p>' +
      '<dl>' +
        '<div><dt>Servicio</dt><dd>' + esc(svc.name) + '</dd></div>' +
        '<div><dt>Día</dt><dd>' + esc(dayLong(day)) + '</dd></div>' +
        '<div><dt>Hora</dt><dd>' + hourLabel(time) + '</dd></div>' +
        (who ? '<div><dt>Te atiende</dt><dd>' + who + '</dd></div>' : '') +
        (multiSede() && data.sede_nombre ? '<div><dt>Sede</dt><dd>' + esc(data.sede_nombre) + '</dd></div>' : '') +
        '<div><dt>Precio</dt><dd>' + money(svc.price) + '</dd></div>' +
      '</dl>' +
      '<p>' + (p.client_email
        ? 'Te enviamos la confirmación a <b>' + esc(p.client_email) + '</b>.'
        : 'Si necesitas cambiarla o cancelarla, escríbenos por WhatsApp.') + '</p>' +
      '<div class="rsv-done-btns">' +
        '<a class="rsv-solid" href="/">Volver al inicio</a>' +
        '<a class="rsv-ghost" href="' + esc(calUrl) + '" target="_blank" rel="noopener">Agregar a mi calendario</a>' +
        '<a class="rsv-ghost" href="https://wa.me/' + WHATSAPP + '?text=' + encodeURIComponent(waText) +
        '" target="_blank" rel="noopener">Escribir por WhatsApp</a>' +
        '<button type="button" class="rsv-link" data-act="again">Hacer otra reserva</button>' +
      '</div>';
    el.layout.hidden = true;
    el.done.hidden = false;
    document.body.classList.add('rsv-is-done');
    window.scrollTo({ top: 0, behavior: smooth() });
  }

  function newBooking() {
    el.done.hidden = true; el.done.innerHTML = '';
    el.layout.hidden = false;
    document.body.classList.remove('rsv-is-done');
    S.svc = null; S.svcOpen = true; S.day = null; S.dayByUser = false; S.time = null;
    S.barber = 'any'; S.againDismissed = false; S.avail = {};
    el.notes.value = ''; el.optin.checked = false;
    hideErr(); prefill(); render();
    window.scrollTo({ top: 0, behavior: smooth() });
  }

  function prefill() {
    var r = recall();
    if (r && !el.name.value && !el.phone.value) {
      el.name.value = r.name || '';
      el.phone.value = r.phone || '';
      if (r.email) el.email.value = r.email;
    }
    el.forget.hidden = !r;
    if (r) el.forget.textContent = 'No soy ' + firstName(r.name);
  }

  // ─── Enlace directo: ?servicio=..&barbero=.. (o #slug viejo) ──
  function findService(v) {
    if (v == null || v === '') return null;
    v = String(v).toLowerCase();
    for (var i = 0; i < S.services.length; i++) {
      var s = S.services[i];
      if (String(s.id) === v || legacySlug(s.name) === v || niceSlug(s.name) === v) return s;
    }
    return null;
  }
  function applyUrl() {
    var params = new URLSearchParams(location.search);
    var hash = location.hash.length > 1 ? decodeURIComponent(location.hash.slice(1)) : '';
    // Sede: la del enlace (?sede=cumaral) o, si no viene, la de la última reserva
    // de este cliente en este navegador. El barbero del enlace manda sobre ambas.
    if (multiSede()) {
      var r = recall();
      var want = (params.get('sede') || '').toLowerCase() || (r && r.sede) || '';
      if (sedeBySlug(want)) { S.sede = want; S.sedeOpen = false; }
    }
    var barbero = params.get('barbero');
    if (barbero) {
      var v = barbero.toLowerCase();
      var b = S.barbers.filter(function (x) { return String(x.id) === v || niceSlug(x.nombre) === v; })[0];
      if (b) {
        S.barber = b.id;
        // La sede del enlace manda si él atiende ahí (base o traslado); si no, su sede base.
        if (multiSede() && !(S.sede && inSede(b)) && b.sede && sedeBySlug(b.sede)) { S.sede = b.sede; S.sedeOpen = false; }
      }
    }
    var svc = findService(params.get('servicio') || hash);
    // El servicio del enlace ya dice la sede (cada sede tiene su carta), salvo
    // que el enlace traiga otra sede o un barbero: esos mandan.
    if (svc && multiSede() && !S.sede && svc.sede && sedeBySlug(svc.sede)) { S.sede = svc.sede; S.sedeOpen = false; }
    // Los servicios a consulta no se abren solos en WhatsApp: el cliente los elige.
    if (svc && !svc.requires_consultation && !needSede() && servicesForSede().indexOf(svc) !== -1) selectService(svc);
  }

  // ─── Eventos ──────────────────────────────────────────────────
  root.addEventListener('click', function (e) {
    var t = e.target.closest('[data-sede],[data-svc],[data-day],[data-time],[data-barber],[data-act]');
    if (!t || t.disabled) return;
    if (t.dataset.sede) { selectSede(t.dataset.sede, true); picked('[data-act="sede-change"]', e); return; }
    if (t.dataset.svc) {
      var id = Number(t.dataset.svc);
      var svc = S.services.filter(function (s) { return s.id === id; })[0];
      if (svc) { selectService(svc, true); if (!svc.requires_consultation) picked('[data-act="svc-change"]', e); }
      return;
    }
    if (t.dataset.day) { selectDay(t.dataset.day); picked('[data-day="' + t.dataset.day + '"]', e); return; }
    if (t.dataset.time) { selectTime(t.dataset.time); picked('[data-time="' + t.dataset.time + '"]', e); return; }
    if (t.dataset.barber) { selectBarber(t.dataset.barber); picked('[data-barber="' + t.dataset.barber + '"]', e); return; }
    switch (t.dataset.act) {
      case 'svc-change': S.svcOpen = true; render(); break;
      case 'sede-change': S.sedeOpen = true; render(); break;
      case 'next-day': seekFirstFreeDay(Math.max(0, dayIndex(S.day)) + 1); break;
      case 'retry': start(); break;
      case 'again': newBooking(); break;
    }
  });

  // Teclado: ← → (Inicio / Fin) recorren las opciones de una misma fila
  root.addEventListener('keydown', function (e) {
    var step = { ArrowRight: 1, ArrowLeft: -1, Home: 'first', End: 'last' }[e.key];
    if (!step || e.altKey || e.ctrlKey || e.metaKey) return;
    var t = e.target.closest ? e.target.closest('.rsv-slot,.rsv-day,.rsv-barber,.rsv-svc,.rsv-sede-opt') : null;
    if (!t) return;
    var cls = ['rsv-slot', 'rsv-day', 'rsv-barber', 'rsv-svc', 'rsv-sede-opt'].filter(function (c) { return t.classList.contains(c); })[0];
    var list = Array.prototype.slice.call(t.parentNode.querySelectorAll('button.' + cls + ':not(:disabled)'));
    var i = list.indexOf(t);
    var next = step === 'first' ? list[0] : step === 'last' ? list[list.length - 1] : list[i + step];
    if (!next) return;
    e.preventDefault();
    next.focus();
  });
  // Enter en el nombre pasa al WhatsApp; Enter en el WhatsApp reserva
  el.name.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); el.phone.focus(); } });
  el.phone.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); el.book.click(); } });

  $('rsv-again-yes').addEventListener('click', function () {
    var r = recall(), svc = againService(r);
    if (!svc) return;
    var b = r.barberId !== 'any' ? barberById(r.barberId) : null;
    S.barber = b && barbersFor(svc).indexOf(b) !== -1 ? b.id : 'any';
    selectService(svc, true);
  });

  // Indicador de avance: tocar un paso baja hasta él
  if (el.prog) {
    el.prog.addEventListener('click', function (e) {
      var li = e.target.closest('[data-step]');
      if (li) goToStep(li.dataset.step);
    });
  }
  $('rsv-again-no').addEventListener('click', function () { S.againDismissed = true; render(); });

  el.forget.addEventListener('click', function () {
    forget();
    el.name.value = ''; el.phone.value = ''; el.email.value = '';
    S.againDismissed = true;
    prefill(); render();
    el.name.focus();
  });

  el.more.addEventListener('click', function () {
    var show = el.extra.hidden;
    el.extra.hidden = !show;
    el.more.setAttribute('aria-expanded', String(show));
    if (show) el.email.focus();
  });

  [el.name, el.phone, el.email].forEach(function (inp) {
    inp.addEventListener('input', function () { inp.classList.remove('is-bad'); hideErr(); renderSummary(); });
  });

  el.book.addEventListener('click', function () {
    if (S.sending) return;
    var m = missing();
    if (m) { focusMissing(m[0]); return; }
    submit();
  });

  // ─── Arranque ─────────────────────────────────────────────────
  function start() {
    prefill();
    render();
    loadData().then(function () { applyUrl(); render(); }).catch(function () {
      el.svcBox.innerHTML = '<p class="rsv-empty">No pudimos cargar los servicios. ' +
        '<button type="button" class="rsv-link" data-act="retry">Intentar de nuevo</button></p>';
    });
  }
  start();

  // En celular la barra fija de abajo cambia de alto según el ancho (el texto
  // legal puede ocupar 2 o 3 líneas): el espacio al final de la página la
  // sigue para que nunca tape el pie.
  var aside = document.querySelector('.rsv-aside');
  if (aside && 'ResizeObserver' in window) {
    new ResizeObserver(function () {
      document.body.style.setProperty('--rsv-bar-h', aside.offsetHeight + 'px');
    }).observe(aside);
  }
})();
