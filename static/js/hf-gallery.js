/* Visionneuse plein ecran des photos d'un produit.
 *
 * Ouverture : toucher une image `img[data-hf-gallery]` d'un carrousel
 * `[data-hf-carousel]` (attributs data-large / data-thumb / data-full poses par
 * {% photo_attrs %}, data-view = « Face », « Dos »…).
 *
 * - glisser, miniatures, fleches du clavier : changer de photo ;
 * - pincer ou toucher deux fois : zoom (l'original n'est charge qu'a ce moment) ;
 * - seules la photo affichee, la precedente et la suivante sont chargees ;
 * - le bouton retour du telephone ferme la visionneuse (history API) ;
 * - bouton « Commander » : repris de la page (meme prix, meme etat).
 * Aucun script inline (CSP), aucune bibliotheque. */
(function () {
  'use strict';

  var MAX_ZOOM = 4;
  var DOUBLE_TAP_ZOOM = 2.5;
  var viewer = null; // etat de la visionneuse ouverte

  function el(tag, css, attrs) {
    var node = document.createElement(tag);
    if (css) node.style.cssText = css;
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  function button(label, text, css) {
    var b = el('button', 'border:0;cursor:pointer;color:#fff;font-family:inherit;' + css,
      { type: 'button', 'aria-label': label });
    b.textContent = text;
    return b;
  }

  /* ── Bouton « Commander » : l'etat vient de la page ── */
  function saleOver(end) {
    var time = Date.parse(end || '');
    return !isNaN(time) && time <= Date.now();
  }

  function orderCta(source) {
    var card = source.closest('.product-card');
    if (card) { // page de la vente : on reprend le bouton de la carte du produit
      var zone = card.querySelector('[id^="order-cta-"]');
      var end = document.getElementById('hf-sale-end');
      if (end && saleOver(end.dataset.end)) return { label: 'Vente terminée' };
      if (!zone) return null;
      var pageButton = zone.querySelector('button');
      if (pageButton) {
        return {
          label: pageButton.textContent.replace(/\s+/g, ' ').trim(),
          run: function () { pageButton.click(); }
        };
      }
      return { label: zone.textContent.replace(/\s+/g, ' ').trim() };
    }
    var info = document.querySelector('[data-hf-order-cta]'); // page de commande
    if (!info) return null;
    var state = info.dataset.hfOrderCta;
    if (state === 'ended' || saleOver(info.dataset.end)) return { label: 'Vente terminée' };
    if (state === 'soldout') return { label: 'Épuisé' };
    if (state !== 'order') return { label: 'Vente pas encore ouverte' };
    return {
      label: info.dataset.label,
      run: function () {
        var form = document.querySelector('[data-hf-order-form]');
        if (!form) return;
        form.scrollIntoView({ behavior: 'smooth', block: 'start' });
        var first = form.querySelector('input:not([type=hidden])');
        if (first) first.focus({ preventScroll: true });
      }
    };
  }

  function renderCta() {
    var cta = orderCta(viewer.source);
    var b = viewer.cta;
    b.style.display = cta ? 'block' : 'none';
    if (!cta) return;
    if (b.textContent !== cta.label) b.textContent = cta.label;
    b.disabled = !cta.run;
    b.style.background = cta.run ? '#FF4D2E' : '#374151';
    b.style.cursor = cta.run ? 'pointer' : 'default';
  }

  /* ── Zoom ── */
  function currentImage() { return viewer.images[viewer.index]; }

  function applyZoom() {
    var img = currentImage();
    var z = viewer.zoom;
    var maxX = img.clientWidth * (z.scale - 1) / 2;
    var maxY = img.clientHeight * (z.scale - 1) / 2;
    z.x = Math.max(-maxX, Math.min(maxX, z.x));
    z.y = Math.max(-maxY, Math.min(maxY, z.y));
    img.style.transform = z.scale > 1
      ? 'translate(' + z.x + 'px,' + z.y + 'px) scale(' + z.scale + ')' : '';
    img.style.cursor = z.scale > 1 ? 'grab' : 'zoom-in';
    // Zoomee, la photo se deplace ; sinon le doigt fait defiler les photos.
    viewer.track.style.overflowX = z.scale > 1 ? 'hidden' : 'auto';
    viewer.track.style.touchAction = z.scale > 1 ? 'none' : 'pan-x';
  }

  function loadOriginal(img) {
    var full = img.dataset.full;
    if (!full || img.dataset.fullRequested) return;
    img.dataset.fullRequested = '1';
    var loader = new Image();
    loader.onload = function () { img.src = full; };
    loader.src = full;
  }

  function setZoom(scale, x, y) {
    scale = Math.max(1, Math.min(MAX_ZOOM, scale));
    viewer.zoom = { scale: scale, x: scale > 1 ? x : 0, y: scale > 1 ? y : 0 };
    if (scale > 1) loadOriginal(currentImage());
    applyZoom();
  }

  /* Double toucher : zoom sur le point touche, ou retour a la taille normale. */
  function toggleZoom(clientX, clientY) {
    if (viewer.zoom.scale > 1) { setZoom(1, 0, 0); return; }
    var box = currentImage().getBoundingClientRect();
    var k = DOUBLE_TAP_ZOOM - 1;
    setZoom(DOUBLE_TAP_ZOOM,
      (box.left + box.width / 2 - clientX) * k,
      (box.top + box.height / 2 - clientY) * k);
  }

  function distance(t) {
    return Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  }

  function bindGestures(track) {
    var pinch = null;
    var drag = null;
    var lastTap = 0;

    track.addEventListener('touchstart', function (e) {
      if (e.touches.length === 2) {
        pinch = { distance: distance(e.touches), scale: viewer.zoom.scale };
        drag = null;
        e.preventDefault();
      } else if (viewer.zoom.scale > 1) {
        drag = { x: e.touches[0].clientX - viewer.zoom.x, y: e.touches[0].clientY - viewer.zoom.y };
      }
    }, { passive: false });

    track.addEventListener('touchmove', function (e) {
      if (pinch && e.touches.length === 2) {
        e.preventDefault();
        setZoom(pinch.scale * distance(e.touches) / pinch.distance, viewer.zoom.x, viewer.zoom.y);
      } else if (drag && e.touches.length === 1) {
        e.preventDefault();
        viewer.zoom.x = e.touches[0].clientX - drag.x;
        viewer.zoom.y = e.touches[0].clientY - drag.y;
        applyZoom();
      }
    }, { passive: false });

    track.addEventListener('touchend', function (e) {
      if (e.touches.length < 2) pinch = null;
      if (!e.touches.length) drag = null;
    });

    // Un « click » arrive pour la souris comme pour un toucher sans glissement.
    track.addEventListener('click', function (e) {
      if (e.target.tagName !== 'IMG') return;
      var now = Date.now();
      if (now - lastTap < 350) {
        toggleZoom(e.clientX, e.clientY);
        lastTap = 0;
      } else {
        lastTap = now;
      }
    });

    track.addEventListener('mousedown', function (e) {
      if (viewer.zoom.scale <= 1) return;
      e.preventDefault();
      var start = { x: e.clientX - viewer.zoom.x, y: e.clientY - viewer.zoom.y };
      function move(ev) {
        if (!viewer) return;
        viewer.zoom.x = ev.clientX - start.x;
        viewer.zoom.y = ev.clientY - start.y;
        applyZoom();
      }
      function up() {
        document.removeEventListener('mousemove', move);
        document.removeEventListener('mouseup', up);
      }
      document.addEventListener('mousemove', move);
      document.addEventListener('mouseup', up);
    });
  }

  /* ── Navigation ── */
  function loadAround(index) {
    [index - 1, index, index + 1].forEach(function (i) {
      var img = viewer.images[i];
      if (img && !img.getAttribute('src')) img.src = img.dataset.large;
    });
  }

  function select(index) {
    if (viewer.zoom.scale > 1) setZoom(1, 0, 0);
    viewer.index = index;
    loadAround(index);
    if (viewer.images.length < 2) return;
    var view = viewer.views[index];
    viewer.counter.textContent = (index + 1) + ' / ' + viewer.images.length + (view ? ' · ' + view : '');
    viewer.thumbs.forEach(function (thumb, i) {
      var on = i === index;
      thumb.style.borderColor = on ? '#FF4D2E' : 'transparent';
      thumb.style.opacity = on ? '1' : '.6';
      if (on) {
        thumb.setAttribute('aria-current', 'true');
        thumb.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      } else {
        thumb.removeAttribute('aria-current');
      }
    });
  }

  function go(index) {
    index = Math.max(0, Math.min(viewer.images.length - 1, index));
    select(index);
    viewer.track.scrollLeft = index * viewer.track.clientWidth;
  }

  /* ── Construction ── */
  function build(source) {
    var carousel = source.closest('[data-hf-carousel]') || source.parentNode;
    var photos = Array.prototype.slice.call(carousel.querySelectorAll('img[data-hf-gallery]'));
    var many = photos.length > 1;

    var root = el('div',
      'position:fixed;inset:0;z-index:9999;background:#000;color:#fff;display:flex;flex-direction:column;'
      + 'padding:env(safe-area-inset-top,0px) 0 env(safe-area-inset-bottom,0px);',
      { role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Photos du produit', 'data-hf-viewer': '' });

    var bar = el('div', 'display:flex;align-items:center;justify-content:space-between;padding:8px 12px;gap:12px;');
    var counter = el('span', 'font-size:14px;font-weight:700;', { 'aria-live': 'polite', 'data-hf-viewer-counter': '' });
    var close = button('Fermer les photos', '✕',
      'width:44px;height:44px;border-radius:50%;background:rgba(255,255,255,.18);font-size:20px;margin-left:auto;');
    close.addEventListener('click', function () { requestClose(); });
    if (many) bar.appendChild(counter);
    bar.appendChild(close);

    var stage = el('div', 'position:relative;flex:1;min-height:0;');
    var track = el('div',
      'display:flex;height:100%;overflow-x:auto;overflow-y:hidden;scroll-snap-type:x mandatory;'
      + 'scrollbar-width:none;overscroll-behavior:contain;touch-action:pan-x;', { 'data-hf-viewer-track': '' });
    var images = [];
    var views = [];
    photos.forEach(function (photo) {
      var slide = el('div', 'flex:0 0 100%;height:100%;overflow:hidden;scroll-snap-align:start;scroll-snap-stop:always;');
      var img = el('img', 'width:100%;height:100%;object-fit:contain;user-select:none;cursor:zoom-in;',
        { alt: photo.alt, draggable: 'false' });
      img.dataset.large = photo.dataset.large || photo.currentSrc || photo.src;
      img.dataset.full = photo.dataset.full || '';
      slide.appendChild(img);
      track.appendChild(slide);
      images.push(img);
      views.push(photo.dataset.view || '');
    });
    stage.appendChild(track);

    var thumbs = [];
    if (many && window.matchMedia('(hover: hover)').matches) { // ordinateur : fleches
      [['Photo précédente', '‹', -1, 'left'], ['Photo suivante', '›', 1, 'right']].forEach(function (a) {
        var b = button(a[0], a[1], 'position:absolute;top:50%;margin-top:-24px;' + a[3] + ':12px;width:48px;height:48px;'
          + 'border-radius:50%;background:rgba(255,255,255,.18);font-size:28px;line-height:1;');
        b.addEventListener('click', function () { go(viewer.index + a[2]); });
        stage.appendChild(b);
      });
    }

    root.appendChild(bar);
    root.appendChild(stage);

    if (many) {
      var strip = el('div', 'display:flex;gap:8px;overflow-x:auto;padding:8px 12px;flex-shrink:0;', { 'data-hf-viewer-thumbs': '' });
      var inner = el('div', 'display:flex;gap:8px;margin:0 auto;');
      photos.forEach(function (photo, i) {
        var b = button('Voir la photo ' + (i + 1) + (views[i] ? ', ' + views[i] : ''), '',
          'width:56px;height:56px;padding:0;flex-shrink:0;border:2px solid transparent;border-radius:8px;overflow:hidden;background:#111;');
        var img = el('img', 'width:100%;height:100%;object-fit:cover;display:block;', { alt: '' });
        img.src = photo.dataset.thumb || photo.currentSrc || photo.src;
        b.appendChild(img);
        b.addEventListener('click', function () { go(i); });
        inner.appendChild(b);
        thumbs.push(b);
      });
      strip.appendChild(inner);
      root.appendChild(strip);
    }

    var cta = button('', '', 'margin:4px 12px 12px;padding:14px;border-radius:12px;font-size:15px;font-weight:700;flex-shrink:0;');
    cta.removeAttribute('aria-label'); // le texte du bouton suffit
    cta.setAttribute('data-hf-viewer-cta', '');
    cta.addEventListener('click', function () {
      var state = orderCta(viewer.source);
      if (state && state.run) requestClose(state.run);
      else renderCta();
    });
    root.appendChild(cta);

    var timer = null;
    track.addEventListener('scroll', function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        if (!viewer || viewer.zoom.scale > 1) return;
        var index = Math.round(track.scrollLeft / (track.clientWidth || 1));
        if (index !== viewer.index) select(index);
      }, 60);
    });
    bindGestures(track);

    return {
      source: source, root: root, track: track, images: images, views: views, thumbs: thumbs,
      counter: counter, cta: cta, close: close, index: photos.indexOf(source),
      zoom: { scale: 1, x: 0, y: 0 }, after: null, closing: false
    };
  }

  function open(source) {
    if (viewer) return;
    viewer = build(source);
    document.body.appendChild(viewer.root);
    viewer.overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    renderCta();
    // Le stock ou la fin de vente peuvent changer pendant que les photos sont ouvertes.
    viewer.refresh = setInterval(renderCta, 2000);
    go(viewer.index);
    viewer.close.focus();
    // Une entree d'historique : « retour » ferme la visionneuse, pas la page.
    history.pushState({ hfViewer: true }, '');
  }

  /* Toute fermeture passe par l'historique, pour consommer l'entree ajoutee. */
  function requestClose(after) {
    if (!viewer || viewer.closing) return;
    viewer.closing = true;
    viewer.after = typeof after === 'function' ? after : null;
    history.back();
  }

  function destroy() {
    var closed = viewer;
    viewer = null;
    clearInterval(closed.refresh);
    closed.root.remove();
    document.body.style.overflow = closed.overflow;
    if (closed.after) closed.after();
    else if (closed.source.isConnected) closed.source.focus({ preventScroll: true });
  }

  window.addEventListener('popstate', function () {
    if (viewer) destroy();
  });

  window.addEventListener('resize', function () {
    if (viewer) go(viewer.index);
  });

  document.addEventListener('click', function (e) {
    var img = e.target.closest && e.target.closest('img[data-hf-gallery]');
    if (img) open(img);
  });

  document.addEventListener('keydown', function (e) {
    if (!viewer) {
      var t = e.target;
      if ((e.key === 'Enter' || e.key === ' ') && t.matches && t.matches('img[data-hf-gallery]')) {
        e.preventDefault();
        open(t);
      }
      return;
    }
    if (e.key === 'Escape') { e.preventDefault(); requestClose(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); go(viewer.index - 1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); go(viewer.index + 1); }
    else if (e.key === 'Tab') { // le focus reste dans la visionneuse
      var items = Array.prototype.filter.call(viewer.root.querySelectorAll('button'), function (b) {
        return !b.disabled && b.offsetParent !== null;
      });
      var first = items[0];
      var last = items[items.length - 1];
      var focused = e.target; // l'element qui a le focus recoit la touche
      var inside = viewer.root.contains(focused);
      if (e.shiftKey && (!inside || focused === first)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (!inside || focused === last)) { e.preventDefault(); first.focus(); }
    }
  });
})();
