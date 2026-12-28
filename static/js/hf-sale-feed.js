/* hf-sale-feed.js — bulles flottantes (/f/<slug>/ et /s/<slug>/ en vente).
 *
 * Interroge GET /f/<slug>/feed/ toutes les 20 s. Seuls de vrais evenements
 * montent a l'ecran : commandes recentes, puis ce qui change pendant la visite
 * (stock bas, prix promo, nouvel article). Une bulle toutes les 5 s au plus, trois
 * a l'ecran, masquees pendant la saisie d'une commande. Rien a signaler : rien.
 * Le mouvement est en CSS (hf-sale-feed.css). Aucune donnee de la visiteuse.
 *
 * Script classique (non differe) : hfSaleFeed doit exister avant Alpine.
 */
(function () {
  'use strict';

  var POLL_MS = 20000;
  var MAX_POLL_MS = 120000;
  var SPAWN_MS = 5000;        // une nouvelle bulle toutes les 5 s au plus
  var LIFE_MS = 14500;        // duree de la montee (meme valeur dans le CSS)
  var REDUCED_LIFE_MS = 4500; // sans mouvement : une seule bulle, puis rien
  var MAX_ITEMS = 3;
  var QUEUE_MAX = 6;

  window.hfSaleFeed = function () {
    var url = '';
    var data = null;
    var known = [];       // textes des messages du releve precedent
    var seen = {};        // commandes deja montrees
    var queue = [];
    var lastSpawn = -SPAWN_MS;
    var pollDelay = POLL_MS;
    var pollTimer = null;
    var spawnTimer = null;
    var orderEntry = false;
    var typing = false;
    var inflight = false;
    var stopped = false;
    var seq = 0;

    return {
      on: false,
      off: false,         // masque pendant une saisie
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

        // Barre fixe du bas (invitation a installer) : les bulles passent au-dessus.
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
        if (off) {
          clearTimeout(spawnTimer);
          spawnTimer = null;
          this.items = [];
        } else {
          this.next();
        }
      },

      halt: function () {
        clearTimeout(pollTimer);
        clearTimeout(spawnTimer);
        spawnTimer = null;
        this.items = [];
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
        var current = d.messages.map(function (m) { return m.text; });
        // Un message devenu faux (stock, prix) n'est plus montre.
        var still = function (m) {
          return m.kind === 'order' || m.kind === 'welcome' || current.indexOf(m.text) !== -1;
        };
        var fresh = (d.events || []).filter(function (e) { return !seen[e.id]; });
        fresh.forEach(function (e) { seen[e.id] = true; });
        if (first) {
          var welcome = this.welcome();
          if (welcome) fresh.unshift(welcome);
        } else {
          fresh = fresh.concat(d.messages.filter(function (m) {
            // « N commandes » ferait double emploi avec les commandes recentes.
            return m.kind !== 'orders' && known.indexOf(m.text) === -1;
          }));
        }
        known = current;
        queue = queue.filter(still).concat(fresh).slice(-QUEUE_MAX);
        this.items = this.items.filter(still);
        this.next();
      },

      welcome: function () {
        var key = 'hf_welcome_' + data.shop_key;
        try {
          if (window.sessionStorage.getItem(key)) return null;
          window.sessionStorage.setItem(key, '1');
        } catch (_) { /* stockage indisponible : une fois par chargement */ }
        return {
          kind: 'welcome', title: 'Bienvenue', detail: 'chez ' + data.shop_name,
          image: '', text: ''
        };
      },

      next: function () {
        var self = this;
        if (stopped || this.off || document.hidden || spawnTimer || !queue.length) return;
        var wait = lastSpawn + SPAWN_MS - Date.now();
        if (wait > 0) {
          spawnTimer = setTimeout(function () { spawnTimer = null; self.next(); }, wait);
          return;
        }
        this.spawn(queue.shift());
        this.next();
      },

      spawn: function (message) {
        var self = this;
        seq += 1;
        var key = seq;
        lastSpawn = Date.now();
        var item = {
          key: key, kind: message.kind, title: message.title,
          detail: message.detail, image: message.image, text: message.text
        };
        this.items = (this.reduced ? [] : this.items.slice(1 - MAX_ITEMS)).concat(item);
        setTimeout(function () {
          self.items = self.items.filter(function (m) { return m.key !== key; });
        }, this.reduced ? REDUCED_LIFE_MS : LIFE_MS);
      }
    };
  };
})();
