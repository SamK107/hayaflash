/* HayaFlash — scripts communs a toutes les pages (charge par templates/base.html).
 *
 * Remplace les <script> inline et les attributs on*= des templates (CSP sans
 * 'unsafe-inline', voir GOVERNANCE_SECURITE.md categorie 4). Les donnees
 * serveur arrivent par attributs data-* ou {{ value|json_script }}, jamais par
 * interpolation dans du JS.
 *
 * Actions declaratives (delegation, fonctionnent aussi apres un swap HTMX) :
 *   data-hf-confirm="Message"        sur <form> (submit) ou bouton/lien (click)
 *   data-hf-copy="texte"             copie le texte puis affiche « ✓ Copié »
 *   data-hf-copy-from="#sel"         copie le textContent de l'element cible
 *   data-hf-show="#sel"              retire la classe hidden de la cible
 *   data-hf-hide="#sel"              ajoute la classe hidden a la cible
 *   data-hf-close="#sel"             retire la classe open de la cible (drawers)
 *   data-hf-backdrop                 clic sur l'element lui-meme (pas ses
 *                                    enfants) -> ajoute hidden (modales)
 *   data-hf-call="nom"               appelle une fonction globale de la liste
 *                                    blanche HF_CALLS ci-dessous, sans argument
 *   data-hf-print                    ouvre la boite d'impression du navigateur
 *   data-hf-speak="texte"            lecture vocale (hfSpeak, hf-public.js)
 *   data-hf-waiting-alert="ms"       bouton « M'alerter » (hf-public.js)
 *   data-hf-interest="slug"          + data-hf-interest-sfx : formulaire
 *                                    d'interet (submitInterest, hf-public.js)
 *   data-hf-nav-prefix="?a=1&b="     <select> : navigue vers prefix + valeur
 *   input[data-hf-password]          ajoute l'oeil afficher / masquer
 *   img[data-zoom]                   double-clic -> lightbox plein ecran
 */
(function () {
  'use strict';

  // Seules ces fonctions globales sont appelables via data-hf-call : un
  // attribut injecte ne doit pas pouvoir declencher n'importe quel window.*.
  var HF_CALLS = ['hfPwaInstall', 'hfOpenInterestEnd', 'hfCloseInterestEnd', 'hfZoomClose'];

  function $(sel) { return sel ? document.querySelector(sel) : null; }

  /* ── HTMX : en-tete CSRF (lu depuis le cookie) ── */
  document.addEventListener('DOMContentLoaded', function () {
    var token = document.cookie.match(/csrftoken=([^;]+)/);
    if (token) {
      document.body.setAttribute('hx-headers', JSON.stringify({ 'X-CSRFToken': token[1] }));
    }
  });

  /* ── Messages Django -> toasts (<div data-hf-toast> dans base.html) ── */
  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('[data-hf-toast]').forEach(function (el) {
      window.dispatchEvent(new CustomEvent('hf-toast', {
        detail: { msg: el.dataset.hfToast, type: el.dataset.hfToastType || 'info' }
      }));
    });
  });

  /* ── Erreurs HTMX (F-92) : htmx 2 ne remplace pas le contenu sur 4xx/5xx,
   * donc sans ce gestionnaire le vendeur ne voit rien quand une action echoue.
   * Le texte de la reponse (court, en francais, cote serveur) est affiche via
   * le toast existant (x-text : jamais interprete comme HTML). Une page HTML
   * d'erreur ou un corps vide donnent un message generique. ── */
  function hfHtmxErrorMessage(xhr) {
    var text = ((xhr && xhr.responseText) || '').trim();
    if (text && text.length <= 200 && text.indexOf('<') === -1) return text;
    if (xhr && xhr.status === 403) return 'Action non autorisée.';
    return "L'action a échoué. Réessayez dans un instant.";
  }
  document.addEventListener('htmx:responseError', function (e) {
    var xhr = e.detail && e.detail.xhr;
    if (!xhr || xhr.status < 400) return;
    window.dispatchEvent(new CustomEvent('hf-toast', {
      detail: { msg: hfHtmxErrorMessage(xhr), type: 'error' }
    }));
  });
  document.addEventListener('htmx:sendError', function () {
    window.dispatchEvent(new CustomEvent('hf-toast', {
      detail: { msg: 'Connexion impossible. Vérifiez votre réseau et réessayez.', type: 'error' }
    }));
  });

  /* ── Invitation a installer la PWA demandee par la vue precedente ── */
  document.addEventListener('DOMContentLoaded', function () {
    var el = document.querySelector('[data-hf-install-invite]');
    if (el && window.hfInstallInvite) {
      window.hfInstallInvite(el.dataset.hfInstallInvite, { delay: 2500 });
    }
  });

  /* ── Icones Lucide ── */
  function markZoomables(root) {
    (root || document).querySelectorAll('img[data-zoom]').forEach(function (img) {
      img.style.cursor = 'zoom-in';
    });
  }
  document.addEventListener('DOMContentLoaded', function () {
    if (window.lucide) lucide.createIcons();
    markZoomables();
  });
  document.addEventListener('htmx:afterSwap', function () {
    if (window.lucide) lucide.createIcons();
    markZoomables();
  });

  /* ── Lightbox universelle (hfZoom / hfZoomClose) ── */
  var ov = null;
  function buildOverlay() {
    if (ov) return;
    ov = document.createElement('div');
    ov.style.cssText = 'position:fixed;inset:0;z-index:9999;background:rgba(0,0,0,.92);'
      + 'display:none;align-items:center;justify-content:center;cursor:zoom-out';
    var img = document.createElement('img');
    img.id = 'hf-zoom-ov-img';
    img.style.cssText = 'width:90vw;height:90vh;object-fit:contain;'
      + 'border-radius:8px;user-select:none;cursor:default';
    img.addEventListener('click', function (e) { e.stopPropagation(); });
    img.addEventListener('dblclick', function (e) { e.stopPropagation(); window.hfZoomClose(); });
    var btn = document.createElement('button');
    btn.textContent = '✕';
    btn.style.cssText = 'position:absolute;top:12px;right:12px;width:38px;height:38px;'
      + 'background:rgba(255,255,255,.2);border:none;border-radius:50%;color:#fff;'
      + 'font-size:20px;cursor:pointer;line-height:1';
    btn.addEventListener('click', function () { window.hfZoomClose(); });
    ov.appendChild(img);
    ov.appendChild(btn);
    ov.addEventListener('click', function () { window.hfZoomClose(); });
    document.body.appendChild(ov);
  }
  window.hfZoom = function (imgEl) {
    buildOverlay();
    var img = document.getElementById('hf-zoom-ov-img');
    img.src = imgEl.dataset.full || imgEl.src;
    img.alt = imgEl.alt || '';
    ov.style.display = 'flex';
    document.body.style.overflow = 'hidden';
  };
  window.hfZoomClose = function () {
    if (ov) ov.style.display = 'none';
    document.body.style.overflow = '';
  };
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') window.hfZoomClose(); });
  document.addEventListener('dblclick', function (e) {
    var img = e.target.closest && e.target.closest('img[data-zoom]');
    if (img) window.hfZoom(img);
  });

  /* ── Carrousel de photos : points = position (plein ecran : hf-gallery.js) ── */
  // `scroll` ne remonte pas : ecoute en phase de capture.
  document.addEventListener('scroll', function (e) {
    var track = e.target;
    if (!track.hasAttribute || !track.hasAttribute('data-hf-track')) return;
    var current = Math.round(track.scrollLeft / (track.clientWidth || 1));
    track.parentNode.querySelectorAll('[data-hf-dot]').forEach(function (dot, i) {
      dot.style.opacity = i === current ? '1' : '.45';
    });
  }, true);

  /* ── Mot de passe : oeil afficher / masquer ── */
  function svgNode(name, attrs) {
    var node = document.createElementNS('http://www.w3.org/2000/svg', name);
    Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  function eyeIcon() {
    var svg = svgNode('svg', {
      width: 20, height: 20, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
      'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true'
    });
    svg.appendChild(svgNode('path', { d: 'M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z' }));
    svg.appendChild(svgNode('circle', { cx: 12, cy: 12, r: 3 }));
    // Barre oblique, visible seulement quand le mot de passe est affiche.
    svg.appendChild(svgNode('path', { d: 'M3 3l18 18', 'data-hf-slash': '' }));
    return svg;
  }

  function setRevealed(input, btn, shown) {
    input.type = shown ? 'text' : 'password';
    btn.querySelector('[data-hf-slash]').style.display = shown ? '' : 'none';
    btn.setAttribute('aria-label', shown ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
    btn.setAttribute('aria-pressed', shown ? 'true' : 'false');
  }

  function addReveal(input) {
    var wrap = document.createElement('div');
    wrap.style.position = 'relative';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    input.style.paddingRight = '3rem';
    // Une fois affiche, le champ est un champ texte : pas de majuscule ni de correction.
    input.setAttribute('autocapitalize', 'none');
    input.setAttribute('autocorrect', 'off');
    input.spellcheck = false;

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.style.cssText = 'position:absolute;top:0;bottom:0;right:0;width:3rem;display:flex;'
      + 'align-items:center;justify-content:center;color:#6B7280';
    btn.appendChild(eyeIcon());
    setRevealed(input, btn, false);
    // Garde le curseur dans le champ (et le clavier ouvert sur telephone).
    btn.addEventListener('mousedown', function (e) { e.preventDefault(); });
    btn.addEventListener('click', function () { setRevealed(input, btn, input.type === 'password'); });
    wrap.appendChild(btn);
    if (input.form) {
      input.form.addEventListener('submit', function () { setRevealed(input, btn, false); });
    }
  }

  document.querySelectorAll('input[data-hf-password]').forEach(addReveal);

  /* ── Actions declaratives data-hf-* ── */
  function flashCopied(btn) {
    if (!btn.dataset.hfCopyLabel) btn.dataset.hfCopyLabel = btn.textContent;
    btn.textContent = '✓ Copié';
    setTimeout(function () { btn.textContent = btn.dataset.hfCopyLabel; }, 2000);
  }

  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t.closest) return;

    // Clic sur le fond d'une modale (pas sur son contenu) -> fermeture.
    if (t.hasAttribute('data-hf-backdrop')) {
      t.classList.add('hidden');
      return;
    }

    var confirmEl = t.closest('[data-hf-confirm]:not(form)');
    if (confirmEl && !window.confirm(confirmEl.dataset.hfConfirm)) {
      e.preventDefault();
      e.stopImmediatePropagation();
      return;
    }

    var el = t.closest('[data-hf-copy], [data-hf-copy-from]');
    if (el) {
      var text = el.hasAttribute('data-hf-copy')
        ? el.dataset.hfCopy
        : (($(el.dataset.hfCopyFrom) || {}).textContent || '').trim();
      if (navigator.clipboard) navigator.clipboard.writeText(text);
      flashCopied(el);
      return;
    }

    el = t.closest('[data-hf-show], [data-hf-hide], [data-hf-close]');
    if (el) {
      var target;
      if ((target = $(el.dataset.hfShow))) target.classList.remove('hidden');
      if ((target = $(el.dataset.hfHide))) target.classList.add('hidden');
      if ((target = $(el.dataset.hfClose))) target.classList.remove('open');
      return;
    }

    el = t.closest('[data-hf-call]');
    if (el) {
      var name = el.dataset.hfCall;
      if (HF_CALLS.indexOf(name) !== -1 && typeof window[name] === 'function') window[name]();
      return;
    }

    el = t.closest('[data-hf-print]');
    if (el) { window.print(); return; }

    el = t.closest('[data-hf-speak]');
    if (el && window.hfSpeak) { window.hfSpeak(el, el.dataset.hfSpeak); return; }

    el = t.closest('[data-hf-waiting-alert]');
    if (el && window.hfWaitingAlert) { window.hfWaitingAlert(Number(el.dataset.hfWaitingAlert)); }
  });

  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form.hasAttribute('data-hf-confirm') && !window.confirm(form.dataset.hfConfirm)) {
      e.preventDefault();
      return;
    }
    if (form.hasAttribute('data-hf-interest') && window.submitInterest) {
      window.submitInterest(e, form.dataset.hfInterest, form.dataset.hfInterestSfx || '');
    }
  });

  document.addEventListener('change', function (e) {
    var sel = e.target;
    if (sel.hasAttribute && sel.hasAttribute('data-hf-nav-prefix')
        && (sel.value || sel.hasAttribute('data-hf-nav-allow-empty'))) {
      window.location.href = sel.dataset.hfNavPrefix + encodeURIComponent(sel.value);
    }
  });

  /* ── PWA : service worker ── */
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      // Ancien SW enregistre sous /static/ (portee inutile) : on le retire.
      if (navigator.serviceWorker.getRegistrations) {
        navigator.serviceWorker.getRegistrations().then(function (regs) {
          regs.forEach(function (r) { if (/\/static\/$/.test(r.scope)) r.unregister(); });
        });
      }
      navigator.serviceWorker.register('/sw.js', { scope: '/' })
        .catch(function (err) { console.warn('SW registration failed:', err); });
    });
  }
})();
