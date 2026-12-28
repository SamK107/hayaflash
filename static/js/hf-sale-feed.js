/* hf-sale-feed.js — messages flottants (/f/<slug>/ et /s/<slug>/ en vente).
 *
 * Interroge GET /f/<slug>/feed/ toutes les 20 s. Seuls de vrais evenements
 * s'affichent : commandes recentes, puis ce qui change pendant la visite (stock
 * bas, prix promo, nouvel article). Par salves : une ligne surgit et pousse les
 * autres (3 au plus), tout disparait au bout de 5 s, puis 10 s d'ecran libre.
 * Chaque evenement revient une fois au plus, s'il est toujours vrai. Masque
 * pendant la saisie d'une commande. Aucune donnee de la visiteuse.
 *
 * Script classique (non differe) : hfSaleFeed doit exister avant Alpine.
 */
(function () {
  'use strict';

  var POLL_MS = 20000;
  var MAX_POLL_MS = 120000;
  var PUSH_MS = 1200;         // entre deux lignes d'une salve
  var BURST_MS = 5000;        // duree d'une salve
  var FADE_MS = 400;          // meme valeur dans le CSS
  var QUIET_MS = 10000;       // ecran libre entre deux salves
  var MAX_ITEMS = 3;
  var QUEUE_MAX = 6;

  window.hfSaleFeed = function () {
    var url = '';
    var data = null;
    var known = [];       // textes des messages du releve precedent
    var seen = {};        // commandes deja prises en compte
    var queue = [];       // evenements a montrer (neufs devant, retours derriere)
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

    /* La ligne telle qu'elle est vraie MAINTENANT, ou null si elle ne l'est plus. */
    function line(entry) {
      if (entry.kind === 'welcome') return { title: entry.title, detail: '' };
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

    return {
      on: false,
      off: false,         // masque pendant une saisie
      leaving: false,     // fondu de fin de salve
      items: [],
      reduced: false,
      lift: 0,

      init: function () {
        var self = this;
        url = this.$el.dataset.feedUrl;

        var motion = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
        if (motion) {
          this.reduced = motion.matches;
          if (motion.addEventListener) {
            motion.addEventListener('change', function (e) { self.reduced = e.matches; });
          }
        }

        document.addEventListener('visibilitychange', function () {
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

        this.poll();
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
        return { kind: 'welcome', title: 'Bienvenue chez ' + data.shop_name, detail: '' };
      },

      next: function () {
        var self = this;
        if (stopped || this.off || document.hidden || bursting || waitTimer || !queue.length) return;
        var wait = quietUntil - Date.now();
        if (wait > 0) {
          waitTimer = setTimeout(function () { waitTimer = null; self.next(); }, wait);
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
        if (!batch.length) return;
        bursting = true;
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
          if (entry.kind !== 'welcome' && !entry.shown) {
            entry.shown = true;
            queue.push(entry);
          }
        });
        this.next();
      }
    };
  };
})();
