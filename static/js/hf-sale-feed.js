/* hf-sale-feed.js — bulles d'evenements (/f/<slug>/ et /s/<slug>/ en vente).
 *
 * Interroge GET /f/<slug>/feed/ toutes les 20 s. Une bulle ne signale qu'un
 * CHANGEMENT depuis le releve precedent (commande, stock bas, prix,
 * nouvel article) : une seule a la fois, 3,5 s, au moins 10 s entre deux, a
 * sa place reservee dans le haut de page. Textes construits par
 * analytics.services.sale_feed : rien n'est invente ici.
 *
 * Bienvenue : une fois par session et par boutique. Le numero connu de CET
 * appareil (window.hfBuyer, hf-live-pulse.js) est masque ici, dans le
 * navigateur : il n'est envoye a aucun serveur.
 *
 * Script classique (non differe) : hfSaleFeed doit exister avant Alpine.
 */
(function () {
  'use strict';

  var POLL_MS = 20000;
  var MAX_POLL_MS = 120000;
  var SHOW_MS = 3500;        // duree d'une bulle
  var GAP_MS = 10000;        // silence minimal entre deux bulles
  var QUEUE_MAX = 3;         // au-dela, les evenements les moins utiles sont abandonnes
  var PRIORITY = { stock: 0, orders: 1, promo: 2, product: 3 };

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

  /* window.hfBuyer vient d'un script differe : il peut arriver apres Alpine. */
  function whenReady(fn) {
    if (window.hfBuyer || document.readyState === 'complete') fn();
    else document.addEventListener('DOMContentLoaded', fn, { once: true });
  }

  window.hfSaleFeed = function () {
    var url = '';
    var data = null;
    var known = [];            // textes du releve precedent
    var queue = [];
    var quietUntil = 0;
    var pollDelay = POLL_MS;
    var pollTimer = null;
    var hideTimer = null;
    var nextTimer = null;
    var inflight = false;
    var stopped = false;
    var seq = 0;

    return {
      bubble: null,

      init: function () {
        var self = this;
        url = this.$el.dataset.feedUrl;
        document.addEventListener('visibilitychange', function () {
          self.halt();
          if (!document.hidden) self.poll();
        });
        whenReady(function () { self.poll(); });
      },

      halt: function () {
        clearTimeout(pollTimer);
        clearTimeout(hideTimer);
        clearTimeout(nextTimer);
        nextTimer = null;
        queue = [];
        this.bubble = null;
      },

      stop: function () {
        stopped = true;
        this.halt();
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
        var current = d.messages.map(function (m) { return m.text; });
        var still = function (m) { return current.indexOf(m.text) !== -1; };
        if (first) {
          known = current;
          if (!document.hidden) this.greet();
          return;
        }
        var fresh = d.messages.filter(function (m) { return known.indexOf(m.text) === -1; });
        known = current;
        // Un evenement devenu faux (stock, prix) n'est plus montre.
        queue = queue.filter(still).concat(fresh)
          .sort(function (a, b) { return PRIORITY[a.kind] - PRIORITY[b.kind]; })
          .slice(0, QUEUE_MAX);
        if (this.bubble && this.bubble.kind !== 'welcome' && !still(this.bubble)) this.hide();
        this.next();
      },

      greet: function () {
        var key = 'hf_welcome_' + data.shop_key;
        try {
          if (window.sessionStorage.getItem(key)) return;
          window.sessionStorage.setItem(key, '1');
        } catch (_) { /* stockage indisponible : une fois par chargement */ }
        var buyer = window.hfBuyer && window.hfBuyer.load();
        var masked = buyer ? window.hfSaleFeedMask(buyer.phone, data.countries) : '';
        this.show({
          kind: 'welcome',
          title: masked ? 'Bienvenue ' + masked + '…' : 'Bienvenue chez ' + data.shop_name,
          detail: '', image: '', text: ''
        });
      },

      show: function (message) {
        var self = this;
        seq += 1;
        this.bubble = {
          key: seq, kind: message.kind, title: message.title,
          detail: message.detail, image: message.image, text: message.text
        };
        hideTimer = setTimeout(function () { self.hide(); }, SHOW_MS);
      },

      hide: function () {
        clearTimeout(hideTimer);
        this.bubble = null;
        quietUntil = Date.now() + GAP_MS;
        this.next();
      },

      next: function () {
        var self = this;
        if (stopped || this.bubble || nextTimer || document.hidden || !queue.length) return;
        var wait = quietUntil - Date.now();
        if (wait > 0) {
          nextTimer = setTimeout(function () { nextTimer = null; self.next(); }, wait);
          return;
        }
        this.show(queue.shift());
      }
    };
  };
})();
