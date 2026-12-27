/* ═══════════════════════════════════════════════════════════════════
   Página de reserva de Área 30 — /reservar/ (nov-2026; spec 007, dic-2026)

   Todo en una pantalla, guiada en cuatro pasos que se abren solos:
     1 Barbero (tarjetas con foto, presentación y próxima hora libre; abajo,
       pequeño, "El primero libre") → 2 Servicio (solo los que presta ese
       barbero) → 3 Día y hora (ya viene el primer día con cupo) → 4 Nombre
       y WhatsApp.
   El paso que aún no toca queda plegado; al resolver uno la página baja al
   siguiente. Los días sin cupo se marcan "Lleno" (consulta en segundo plano).

   - El orden de los barberos lo decide el servidor (GET /api/reserva/barberos/:
     hora libre más pronto, menos citas, rotación diaria). Aquí no se reordena.
   - ?servicio=<id|slug> y ?barbero=<id|nombre> llegan ya elegidos (enlace
     directo de Google / Instagram). El #ancla de los enlaces viejos
     (/booking/#gold-exclusive) también elige el servicio.
   - Los servicios a consulta (Color, Keratina, Hidratación…) no se agendan:
     abren WhatsApp con el servicio y el barbero ya escritos.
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
  var DIRECCION = 'C.C. Sunrise, Local 114 · Piso 1, Restrepo';
  var STORE_KEY = 'a30.cliente';
  var DAYS_AHEAD = 14;
  var DOW = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'];
  var MON = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];

  function $(id) { return document.getElementById(id); }
  var el = {
    layout: $('rsv-layout'),
    again: $('rsv-again'), againName: $('rsv-again-name'), againWhat: $('rsv-again-what'),
    barberBox: $('rsv-barber-box'),
    svcBox: $('rsv-svc-box'), days: $('rsv-days'), slots: $('rsv-slots'), timeNote: $('rsv-time-note'),
    data: $('rsv-blk-data'),
    name: $('rsv-name'), phone: $('rsv-phone'), more: $('rsv-more'), extra: $('rsv-extra'),
    email: $('rsv-email'), notes: $('rsv-notes'), optin: $('rsv-optin'), forget: $('rsv-forget'),
    err: $('rsv-err'), dup: $('rsv-dup'), dupMsg: $('rsv-dup-msg'), sumWhat: $('rsv-sum-what'), sumPrice: $('rsv-sum-price'), book: $('rsv-book'),
    sSvc: $('rsv-s-svc'), sDay: $('rsv-s-day'), sTime: $('rsv-s-time'), sBarber: $('rsv-s-barber'), sPrice: $('rsv-s-price'),
    done: $('rsv-done'), prog: $('rsv-prog'), vWhen: $('rsv-v-when'), vData: $('rsv-v-data'),
    aside: document.querySelector('.rsv-aside')
  };

  var S = {
    services: [], barbers: [], closedDays: {}, loaded: false,
    offers: {},           // id del barbero → { idServicio: true } (los que presta). Sin entrada = no se sabe: todos
    rankSvc: null,        // los barberos vinieron filtrados por este servicio (?servicio=)
    barber: null,         // null = sin elegir · 'any' = el primero libre · número = ese barbero
    barberOpen: true, bioOpen: {},
    svc: null, svcOpen: true,
    day: null, dayByUser: false, seeking: false,
    time: null,
    avail: {},            // "svcId|fecha|barbero" → { status, times: {hora: [ids libres]}, listed: [horas] }
    sending: false, againDismissed: false,
    dupOk: null           // "celular|fecha" que el cliente confirmó que es para otra persona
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
  // Los "a consulta" van en verde, salvo Keratina, que va en crema neutro como
  // cejas y barba (Juan, 11-dic-2026). Mismo criterio que /services/ (paginas.js).
  function consultClass(name) {
    return String(name).toLowerCase().indexOf('keratina') !== -1 ? ' is-consult is-plain' : ' is-consult';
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
  // Barberos en el orden de la web (spec 007). Con `svcId`, solo los que prestan
  // ese servicio. Si el endpoint nuevo falla, cae a la lista de siempre: sin
  // próxima hora ni lista de servicios (se asume que prestan todo).
  function fetchBarbers(svcId) {
    return getJSON('/api/reserva/barberos/' + (svcId ? '?servicio=' + svcId : '')).then(function (res) {
      return { list: res.barberos || [], svcId: svcId || null };
    }).catch(function () {
      return getJSON('/api/barberos-nativos/').then(function (res) {
        return { list: res.barberos || [], svcId: null };
      }).catch(function () { return { list: [], svcId: null }; });
    });
  }
  function setBarbers(r) {
    S.barbers = r.list;
    S.rankSvc = r.svcId;
    // Vino del endpoint del orden (trae "proxima"), no de la lista de respaldo
    S.ranked = S.barbers.some(function (b) { return 'proxima' in b; });
    S.offers = {};
    S.barbers.forEach(function (b) {
      if (!Array.isArray(b.servicios)) return;
      var set = {};
      b.servicios.forEach(function (id) { set[id] = true; });
      S.offers[b.id] = set;
    });
    // El barbero elegido ya no viene en la lista (dado de baja, o el enlace era de otro servicio)
    if (isBarberId(S.barber) && !barberById(S.barber)) { S.barber = null; S.barberOpen = true; }
  }
  function loadBarbers(svcId) {
    return fetchBarbers(svcId).then(setBarbers);
  }
  // ?servicio= o el #slug viejo, tal como vienen en el enlace
  function urlServiceRaw() {
    var params = new URLSearchParams(location.search);
    return params.get('servicio') || (location.hash.length > 1 ? decodeURIComponent(location.hash.slice(1)) : '');
  }
  function loadData() {
    var common = Promise.all([
      getJSON('/api/servicios-nativos/'),
      getJSON('/api/blocked-dates/').catch(function () { return []; })
    ]).then(function (res) {
      S.services = (res[0].servicios || []).map(function (s) { s.price = Number(s.price); return s; });
      S.closedDays = {};
      (Array.isArray(res[1]) ? res[1] : []).forEach(function (b) {
        if (!b.start_time) S.closedDays[b.date] = true;   // con horario = día recortado, no cerrado
      });
    });
    // Con un servicio en el enlace, los barberos se piden ya filtrados por él
    // (CA-7): hay que esperar a saber cuál es. Si no, todo va en paralelo.
    if (urlServiceRaw()) {
      return common.then(function () {
        var svc = findService(urlServiceRaw());
        return loadBarbers(svc && !svc.requires_consultation ? svc.id : null);
      });
    }
    return Promise.all([common, fetchBarbers(null)]).then(function (res) { setBarbers(res[1]); });
  }

  function barberById(id) {
    for (var i = 0; i < S.barbers.length; i++) if (S.barbers[i].id === id) return S.barbers[i];
    return null;
  }
  function isBarberId(v) { return typeof v === 'number'; }
  // ¿Este barbero presta este servicio? La regla de verdad la tiene el servidor
  // (lista "servicios" de cada barbero); sin lista, solo manda el exclusivo.
  function barberOffers(id, svc) {
    if (!svc) return true;
    var set = S.offers[id];
    if (set) return !!set[svc.id];
    return !svc.exclusive_barber_id || svc.exclusive_barber_id === id;
  }
  // "El primero libre" nunca asigna al perfil independiente (spec 005, P-D4c).
  function poolForAny() { return S.barbers.filter(function (b) { return !b.independiente; }); }
  function offers(v, svc) {
    if (v === 'any') return poolForAny().some(function (b) { return barberOffers(b.id, svc); });
    if (isBarberId(v)) return barberOffers(v, svc);
    return true;
  }
  // A quién se le pregunta la disponibilidad: al barbero elegido (una sola
  // consulta por día) o, con "El primero libre", a los del local que lo prestan.
  function barbersFor(svc) {
    if (isBarberId(S.barber)) { var b = barberById(S.barber); return b ? [b] : []; }
    if (S.barber === 'any') return poolForAny().filter(function (b) { return barberOffers(b.id, svc); });
    return [];
  }
  function barberName(v) {
    if (v === 'any') return 'El primero libre';
    var b = isBarberId(v) ? barberById(v) : null;
    return b ? b.nombre : '';
  }

  function availKey(svc, date) { return svc.id + '|' + date + '|' + S.barber; }
  function loadDay(svc, date) {
    var key = availKey(svc, date);
    if (S.avail[key]) return S.avail[key].promise;
    var entry = { status: 'loading', times: {}, listed: [] };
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
    // "El primero libre" nunca asigna al perfil independiente (spec 005): su hora no cuenta.
    return S.barber === 'any' ? ids.some(function (id) { var b = barberById(id); return !(b && b.independiente); })
      : ids.indexOf(S.barber) !== -1;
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
  // Solo mueve la fila si el día elegido no se ve entero, y lo deja fuera del
  // difuminado de los bordes (46 px en reserva.css; antes quedaba medio borrado).
  var DAY_FADE = 48;
  function scrollDayIntoView() {
    var row = el.days, chip = row.querySelector('[aria-pressed="true"]');
    if (!chip || row.scrollWidth <= row.clientWidth) return;
    var left = chip.offsetLeft - row.offsetLeft;
    var view = row.scrollLeft;
    if (left - DAY_FADE >= view && left + chip.offsetWidth + DAY_FADE <= view + row.clientWidth) return;
    row.scrollLeft = Math.max(0, left - DAY_FADE);
  }

  // ─── Pintar ───────────────────────────────────────────────────
  function render() {
    renderAgain(); renderBarberCards(); renderServices(); renderDays(); renderSlots(); renderSummary();
  }

  function againService(r) {
    if (!r || !r.svcId || S.againDismissed || S.svc || S.barber !== null) return null;
    for (var i = 0; i < S.services.length; i++) {
      var s = S.services[i];
      if (s.id === r.svcId && !s.requires_consultation) return s;
    }
    return null;
  }
  function renderAgain() {
    var r = recall(), svc = againService(r);
    el.again.hidden = !svc;
    if (!svc) return;
    var b = isBarberId(r.barberId) ? barberById(r.barberId) : null;
    el.againName.textContent = firstName(r.name);
    el.againWhat.textContent = svc.name + (b ? ' con ' + b.nombre : '');
  }

  // "Hoy 3:00 p. m.", "Mañana 10:00 a. m." o "Mié 24 dic · 10:00 a. m." (CA-4)
  function nextLabel(p) {
    if (!p || !p.date || !p.time) return '';
    var i = dayIndex(p.date);
    // La hora no se parte en dos renglones ("3:00 p." / "m.")
    return dayShort(p.date) + (i === 0 || i === 1 ? ' ' : ' · ') + hourLabel(p.time).replace(/ /g, '\u00a0');
  }
  function avatarHtml(b) {
    // width/height: el espacio queda reservado antes de que llegue la foto (sin saltos)
    return b.avatar ? '<img src="' + esc(b.avatar) + '" alt="" width="56" height="56" decoding="async">' : esc(String(b.nombre || '?').charAt(0).toUpperCase());
  }
  // Paso 1: todos los barberos, en el orden del servidor. Con un servicio ya
  // elegido (enlace ?servicio=) solo los que lo prestan, y un enlace a todos.
  function renderBarberCards() {
    if (!S.loaded) return;
    if (S.barber !== null && !S.barberOpen) {
      var pb = isBarberId(S.barber) ? barberById(S.barber) : null;
      var who = pb ? pb.nombre : 'El primero libre';
      var sub = pb ? (pb.proxima ? 'Próxima hora libre: ' + nextLabel(pb.proxima)
        : (pb.proxima === null ? 'Sin horarios esta semana' : 'Tu barbero'))
        : 'Te asignamos el barbero libre a esa hora';
      el.barberBox.innerHTML =
        '<div class="rsv-picked rsv-picked-barber"><div class="rsv-picked-who"><span class="rsv-ava" aria-hidden="true">' +
        (pb ? avatarHtml(pb) : '★') + '</span><div><b>' + esc(who) + '</b><small>' + esc(sub) + '</small></div></div>' +
        '<button type="button" class="rsv-link" data-act="barber-change">Cambiar</button></div>';
      return;
    }
    var list = S.svc ? S.barbers.filter(function (b) { return barberOffers(b.id, S.svc); }) : S.barbers;
    if (!list.length) {
      el.barberBox.innerHTML = '<p class="rsv-empty">' + (S.svc
        ? 'Ningún barbero presta ' + esc(S.svc.name) + ' en línea. <button type="button" class="rsv-link" data-act="barber-all">Ver todos los barberos</button>'
        : 'No pudimos cargar los barberos. <button type="button" class="rsv-link" data-act="retry">Intentar de nuevo</button>') + '</p>';
      return;
    }
    var cards = list.map(function (b) {
      var off = b.proxima === null;
      var when = off ? 'Sin horarios esta semana' : (b.proxima ? 'Próxima: ' + nextLabel(b.proxima) : '');
      var open = !!S.bioOpen[b.id];
      var bio = String(b.bio || '').trim();
      return '<div class="rsv-bcard' + (off ? ' is-off' : '') + (open ? ' is-open' : '') + (S.barber === b.id ? ' is-picked' : '') + '">' +
        '<button type="button" class="rsv-bcard-pick" data-barber="' + b.id + '" aria-pressed="' + (S.barber === b.id) + '"' +
        (bio ? ' aria-describedby="rsv-bio-' + b.id + '"' : '') + '>' +
        '<span class="rsv-ava" aria-hidden="true">' + avatarHtml(b) + '</span>' +
        '<span class="rsv-bcard-txt"><b>' + esc(b.nombre) + '</b>' +
        (when ? '<small class="rsv-next">' + esc(when) + '</small>' : '') + '</span></button>' +
        (bio ? '<p class="rsv-bio" id="rsv-bio-' + b.id + '">' + esc(bio) + '</p>' +
          '<button type="button" class="rsv-more-bio" data-act="bio" data-id="' + b.id + '" aria-expanded="' + open +
          '" aria-controls="rsv-bio-' + b.id + '" hidden>' + (open ? 'Ver menos' : 'Ver más') + '</button>' : '') +
        '</div>';
    }).join('');
    var anyOk = !S.svc || offers('any', S.svc);
    el.barberBox.innerHTML =
      (S.ranked ? '<p class="rsv-hint">Primero va quien tiene hora libre más pronto.</p>' : '') +
      '<div class="rsv-bcards" role="group" aria-label="Barberos">' + cards + '</div>' +
      '<div class="rsv-bfoot">' +
      (anyOk ? '<button type="button" class="rsv-any" data-barber="any" aria-pressed="' + (S.barber === 'any') +
        '">¿Te da igual? <b>El primero libre</b></button>' : '') +
      (S.svc ? '<button type="button" class="rsv-link" data-act="barber-all">Ver todos los barberos</button>' : '') +
      '</div>';
    syncBios();
  }
  // "Ver más" solo aparece si la presentación no cabe en las 3 líneas.
  function syncBios() {
    var cards = el.barberBox.querySelectorAll('.rsv-bcard');
    Array.prototype.forEach.call(cards, function (card) {
      var bio = card.querySelector('.rsv-bio'), btn = card.querySelector('.rsv-more-bio');
      if (!bio || !btn) return;
      var open = card.classList.contains('is-open');
      btn.hidden = !open && bio.scrollHeight <= bio.clientHeight + 1;
    });
  }
  window.addEventListener('resize', function () { if (S.barberOpen) syncBios(); });

  function servicesForBarber() {
    if (S.barber === null) return S.services;
    return S.services.filter(function (s) { return offers(S.barber, s); });
  }
  // Minutos del servicio con el barbero elegido (algunos tienen tiempos propios, spec 011)
  function svcMinutes(s) {
    var b = isBarberId(S.barber) ? barberById(S.barber) : null;
    return (b && b.duraciones && b.duraciones[s.id]) || s.duration_minutes;
  }
  function renderServices() {
    if (!S.services.length) return;
    if (S.svc && !S.svcOpen) {
      el.svcBox.innerHTML =
        '<div class="rsv-picked' + tierClass(S.svc.name) + '"><div><b>' + esc(S.svc.name) + '</b><small>' + money(S.svc.price) +
        ' · ' + svcMinutes(S.svc) + ' min</small></div>' +
        '<button type="button" class="rsv-link" data-act="svc-change">Cambiar</button></div>';
      return;
    }
    var list = servicesForBarber();
    if (!list.length) {
      el.svcBox.innerHTML = '<p class="rsv-empty">' + esc(barberName(S.barber)) + ' no tiene servicios para reservar en línea. ' +
        '<button type="button" class="rsv-link" data-act="barber-change">Elegir otro barbero</button></p>';
      return;
    }
    var anyConsult = false;
    var cards = list.map(function (s) {
      var c = !!s.requires_consultation; if (c) anyConsult = true;
      return '<button type="button" class="rsv-svc' + (c ? consultClass(s.name) : tierClass(s.name)) + '" data-svc="' + s.id +
        '" aria-pressed="' + !!(S.svc && S.svc.id === s.id) + '"' +
        (c ? ' aria-label="' + esc(s.name) + ', a consulta por WhatsApp"' : '') +
        '><span class="rsv-svc-main"><b>' + esc(s.name) +
        '</b><small>' + (c ? 'Por WhatsApp' : svcMinutes(s) + ' min') + '</small></span><span class="rsv-svc-price">' +
        (c ? 'Consulta' : money(s.price)) + '</span></button>';
    }).join('');
    el.svcBox.innerHTML = '<div class="rsv-svcs" role="group" aria-label="Servicios">' + cards + '</div>' +
      (anyConsult ? '<p class="rsv-hint">Los de "Consulta" se cuadran por WhatsApp: precio y día según lo que quieras.</p>' : '');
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
    if (S.barber === null || !S.svc) {
      el.slots.innerHTML = '<p class="rsv-empty">' + (S.barber === null ? 'Elige un barbero' : 'Elige un servicio') +
        ' para ver las horas libres.</p>';
      return;
    }
    if (S.seeking || !S.day) { el.slots.innerHTML = loadingHtml('Buscando el primer día con horas libres…'); return; }
    var entry = currentEntry();
    if (!entry || entry.status === 'loading') { el.slots.innerHTML = loadingHtml('Consultando las horas…'); return; }
    var times = entry.listed.filter(function (t) { return !isPast(S.day, t); });
    var free = times.filter(function (t) { return slotFree(entry, S.day, t); });
    if (!free.length) {
      var b = isBarberId(S.barber) ? barberById(S.barber) : null;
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

  // ─── Fila deslizable de días (celular) ────────────────────────
  // Marca de qué lado queda contenido por ver (el CSS difumina ese borde).
  function syncRow(row) {
    if (!row) return;
    var max = row.scrollWidth - row.clientWidth;
    row.classList.toggle('can-left', row.scrollLeft > 6);
    row.classList.toggle('can-right', max > 6 && row.scrollLeft < max - 6);
  }
  if (el.days) el.days.addEventListener('scroll', function () { syncRow(el.days); }, { passive: true });
  window.addEventListener('resize', function () { syncRow(el.days); });

  function missing() {
    if (S.barber === null) return ['barber', 'Elige un barbero'];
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
    var dayTxt = S.svc && S.barber !== null && S.day && !S.seeking ? dayShort(S.day) : '';
    // Barra del celular: una línea
    var parts = [];
    if (S.svc) parts.push(S.svc.name);
    else if (isBarberId(S.barber)) parts.push('Con ' + barberName(S.barber));
    if (dayTxt) parts.push(dayTxt);
    if (S.time) parts.push(hourLabel(S.time));
    setVal(el.sumWhat, parts.length ? parts.join(' · ') : 'Elige barbero, servicio y hora');
    setPrice(el.sumPrice, S.svc ? S.svc.price : null, '');
    // Tarjeta del computador: el detalle
    setVal(el.sBarber, S.barber === null ? '—' : barberName(S.barber));
    setVal(el.sSvc, S.svc ? S.svc.name : '—');
    setVal(el.sDay, dayTxt || '—');
    setVal(el.sTime, S.time ? hourLabel(S.time) : '—');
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
    // Los cuatro pasos: el que toca se abre, el resuelto muestra su resumen y el
    // que aún no toca queda plegado. El indicador de arriba refleja lo mismo.
    // Con un servicio que llegó en el enlace, "Servicio" ya está resuelto aunque
    // falte el barbero.
    var doneBarber = S.barber !== null;
    var doneSvc = !!S.svc;
    var doneWhen = !!(doneBarber && S.svc && S.day && !S.seeking && S.time);
    var doneData = doneWhen && !!el.name.value.trim() && phoneDigits().length >= 7;
    var active = !doneBarber || S.barberOpen ? 'barber' : !doneSvc ? 'svc' : !doneWhen ? 'when' : !doneData ? 'data' : '';
    setStep('barber', doneBarber && !S.barberOpen, false, active);
    setStep('svc', doneSvc, !doneBarber && !doneSvc, active);
    setStep('when', doneWhen, !(doneBarber && doneSvc), active);
    setStep('data', doneData, !doneWhen, active);
    setVal(el.vWhen, doneWhen ? dayTxt + ' · ' + hourLabel(S.time) : '');
    el.vData.textContent = doneData ? firstName(el.name.value) : '';
    // Celular: la barra de abajo aparece al elegir barbero (antes ocupaba un
    // cuarto de la pantalla sin servir para nada) y el aviso legal solo se
    // muestra cuando ya se puede reservar.
    document.body.classList.toggle('rsv-bar-off', !doneBarber && !S.sending);
    document.body.classList.toggle('rsv-bar-ready', !m);
    // Celular: la línea de la barra de abajo avanza con los pasos resueltos
    if (el.aside) el.aside.style.setProperty('--rsv-prog', Math.round(((doneBarber ? 1 : 0) + (doneSvc ? 1 : 0) + (doneWhen ? 1 : 0) + (doneData ? 1 : 0)) / 4 * 100) + '%');
  }
  var wasReady = false;
  function setStep(key, done, locked, active) {
    var sec = $('rsv-blk-' + key);
    if (!sec) return;
    var body = sec.querySelector('.rsv-body');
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
  // Baja hasta el paso que se acaba de abrir. No se usa scrollIntoView suave:
  // calcula el destino una sola vez, cuando el paso todavía está plegado y la
  // página no alcanza a bajar tanto, y se quedaba corto (en el celular el paso
  // nuevo quedaba a media pantalla). Aquí el destino se recalcula en cada
  // cuadro mientras el paso se abre (0,4 s). Si la persona toca o mueve la
  // pantalla, se detiene.
  var stepScroll = 0;
  function stopStepScroll() { stepScroll++; }
  ['touchstart', 'wheel', 'keydown'].forEach(function (ev) {
    window.addEventListener(ev, stopStepScroll, { passive: true });
  });
  function goToStep(key) {
    var sec = $('rsv-blk-' + key);
    if (!sec) return;
    if (calmo()) { sec.scrollIntoView({ block: 'start' }); return; }
    var html = document.documentElement;
    var margin = parseFloat(getComputedStyle(sec).scrollMarginTop) || 0;
    var from = window.scrollY, t0 = null, DUR = 550, token = ++stepScroll;
    html.style.scrollBehavior = 'auto';   // styles.css pone smooth en <html>
    function frame(now) {
      if (token !== stepScroll) { html.style.scrollBehavior = ''; return; }
      if (t0 === null) t0 = now;
      var p = Math.min(1, (now - t0) / DUR), ease = 1 - Math.pow(1 - p, 3);
      var max = html.scrollHeight - window.innerHeight;
      var target = Math.min(max, window.scrollY + sec.getBoundingClientRect().top - margin);
      window.scrollTo(0, from + (target - from) * ease);
      if (p < 1) requestAnimationFrame(frame); else html.style.scrollBehavior = '';
    }
    requestAnimationFrame(frame);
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
  function hideErr() { el.err.hidden = true; el.err.textContent = ''; el.dup.hidden = true; }
  // Ese celular ya tiene cita ese día: se pregunta si es para otra persona.
  function dupKey() { return phoneDigits() + '|' + S.day; }
  function showDup(msg) {
    el.dupMsg.textContent = msg; el.dup.hidden = false;
    el.dup.scrollIntoView({ behavior: smooth(), block: 'center' });
    $('rsv-dup-yes').focus({ preventScroll: true });
  }

  // ─── Acciones ─────────────────────────────────────────────────
  function openWhatsApp(text) {
    window.open('https://wa.me/' + WHATSAPP + '?text=' + encodeURIComponent(text), '_blank', 'noopener');
  }

  // Servicio a consulta: WhatsApp con el servicio y el barbero elegido (CA-23).
  function consultWhatsApp(svc) {
    var b = isBarberId(S.barber) ? barberById(S.barber) : null;
    openWhatsApp('Hola Área 30 👋\n\nQuiero consultar por *' + svc.name + '*' + (b ? ' con ' + b.nombre : '') +
      '. ¿Me cuentan precio y disponibilidad?');
  }

  // Con barbero y servicio elegidos: buscar el primer día con cupo (o refrescar el elegido).
  function refreshWhen(changed) {
    if (S.barber === null || !S.svc) { render(); return; }
    if (S.day && S.dayByUser) {
      loadDay(S.svc, S.day).then(render);
      render();
    } else if (changed || !S.day) {
      seekFirstFreeDay(0);
    } else {
      render();
    }
    prefetchDays();
  }

  function selectService(svc, fromUser) {
    if (svc.requires_consultation) { consultWhatsApp(svc); return; }
    var changed = !S.svc || S.svc.id !== svc.id;
    S.svc = svc; S.svcOpen = false; S.againDismissed = true;
    // El barbero ya elegido no lo presta (enlace o "lo de siempre"): se vuelve a elegir.
    if (S.barber !== null && !offers(S.barber, svc)) { S.barber = null; S.barberOpen = true; }
    if (changed) S.time = null;
    refreshWhen(changed);
    // Elegido a mano: la página baja sola al paso que se acaba de abrir.
    if (fromUser) goToStep(S.barber === null ? 'barber' : 'when');
  }

  function selectDay(date) {
    seekToken++; S.seeking = false;
    S.day = date; S.dayByUser = true; S.time = null;
    if (S.svc) loadDay(S.svc, date).then(render);
    render();
  }

  function selectBarber(v, fromUser) {
    var next = v === 'any' ? 'any' : Number(v);
    var changed = next !== S.barber;
    S.barber = next; S.barberOpen = false; S.againDismissed = true;
    // Si el servicio ya elegido no lo presta este barbero, se vuelve a elegir.
    if (S.svc && !offers(S.barber, S.svc)) { S.svc = null; S.svcOpen = true; S.day = null; S.dayByUser = false; }
    if (changed) { S.time = null; if (!S.dayByUser) S.day = null; }
    refreshWhen(changed);
    if (fromUser) goToStep(S.svc ? 'when' : 'svc');
  }

  function selectTime(t) {
    S.time = t;
    hideErr();
    render();
    // Se abre el paso de los datos: si faltan, la página baja hasta ahí.
    if (!el.name.value.trim() || phoneDigits().length < 7) goToStep('data');
  }

  function focusMissing(key) {
    var map = { barber: el.barberBox, svc: el.svcBox, day: el.days, time: el.slots, name: el.name, phone: el.phone, email: el.email };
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
      date: day,
      time: time,
      privacy_accepted: true,          // tocar Reservar = aceptar (texto bajo el botón)
      marketing_opt_in: el.optin.checked,
      avisa_repetida: true,
      confirma_repetida: S.dupOk === dupKey()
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
          // Para otra persona: este navegador sigue recordando a su dueño.
          if (!payload.confirma_repetida) remember({
            name: payload.client_name, phone: payload.client_phone, email: payload.client_email,
            svcId: svc.id, barberId: S.barber
          });
          showDone(res.data, payload, svc, day, time);
          return;
        }
        if (res.data.cita_repetida) { showDup(firstError(res.data)); return; }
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
      ' a las ' + hourLabel(time) + ' a nombre de ' + p.client_name + '.';
    // "Agregar a mi calendario": Google Calendar con la cita ya escrita (hora de Bogotá)
    var x = hm(time), ini = parseYmd(day);
    ini.setHours(x.h, x.m, 0, 0);
    // Duración real que devuelve el servidor (Frank = 2 h); si no llega, la del servicio.
    var mins = Number(data.duration_minutes) || Number(svcMinutes(svc)) || 60;
    var fin = new Date(ini.getTime() + mins * 60000);
    var cf = function (d) { return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + 'T' + pad(d.getHours()) + pad(d.getMinutes()) + '00'; };
    var lugar = 'Área 30 Barber Club, ' + DIRECCION;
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
    S.barber = null; S.barberOpen = true; S.againDismissed = false; S.avail = {};
    el.notes.value = ''; el.optin.checked = false;
    if (S.dupOk) { el.name.value = ''; el.phone.value = ''; el.email.value = ''; }
    S.dupOk = null;
    hideErr(); prefill(); render();
    // La cita recién creada cambia la próxima hora libre y el orden.
    loadBarbers(null).then(render);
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
    var barbero = params.get('barbero');
    if (barbero) {
      var v = barbero.toLowerCase();
      var b = S.barbers.filter(function (x) { return String(x.id) === v || niceSlug(x.nombre) === v; })[0];
      // Un barbero dado de baja (o que no presta el servicio del enlace) no viene en la lista: se ignora (R-9).
      if (b) { S.barber = b.id; S.barberOpen = false; }
    }
    var svc = findService(urlServiceRaw());
    // Los servicios a consulta no se abren solos en WhatsApp: el cliente los elige.
    if (svc && !svc.requires_consultation && offers(S.barber, svc)) selectService(svc);
    else if (S.barber !== null) refreshWhen(false);
  }

  // ─── Eventos ──────────────────────────────────────────────────
  root.addEventListener('click', function (e) {
    var t = e.target.closest('[data-svc],[data-day],[data-time],[data-barber],[data-act]');
    if (!t || t.disabled) return;
    if (t.dataset.svc) {
      var id = Number(t.dataset.svc);
      var svc = S.services.filter(function (s) { return s.id === id; })[0];
      if (svc) { selectService(svc, true); if (!svc.requires_consultation) picked('[data-act="svc-change"]', e); }
      return;
    }
    if (t.dataset.day) { selectDay(t.dataset.day); picked('[data-day="' + t.dataset.day + '"]', e); return; }
    if (t.dataset.time) { selectTime(t.dataset.time); picked('[data-time="' + t.dataset.time + '"]', e); return; }
    if (t.dataset.barber) { selectBarber(t.dataset.barber, true); picked('[data-act="barber-change"]', e); return; }
    switch (t.dataset.act) {
      case 'barber-change': S.barberOpen = true; render(); goToStep('barber'); break;
      case 'barber-all':
        // Volver a ver a todos: se suelta el servicio del enlace.
        S.svc = null; S.svcOpen = true; S.day = null; S.dayByUser = false; S.time = null;
        if (S.rankSvc) loadBarbers(null).then(render);
        render();
        break;
      case 'bio':
        S.bioOpen[t.dataset.id] = !S.bioOpen[t.dataset.id];
        renderBarberCards();
        var again = el.barberBox.querySelector('[data-act="bio"][data-id="' + t.dataset.id + '"]');
        if (again) again.focus({ preventScroll: true });
        break;
      case 'svc-change': S.svcOpen = true; render(); break;
      case 'next-day': seekFirstFreeDay(Math.max(0, dayIndex(S.day)) + 1); break;
      case 'retry': start(); break;
      case 'again': newBooking(); break;
    }
  });

  // Teclado: ← → (Inicio / Fin) recorren las opciones de una misma fila
  root.addEventListener('keydown', function (e) {
    var step = { ArrowRight: 1, ArrowLeft: -1, Home: 'first', End: 'last' }[e.key];
    if (!step || e.altKey || e.ctrlKey || e.metaKey) return;
    var t = e.target.closest ? e.target.closest('.rsv-slot,.rsv-day,.rsv-bcard-pick,.rsv-svc') : null;
    if (!t) return;
    var cls = ['rsv-slot', 'rsv-day', 'rsv-bcard-pick', 'rsv-svc'].filter(function (c) { return t.classList.contains(c); })[0];
    // Cada tarjeta de barbero va en su propio contenedor: se recorre la rejilla entera.
    var scope = cls === 'rsv-bcard-pick' ? el.barberBox : t.parentNode;
    var list = Array.prototype.slice.call(scope.querySelectorAll('button.' + cls + ':not(:disabled)'));
    var i = list.indexOf(t);
    var next = step === 'first' ? list[0] : step === 'last' ? list[list.length - 1] : list[i + step];
    if (!next) return;
    e.preventDefault();
    next.focus();
  });
  // Enter en el nombre pasa al WhatsApp; Enter en el WhatsApp reserva
  el.name.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); el.phone.focus(); } });
  el.phone.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); el.book.click(); } });

  // "¿Lo de siempre?" (CA-8): barbero y servicio si ese barbero todavía lo
  // presta; si no, solo el barbero. Si el barbero ya no está, solo el servicio.
  $('rsv-again-yes').addEventListener('click', function () {
    var r = recall(), svc = againService(r);
    if (!svc) return;
    var b = isBarberId(r.barberId) ? barberById(r.barberId) : null;
    if (b) { S.barber = b.id; S.barberOpen = false; }
    else if (r.barberId === 'any') { S.barber = 'any'; S.barberOpen = false; }
    S.againDismissed = true;
    if (offers(S.barber, svc)) { selectService(svc, true); return; }
    refreshWhen(true);
    goToStep('svc');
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

  $('rsv-dup-yes').addEventListener('click', function () {
    S.dupOk = dupKey();
    el.name.value = '';
    hideErr(); renderSummary();
    el.name.placeholder = 'Nombre de la otra persona';
    focusMissing('name');
  });
  $('rsv-dup-no').addEventListener('click', function () {
    showErr('Listo, no hicimos otra reserva: tu cita sigue en pie. Si quieres cambiar la hora, escríbenos por WhatsApp.');
    el.dup.hidden = true;
  });

  // ─── Arranque ─────────────────────────────────────────────────
  function start() {
    prefill();
    if (!S.loaded) el.barberBox.innerHTML = loadingHtml('Cargando barberos…');
    render();
    loadData().then(function () { S.loaded = true; applyUrl(); render(); }).catch(function () {
      el.barberBox.innerHTML = '<p class="rsv-empty">No pudimos cargar la reserva. ' +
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
