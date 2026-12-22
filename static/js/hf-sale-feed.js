/* hf-sale-feed.js — fil de vente anime (/f/<slug>/ et /s/<slug>/ en vente).
 *
 * Interroge GET /f/<slug>/feed/ toutes les 20 s et fait defiler ses messages
 * (textes construits par analytics.services.sale_feed). Pause quand l'onglet
 * est cache, un seul message sans mouvement si prefers-reduced-motion.
 *
 * Toast de bienvenue : une fois par session et par boutique. Le numero connu de
 * CET appareil (window.hfBuyer, hf-live-pulse.js) est masque ici, dans le
 * navigateur : il n'est envoye a aucun serveur.
 *
 * Script classique (non differe) : hfSaleFeed doit exister avant Alpine.
 */
(function () {
  'use strict';

  var POLL_MS = 20000;
  var MAX_POLL_MS = 120000;
  var STALE_MS = 90000;      // au-dela, des messages non rafraichis ne sont plus montres
  var SPAWN_MS = 3000;       // un nouveau message ; une pastille reste VISIBLE x SPAWN_MS = 12 s
  var VISIBLE = 4;           // quatre pastilles au plus ; la cinquieme s'efface en sortant
  var REDUCED_MS = 6000;
  var WELCOME_MS = 4500;

  /* "+223 76 12 34 87" -> "76******87" ; "" si le numero national est douteux. */
  window.hfSaleFeedMask = function (phone, countries) {
    var digits = String(phone || '').replace(/[\s().\-\/_]/g, '');
    var international = /^(\+|00)/.test(digits);
    digits = digits.replace(/^(\+|00)/, '');
    if (!/^\d+$/.test(digits)) return '';
    var country = (countries || []).filter(function (c) {
      return digits.indexOf(c.code) === 0
        && (international || digits.length === c.code.length + c.length);
    })[0];
    if (international && (!country || digits.length !== country.code.length + country.length)) return '';
    if (country) digits = digits.slice(country.code.length);
    if (digits.length < 8 || digits.length > 10) return '';
    return digits.slice(0, 2) + '******' + digits.slice(-2);
  };

  /* 100 -> "1 h 40" ; 35 -> "35 min". */
  function duration(minutes) {
    var h = Math.floor(minutes / 60);
    var m = minutes % 60;
    if (!h) return m + ' min';
    return h + ' h' + (m ? ' ' + (m < 10 ? '0' : '') + m : '');
  }

  /* window.hfBuyer vient d'un script differe : il peut arriver apres Alpine. */
  function whenReady(fn) {
    if (window.hfBuyer || document.readyState === 'complete') fn();
    else document.addEventListener('DOMContentLoaded', fn, { once: true });
  }

  window.hfSaleFeed = function () {
    var url = '';
    var data = null;
    var deadline = 0;
    var lastOk = 0;
    var pollDelay = POLL_MS;
    var pollTimer = null;
    var spawnTimer = null;
    var welcomeTimer = null;
    var rotating = false;
    var inflight = false;
    var stopped = false;
    var cursor = 0;
    var seq = 0;

    return {
      on: false,
      items: [],
      welcome: '',
      paused: false,
      reduced: false,
      lift: 0,

      init: function () {
        var self = this;
        url = this.$el.dataset.feedUrl;
        this.paused = document.hidden;

        var motion = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;
        if (motion) {
          this.reduced = motion.matches;
          if (motion.addEventListener) {
            motion.addEventListener('change', function (e) { self.reduced = e.matches; });
          }
        }

        document.addEventListener('visibilitychange', function () {
          self.paused = document.hidden;
          self.halt();
          if (!document.hidden) {
            self.items = [];
            self.welcome = '';
            self.poll();
          }
        });

        // Barre fixe du bas (invitation a installer) : le fil se place au-dessus.
        var measure = function () {
          var bar = document.getElementById('hf-install-banner');
          self.lift = bar ? bar.offsetHeight + 12 : 0;
        };
        if (window.MutationObserver) {
          new MutationObserver(measure).observe(document.body, { childList: true });
        }
        window.addEventListener('resize', measure);

        whenReady(function () { self.poll(); });
      },

      halt: function () {
        clearTimeout(pollTimer);
        clearTimeout(spawnTimer);
        clearTimeout(welcomeTimer);
        rotating = false;
      },

      stop: function () {
        stopped = true;
        this.halt();
        this.on = false;
        this.items = [];
        this.welcome = '';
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
        lastOk = Date.now();
        deadline = lastOk + d.seconds_left * 1000;
        // Un message devenu faux (stock, prix) quitte l'ecran sans attendre.
        var current = d.messages.map(function (m) { return m.text; });
        this.items = this.items.filter(function (m) {
          return m.kind === 'time' || current.indexOf(m.text) !== -1;
        });
        this.on = true;
        if (document.hidden) return;
        if (first) this.greet();
        else if (!rotating && !this.welcome) this.rotate();
      },

      greet: function () {
        var self = this;
        var key = 'hf_welcome_' + data.shop_key;
        try {
          if (window.sessionStorage.getItem(key)) { this.rotate(); return; }
          window.sessionStorage.setItem(key, '1');
        } catch (_) { /* stockage indisponible : une fois par chargement */ }
        var buyer = window.hfBuyer && window.hfBuyer.load();
        var masked = buyer ? window.hfSaleFeedMask(buyer.phone, data.countries) : '';
        this.welcome = masked ? 'Bienvenue ' + masked + '…' : 'Bienvenue chez ' + data.shop_name;
        welcomeTimer = setTimeout(function () {
          self.welcome = '';
          self.rotate();
        }, WELCOME_MS);
      },

      rotate: function () {
        var self = this;
        clearTimeout(spawnTimer);
        rotating = true;
        var left = (deadline - Date.now()) / 1000;
        if (left <= 0) { this.stop(); return; }
        if (Date.now() - lastOk > STALE_MS) this.items = [];
        else this.spawn(Math.floor(left / 60));
        spawnTimer = setTimeout(function () { self.rotate(); }, this.reduced ? REDUCED_MS : SPAWN_MS);
      },

      spawn: function (minutes) {
        var list = data.messages.slice();
        if (data.time_template && minutes >= 1) {
          list.splice(1, 0, {
            id: 'time',
            kind: 'time',
            text: data.time_template.replace('{time}', duration(minutes)),
            title: (minutes > 60 ? data.time_title : data.time_title_short).replace('{time}', duration(minutes)),
            detail: data.time_detail,
            image: ''
          });
        }
        var kept = this.reduced ? [] : this.items.filter(function (m) {
          m.age += 1;
          return m.age <= VISIBLE;
        });
        var previous = this.items.length ? this.items[this.items.length - 1].id : null;
        for (var i = 0; i < list.length; i++) {
          var next = list[cursor % list.length];
          cursor += 1;
          // Jamais deux fois le meme message, ni deux fois la meme photo, a l'ecran.
          if (kept.some(function (m) {
            if (m.age >= VISIBLE) return false;  // en train de disparaitre
            return m.id === next.id || (next.image && m.image === next.image);
          })) continue;
          if (this.reduced && list.length > 1 && next.id === previous) continue;
          seq += 1;
          kept.push({
            key: seq, id: next.id, kind: next.kind, text: next.text,
            title: next.title, detail: next.detail, image: next.image, age: 0
          });
          break;
        }
        this.items = kept;
      }
    };
  };
})();
