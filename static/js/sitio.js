/* ═══════════════════════════════════════════════════════════════════
   Comportamiento común de las páginas públicas (nov-2026).
   Lo cargan el inicio, /services/, /profesionales/ y /gallery/ junto con
   los parciales templates/public/_nav.html y _pie.html.

   - Menú del celular y botón flotante de redes.
   - Barra de avance, menú compacto al bajar y barra "Reservar" del celular
     (aparece al pasar el encabezado: .in-hero o .pg-hero).
   - Aparición suave de los bloques al entrar en pantalla ([data-reveal]).
     window.A30.reveal(nodo) la aplica a lo que se pinta después por JS.
   - Buzón de sugerencias del pie.
   Todo tolera que falte un elemento: cada página usa lo que tenga.
   ═══════════════════════════════════════════════════════════════════ */
(function () {
  'use strict';

  function $(id) { return document.getElementById(id); }
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // ─── Menú del celular ───────────────────────────────────────────
  var menu = $('mobile-menu'), toggle = $('menu-toggle');
  function closeMenu() {
    if (!menu || menu.classList.contains('hidden')) return;
    menu.classList.add('hidden');
    toggle.setAttribute('aria-expanded', 'false');
  }
  if (menu && toggle) {
    toggle.addEventListener('click', function () {
      var open = menu.classList.toggle('hidden') === false;
      toggle.setAttribute('aria-expanded', String(open));
    });
    menu.addEventListener('click', function (e) { if (e.target.closest('a')) closeMenu(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeMenu(); });
    document.addEventListener('click', function (e) { if (!e.target.closest('#navbar')) closeMenu(); });
  }

  // ─── Botón flotante de redes ────────────────────────────────────
  var fabMain = $('fab-main'), fabList = $('fab-list');
  if (fabMain && fabList) {
    fabMain.addEventListener('click', function () {
      fabMain.setAttribute('aria-expanded', String(fabList.classList.toggle('active')));
    });
    document.addEventListener('click', function (e) {
      if (!e.target.closest('.fab-container')) { fabList.classList.remove('active'); fabMain.setAttribute('aria-expanded', 'false'); }
    });
  }

  // ─── Scroll: barra de avance, menú y barra del celular ──────────
  var nav = $('navbar'), progress = $('scroll-progress');
  var hero = document.querySelector('.in-hero, .pg-hero'), sticky = $('in-sticky'), foot = document.querySelector('.in-foot');
  var ticking = false;
  function onFrame() {
    var y = window.scrollY || 0;
    var docH = document.documentElement.scrollHeight - window.innerHeight;
    if (progress) progress.style.width = (docH > 0 ? Math.min(100, (y / docH) * 100) : 0) + '%';
    if (nav) nav.classList.toggle('is-scrolled', y > 60);
    if (sticky && hero) {
      var pastHero = y > hero.offsetHeight - 120;
      var atFoot = foot && foot.getBoundingClientRect().top < window.innerHeight - 40;
      sticky.classList.toggle('is-on', pastHero && !atFoot);
    }
    ticking = false;
  }
  window.addEventListener('scroll', function () {
    if (!ticking) { ticking = true; window.requestAnimationFrame(onFrame); }
  }, { passive: true });
  window.addEventListener('resize', onFrame);
  onFrame();

  // ─── Aparición al entrar en pantalla ────────────────────────────
  // Solo se oculta lo que el JS va a revelar: sin JS o sin IntersectionObserver
  // el contenido queda visible (nunca una página en blanco).
  var io = null;
  if (!reduced && 'IntersectionObserver' in window) {
    io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        en.target.classList.remove('is-wait');
        en.target.classList.add('is-in');
        io.unobserve(en.target);
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -6% 0px' });
  }
  function reveal(root) {
    if (!io) return;
    var nodes = (root || document).querySelectorAll('[data-reveal]:not(.is-wait):not(.is-in)');
    // (un nodo ya revelado no vuelve a ocultarse; uno en espera ya está observado)
    Array.prototype.forEach.call(nodes, function (n, i) {
      n.style.setProperty('--rv', (i % 6) * 60 + 'ms');
      n.classList.add('is-wait');
      io.observe(n);
    });
  }
  reveal(document);
  window.A30 = window.A30 || {};
  window.A30.reveal = reveal;

  // ─── Buzón de sugerencias ───────────────────────────────────────
  var form = $('suggestion-form');
  if (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var status = $('sugg-status'), btn = form.querySelector('button');
      var label = btn.innerHTML;
      function say(ok, text) {
        status.hidden = false;
        status.className = 'in-sugg-status ' + (ok ? 'is-ok' : 'is-bad');
        status.textContent = text;
        btn.innerHTML = label; btn.disabled = false;
      }
      btn.textContent = 'Enviando…'; btn.disabled = true;
      fetch('/api/suggestions/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: $('sugg-name').value, email: '', message: $('sugg-message').value })
      }).then(function (r) { return r.json(); }).then(function (data) {
        if (data.ok) { say(true, data.message); form.reset(); setTimeout(function () { status.hidden = true; }, 5000); }
        else say(false, data.error || 'No se pudo enviar.');
      }).catch(function () { say(false, 'Error de conexión.'); });
    });
  }
})();
