/* hf-sale-feed.js — messages flottants (/f/<slug>/ et /s/<slug>/ en vente).
 *
 * Interroge GET /f/<slug>/feed/ toutes les 20 s. Seuls de vrais evenements
 * s'affichent. Par salves : trois messages surgissent coup sur coup, restent,
 * montent ensemble et disparaissent, puis 7,5 s d'ecran libre. Les nouveautes
 * (commandes, changements) passent d'abord, chacune revue une fois au plus ; la
 * salve est completee par des faits en cours de la vente (disponible, promo,
 * stock). Masque pendant la saisie d'une commande. Aucune donnee de la visiteuse.
 *
 * F-269 : les bulles ne recouvrent jamais un element cliquable. Le cadre qui les
 * rogne est pose dans une bande libre de l'ecran (rien ne se dessine hors de lui,
 * entree et sortie comprises), masque pendant le defilement, et les messages
 * attendent quand aucune bande n'est libre.
 *
 * Script classique (non differe) : hfSaleFeed doit exister avant Alpine.
 */
(function () {
  'use strict';

  var POLL_MS = 20000;
  var MAX_POLL_MS = 120000;
  var PUSH_MS = 600;          // entre deux lignes d'une salve
  var BURST_MS = 5000;        // duree d'une salve, avant la sortie
  var FADE_MS = 800;          // sortie vers le haut, meme valeur dans le CSS
  var QUIET_MS = 7500;        // ecran libre entre deux salves
  var FIRST_DELAY_MS = 7000;  // page VISIBLE avant le premier message, a l'arrivee (F-270)
  var MAX_ITEMS = 3;
  var QUEUE_MAX = 6;

  var LINE_PX = 46;           // pas d'une ligne (36 px + 10), meme valeur que dans le gabarit
  var GAP_PX = 8;             // marge autour d'un element cliquable
  var COLUMN_LEFT = 10;       // « left » du cadre dans le CSS
  var MIN_WIDTH = 200;        // en dessous, une ligne n'est plus lisible
  var BOTTOM_PX = 56;         // « bottom » habituel du cadre
  var SETTLE_MS = 200;        // fin de defilement
  var WATCH_MS = 200;         // suivi d'une page qui bouge sans defilement
  var RETRY_MS = 500;         // aucune place : on reessaie
  // Tout ce qui se touche, et le bandeau du compte a rebours.
  var CLICKABLE = 'a[href], button, input, select, textarea, label, summary, audio, video, ' +
    '[role="button"], [tabindex]:not([tabindex="-1"]), [\\@click], [x-on\\:click], ' +
    'img[data-hf-gallery], [data-hf-carousel], [data-hf-copy], .hf-top';

  /* La bande libre la plus basse de l'ecran, ou null. */
  function place(boxes, area) {
    var width = area.width;
    var right = COLUMN_LEFT + width;
    // Un petit bouton sur le cote droit : on retrecit au lieu de le contourner.
    boxes.forEach(function (o) {
      var room = o.left - GAP_PX - COLUMN_LEFT;
      if (room >= MIN_WIDTH && o.left < right) width = Math.min(width, room);
    });
    right = COLUMN_LEFT + width;
    var column = boxes.filter(function (o) { return o.right > COLUMN_LEFT && o.left < right; });
    var bottoms = [area.bottom].concat(column.map(function (o) { return o.top - GAP_PX; }))
      .filter(function (b) { return b <= area.bottom; })
      .sort(function (a, b) { return b - a; });
    for (var i = 0; i < bottoms.length; i++) {
      var bottom = bottoms[i];
      var top = column.reduce(function (t, o) {
        return o.top - GAP_PX < bottom ? Math.max(t, o.bottom + GAP_PX) : t;
      }, area.top);
      var lines = Math.min(MAX_ITEMS, Math.floor((bottom - top + 4) / LINE_PX));
      if (lines >= 1) {
        var height = lines * LINE_PX - 4;
        return { top: bottom - height, height: height, width: width };
      }
    }
    return null;
  }

  window.hfSaleFeed = function () {
    var url = '';
    var data = null;
    var known = [];       // textes des messages du releve precedent
    var seen = {};        // commandes deja prises en compte
    var queue = [];       // evenements a montrer (neufs devant, retours derriere)
    var cursor = 0;       // tour des faits qui completent une salve
    var quietUntil = 0;
    var bursting = false;
    var timers = [];      // minuteries de la salve en cours
    var waitTimer = null;
    var pollDelay = POLL_MS;
    var pollTimer = null;
    var orderEntry = false;
    var typing = false;
    var inflight = false;
    var stopped = false;
    var seq = 0;
    var feed = null;      // le cadre .hf-feed
    var scrolling = false;
    var settleTimer = null;
    var watchTimer = null;
    var arrived = false;              // le delai d'arrivee est ecoule
    var arrivalLeft = FIRST_DELAY_MS; // ce qu'il reste a passer page visible
    var arrivalSince = null;
    var arrivalTimer = null;

    /* La ligne telle qu'elle est vraie MAINTENANT, ou null si elle ne l'est plus. */
    function line(entry) {
      if (entry.kind === 'welcome') return { title: entry.title, detail: entry.detail };
      if (entry.kind === 'order') {
        var live = (data.events || []).filter(function (e) { return entry.ids.indexOf(e.id) !== -1; });
        if (!live.length) return null;
        return {
          title: live.length > 1 ? live.length + ' commandes' : live[0].title,
          detail: entry.detail
        };
      }
      var current = data.messages.some(function (m) { return m.text === entry.text; });
      return current ? { title: entry.title, detail: entry.detail } : null;
    }

    /* Complete la salve avec des faits en cours, un article different de preference. */
    function fill(batch) {
      var facts = data.messages;
      var hasOrder = batch.some(function (e) { return e.kind === 'order'; });
      [true, false].forEach(function (distinct) {
        for (var i = 0; i < facts.length && batch.length < MAX_ITEMS; i++) {
          var m = facts[cursor % facts.length];
          cursor += 1;
          if (hasOrder && m.kind === 'orders') continue;
          if (batch.some(function (e) {
            return e.text === m.text || (distinct && e.detail === m.detail);
          })) continue;
          batch.push({ kind: m.kind, title: m.title, detail: m.detail, text: m.text, fact: true });
        }
      });
    }

    return {
      on: false,
      off: false,         // masque pendant une saisie
      parked: false,      // masque : defilement, ou aucune place libre
      leaving: false,     // fondu de fin de salve
      items: [],
      reduced: false,
      lift: 0,

      init: function () {
        var self = this;
        url = this.$el.dataset.feedUrl;
        feed = this.$el.querySelector('.hf-feed');

        var moving = function () {
          scrolling = true;
          self.parked = true;
          clearTimeout(settleTimer);
          settleTimer = setTimeout(function () { scrolling = false; self.reposition(); }, SETTLE_MS);
        };
        // « capture » : les defilements internes (carrousel) comptent aussi.
        window.addEventListener('scroll', moving, { passive: true, capture: true });
        window.addEventListener('touchmove', moving, { passive: true });
        window.addEventListener('wheel', moving, { passive: true });
        window.addEventListener('resize', moving);

        var motion = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
        if (motion) {
          this.reduced = motion.matches;
          if (motion.addEventListener) {
            motion.addEventListener('change', function (e) { self.reduced = e.matches; });
          }
        }

        document.addEventListener('visibilitychange', function () {
          self.arrival();
          self.halt();
          if (!document.hidden) self.poll();
        });
        window.addEventListener('hf-order-entry', function (e) {
          orderEntry = !!e.detail;
          self.hideWhileTyping();
        });
        var field = function (el) {
          return !!el && /^(input|textarea|select)$/i.test(el.tagName || '')
            && !/^(button|submit|checkbox|radio)$/i.test(el.type || '');
        };
        document.addEventListener('focusin', function (e) {
          typing = field(e.target);
          self.hideWhileTyping();
        });
        document.addEventListener('focusout', function () {
          typing = false;
          self.hideWhileTyping();
        });

        // Barre fixe du bas (invitation a installer) : les messages passent au-dessus.
        var measure = function () {
          var bar = document.getElementById('hf-install-banner');
          self.lift = bar ? bar.offsetHeight + 12 : 0;
        };
        if (window.MutationObserver) {
          new MutationObserver(measure).observe(document.body, { childList: true });
        }
        window.addEventListener('resize', measure);

        this.arrival();
        this.poll();
      },

      /* Le delai d'arrivee ne s'ecoule que page visible. */
      arrival: function () {
        var self = this;
        if (arrived) return;
        clearTimeout(arrivalTimer);
        if (arrivalSince !== null) arrivalLeft -= Date.now() - arrivalSince;
        arrivalSince = null;
        if (document.hidden) return;
        arrivalSince = Date.now();
        arrivalTimer = setTimeout(function () { arrived = true; self.next(); }, Math.max(0, arrivalLeft));
      },

      /* Pose le cadre dans une bande libre ; faux (et masque) s'il n'y en a pas. */
      reposition: function () {
        if (scrolling) return false;
        var boxes = [];
        Array.prototype.forEach.call(document.querySelectorAll(CLICKABLE), function (el) {
          if (el.closest('.hf-feed')) return;
          var r = el.getBoundingClientRect();
          if (!r.width || !r.height || r.bottom <= 0 || r.top >= window.innerHeight) return;
          if (window.getComputedStyle(el).visibility === 'hidden') return;
          boxes.push(r);
        });
        var spot = place(boxes, {
          top: 0,
          bottom: window.innerHeight - BOTTOM_PX - this.lift,
          width: Math.min(Math.round(window.innerWidth * 0.84), 320)
        });
        this.parked = !spot;
        if (!spot) return false;
        feed.style.bottom = 'auto';
        feed.style.top = spot.top + 'px';
        feed.style.height = spot.height + 'px';
        feed.style.width = spot.width + 'px';
        return true;
      },

      /* Tant que des messages sont affiches, la place est reverifiee. */
      watch: function () {
        var self = this;
        clearTimeout(watchTimer);
        watchTimer = setTimeout(function () {
          self.reposition();
          if (bursting) self.watch();
        }, WATCH_MS);
      },

      hideWhileTyping: function () {
        var off = orderEntry || typing;
        if (off === this.off) return;
        this.off = off;
        if (off) this.cancel();
        else this.next();
      },

      cancel: function () {
        timers.forEach(clearTimeout);
        timers = [];
        clearTimeout(waitTimer);
        waitTimer = null;
        clearTimeout(watchTimer);
        bursting = false;
        this.leaving = false;
        this.items = [];
      },

      halt: function () {
        clearTimeout(pollTimer);
        this.cancel();
      },

      stop: function () {
        stopped = true;
        this.halt();
        queue = [];
        this.on = false;
      },

      poll: function () {
        var self = this;
        clearTimeout(pollTimer);
        if (stopped || inflight || document.hidden) return;
        inflight = true;
        fetch(url, { cache: 'no-store', credentials: 'omit' })
          .then(function (r) {
            if (r.status === 404) return { state: 'closed' };  // boutique ou vente retiree
            if (!r.ok) throw new Error(r.status);
            return r.json();
          })
          .then(function (d) {
            pollDelay = POLL_MS;
            self.apply(d);
          })
          .catch(function () {
            pollDelay = Math.min(pollDelay * 2, MAX_POLL_MS);  // reseau instable : on espace
          })
          .then(function () {
            inflight = false;
            if (!stopped && !document.hidden) {
              pollTimer = setTimeout(function () { self.poll(); }, pollDelay);
            }
          });
      },

      apply: function (d) {
        if (d.state !== 'live') { this.stop(); return; }
        var first = data === null;
        data = d;
        this.on = true;
        var fresh = [];
        if (first) {
          var welcome = this.welcome();
          if (welcome) fresh.push(welcome);
        }
        (d.events || []).forEach(function (e) {
          if (seen[e.id]) return;
          seen[e.id] = true;
          // Plusieurs commandes du meme article : une seule ligne, comptee.
          var same = fresh.concat(queue).filter(function (q) {
            return q.kind === 'order' && !q.shown && q.detail === e.detail;
          })[0];
          if (same) same.ids.push(e.id);
          else fresh.push({ kind: 'order', ids: [e.id], detail: e.detail });
        });
        if (!first) {
          d.messages.forEach(function (m) {
            // « N commandes » ferait double emploi avec les commandes recentes.
            if (m.kind === 'orders' || known.indexOf(m.text) !== -1) return;
            fresh.push({ kind: m.kind, title: m.title, detail: m.detail, text: m.text });
          });
        }
        known = d.messages.map(function (m) { return m.text; });
        var unseen = queue.filter(function (q) { return !q.shown; }).concat(fresh);
        var replays = queue.filter(function (q) { return q.shown; });
        queue = unseen.concat(replays).slice(0, QUEUE_MAX);
        this.next();
      },

      welcome: function () {
        var key = 'hf_welcome_' + data.shop_key;
        try {
          if (window.sessionStorage.getItem(key)) return null;
          window.sessionStorage.setItem(key, '1');
        } catch (_) { /* stockage indisponible : une fois par chargement */ }
        return { kind: 'welcome', title: 'Bienvenue', detail: 'chez ' + data.shop_name };
      },

      next: function () {
        var self = this;
        if (!arrived || stopped || this.off || document.hidden || bursting || waitTimer || !data) return;
        if (!queue.length && !data.messages.length) return;
        var wait = quietUntil - Date.now();
        if (wait > 0) {
          waitTimer = setTimeout(function () { waitTimer = null; self.next(); }, wait);
          return;
        }
        if (!this.reposition()) {   // aucune place : les messages restent en file
          waitTimer = setTimeout(function () { waitTimer = null; self.next(); }, RETRY_MS);
          return;
        }
        this.burst();
      },

      burst: function () {
        var self = this;
        var batch = [];
        while (queue.length && batch.length < MAX_ITEMS) {
          var entry = queue.shift();
          if (line(entry)) batch.push(entry);   // perime : abandonne
        }
        fill(batch);
        if (!batch.length) return;
        bursting = true;
        this.watch();
        this.push(batch[0]);
        batch.slice(1).forEach(function (entry, i) {
          timers.push(setTimeout(function () { self.push(entry); }, (i + 1) * PUSH_MS));
        });
        timers.push(setTimeout(function () {
          self.leaving = true;
          timers.push(setTimeout(function () { self.end(batch); }, FADE_MS));
        }, BURST_MS));
      },

      push: function (entry) {
        var text = line(entry);
        if (!text) return;
        seq += 1;
        var item = { key: seq, kind: entry.kind, title: text.title, detail: text.detail };
        this.items = this.items.slice(1 - MAX_ITEMS).concat(item);
      },

      end: function (batch) {
        timers = [];
        bursting = false;
        this.leaving = false;
        this.items = [];
        quietUntil = Date.now() + QUIET_MS;
        // Un retour et un seul, apres les evenements jamais montres.
        batch.forEach(function (entry) {
          if (entry.kind !== 'welcome' && !entry.fact && !entry.shown) {
            entry.shown = true;
            queue.push(entry);
          }
        });
        this.next();
      }
    };
  };
})();
