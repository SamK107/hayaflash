/**
 * HayaFlash — Composants Alpine.js globaux
 * Charge via base.html : <script src="{% static 'js/hf-components.js' %}"></script>
 */

// ---------------------------------------------------------------------------
// countdown(endTimeISO)
// Usage: x-data="countdown('2026-07-05T18:00:00+00:00')" x-init="init()"
// ---------------------------------------------------------------------------
function countdown(endTimeISO) {
  return {
    end: new Date(endTimeISO),
    now: new Date(),
    _interval: null,
    init() {
      this._interval = setInterval(() => { this.now = new Date(); }, 1000);
    },
    destroy() {
      if (this._interval) clearInterval(this._interval);
    },
    get diff() {
      return Math.max(0, this.end - this.now);
    },
    get remaining() {
      const d = this.diff;
      const h = Math.floor(d / 3600000);
      const m = Math.floor((d % 3600000) / 60000);
      const s = Math.floor((d % 60000) / 1000);
      return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
    },
    get isOver()   { return this.diff === 0; },
    get isUrgent() { return this.diff > 0 && this.diff < 300000; }, // < 5 min
  };
}

// ---------------------------------------------------------------------------
// toasts()
// Usage: x-data="toasts()" sur un wrapper global
// API: $dispatch('hf-toast', { msg: '...', type: 'success'|'error'|'info'|'warning' })
// ---------------------------------------------------------------------------
function toasts() {
  return {
    items: [],
    init() {
      window.addEventListener('hf-toast', (e) => {
        this.add(e.detail.msg, e.detail.type || 'info');
      });
    },
    add(msg, type = 'info') {
      const id = Date.now() + Math.random();
      const colors = {
        success: 'bg-green-600',
        error:   'bg-red-600',
        warning: 'bg-amber-500',
        info:    'bg-gray-800',
      };
      this.items.push({ id, msg, color: colors[type] || colors.info });
      setTimeout(() => this.remove(id), 4000);
    },
    remove(id) {
      this.items = this.items.filter(t => t.id !== id);
    },
  };
}

// ---------------------------------------------------------------------------
// hfRoot() -- composant racine de base.html (<html x-data="hfRoot()">).
// Fusionne toasts() + onlineStatus() en appelant LES DEUX init() : l'ancien
// x-data="{ ...toasts(), ...onlineStatus() }" gardait seulement le init() du
// dernier objet etale -> l'ecouteur hf-toast n'etait jamais pose et aucun
// message Django ne s'affichait (constate le 26/09, sprint gouvernance B).
// ---------------------------------------------------------------------------
function hfRoot() {
  const t = toasts();
  const o = onlineStatus();
  return {
    ...t,
    ...o,
    init() {
      t.init.call(this);
      o.init.call(this);
    },
  };
}

// ---------------------------------------------------------------------------
// quantityPicker(initial, max)
// ---------------------------------------------------------------------------
function quantityPicker(initial = 1, max = 99) {
  return {
    qty: initial,
    max,
    inc() { if (this.qty < this.max) this.qty++; },
    dec() { if (this.qty > 1) this.qty--; },
  };
}

// ---------------------------------------------------------------------------
// gpsCapture()
// ---------------------------------------------------------------------------
function gpsCapture() {
  return {
    status: 'idle',   // idle | loading | success | error
    lat: null,
    lng: null,
    accuracy: null,
    capture() {
      if (!navigator.geolocation) { this.status = 'error'; return; }
      this.status = 'loading';
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          this.lat      = pos.coords.latitude;
          this.lng      = pos.coords.longitude;
          this.accuracy = Math.round(pos.coords.accuracy);
          this.status   = 'success';
        },
        () => { this.status = 'error'; },
        { timeout: 10000, maximumAge: 60000 }
      );
    },
    get statusText() {
      const map = {
        idle:    '',
        loading: 'Localisation en cours...',
        success: `Position capturée (±${this.accuracy}m)`,
        error:   'Position non disponible — saisissez votre adresse',
      };
      return map[this.status] || '';
    },
  };
}

// ---------------------------------------------------------------------------
// onlineStatus()
// ---------------------------------------------------------------------------
function onlineStatus() {
  return {
    online: navigator.onLine,
    init() {
      window.addEventListener('online',  () => { this.online = true; });
      window.addEventListener('offline', () => { this.online = false; });
    },
  };
}

// ---------------------------------------------------------------------------
// Identifiant d'envoi d'une commande (F-247).
// Tant qu'aucun succes n'est recu, reappuyer sur « Commander » pour la meme
// commande (vente, produit, numero) reprend le MEME identifiant : le serveur
// renvoie alors la commande deja creee au lieu d'en creer une seconde.
// La quantite n'est pas dans la cle : une baisse de stock ou le tiroir rouvert
// la changent sans que la cliente le veuille.
// Garde en localStorage (autre onglet, navigateur integre ferme) le temps d'une
// vente.
// ---------------------------------------------------------------------------
const HF_ORDER_TTL_MS = 3 * 3600 * 1000;
const hfOrderIds = {};

function hfOrderKey(saleId, productId, phone) {
  // 8 derniers chiffres : « 70 00 00 00 » et « +223 70000000 » sont le meme numero.
  return 'hf-order:' + [saleId, productId, String(phone).replace(/[^0-9]/g, '').slice(-8)].join(':');
}

function hfOrderRequestId(key) {
  let entry = hfOrderIds[key];
  if (!entry) {
    try { entry = JSON.parse(localStorage.getItem(key)); } catch (e) { /* stockage refuse */ }
  }
  if (!entry || Date.now() - entry.at > HF_ORDER_TTL_MS) {
    entry = { id: 'hf-' + Date.now() + '-' + Math.random().toString(36).slice(2), at: Date.now() };
  }
  hfOrderIds[key] = entry;
  try { localStorage.setItem(key, JSON.stringify(entry)); } catch (e) { /* stockage refuse */ }
  return entry.id;
}

// Succes recu : la prochaine commande identique est une nouvelle commande.
function hfOrderDone(key) {
  delete hfOrderIds[key];
  try { localStorage.removeItem(key); } catch (e) { /* stockage refuse */ }
}

// Envoie la commande. Si le serveur rend une commande deja ANNULEE (reponse
// perdue puis annulation), la cliente veut commander a nouveau : un seul renvoi
// avec un nouvel identifiant. `data` vaut null si la reponse est illisible.
async function hfPostOrder(key, url, headers, payload) {
  const send = async () => {
    const res = await fetch(url, {
      method: 'POST',
      headers,
      body: JSON.stringify({ ...payload, client_request_id: hfOrderRequestId(key) }),
    });
    return { res, data: await res.json().catch(() => null) };
  };
  let answer = await send();
  const data = answer.data;
  if (answer.res.ok && data && data.already_exists && data.status === 'cancelled') {
    hfOrderDone(key);
    answer = await send();
  }
  // Succes illisible : l'identifiant est garde, le reappui ne doublera pas la commande.
  if (answer.res.ok && answer.data) hfOrderDone(key);
  return answer;
}

// Meme plafond que le serveur (MAX_AUDIO_BASE64_LENGTH).
const HF_AUDIO_MAX_BASE64 = 2000000;
const HF_VOICE_TOO_LONG = 'Votre message vocal est trop long. Enregistrez-en un plus court ou écrivez votre adresse.';

// Message d'erreur d'une commande. `res` absent : aucune reponse recue. `data` null :
// reponse illisible. Le reseau n'est mis en cause que sans reponse du serveur.
function hfOrderErrorMessage(res, data) {
  if (!res) {
    return "Votre commande n'est pas confirmée. Vérifiez votre connexion, puis appuyez de nouveau sur Commander.";
  }
  if (res.status === 413) return HF_VOICE_TOO_LONG;
  if (res.status >= 500) {
    return 'Un problème est survenu de notre côté. Votre commande est peut-être déjà enregistrée. '
      + 'Réessayez dans un instant. (erreur ' + res.status + ')';
  }
  if (res.ok) {
    return 'Votre commande est peut-être déjà enregistrée. Appuyez de nouveau sur Commander : '
      + 'elle ne sera pas comptée deux fois. (erreur ' + res.status + ')';
  }
  const first = data ? Object.values(data).flat()[0] : '';
  if (first) return String(first);
  if (res.status === 429) return 'Trop de tentatives. Patientez une minute, puis réessayez.';
  return "Votre commande n'a pas pu être envoyée. Rechargez la page, puis réessayez. (erreur " + res.status + ')';
}

// Message quand la commande deja recue ne correspond pas a ce qui est affiche.
function hfOrderNotice(data, qty) {
  if (!data || !data.already_exists || !data.quantity || data.quantity === qty) return '';
  return 'Une commande de ' + data.quantity + ' avait déjà été reçue : rien n’a été ajouté.';
}

// ---------------------------------------------------------------------------
// clientOrderForm(config)
// Usage: x-data="clientOrderForm({ flashSaleId, productId, shareRef,
//        trackingSource, price, maxQty, apiUrl })" sur le wrapper englobant
//        le <form> ET le bloc de confirmation (le scope Alpine doit couvrir
//        les deux, la confirmation ne fait pas partie du <form>).
// Poste en JSON vers /api/v1/orders/ (seul endpoint qui cree reellement une
// commande - voir orders/api.py::api_v1_orders_create). Un <form
// method="POST"> classique vers /order/ echoue toujours en 405 (cette vue
// est @require_GET) : voir Phase 10.0.
// ---------------------------------------------------------------------------
function clientOrderForm(config) {
  const cfg = config || {};
  return {
    submitting: false,
    submitted: false,
    submitError: '',
    orderResult: null,
    orderNotice: '',
    qty: 1,
    maxQty: cfg.maxQty || 99,
    inc() { if (this.qty < this.maxQty) this.qty++; },
    dec() { if (this.qty > 1) this.qty--; },
    ...gpsCapture(),
    get total() {
      const price = Number(cfg.price) || 0;
      return (price * this.qty).toLocaleString('fr-FR') + ' FCFA';
    },
    async submitOrder() {
      if (this.submitting) return;
      this.submitError = '';
      this.orderNotice = '';

      const name = (this.$refs.customerName?.value || '').trim();
      const phone = (this.$refs.customerPhone?.value || '').trim();
      const address = (this.$refs.deliveryAddress?.value || '').trim();
      const notes = (this.$refs.deliveryNotes?.value || '').trim();

      if (!name || !phone || !address) {
        this.submitError = 'Merci de renseigner votre nom, votre téléphone et votre adresse.';
        return;
      }

      const payload = {
        flash_sale_id: cfg.flashSaleId,
        product_id: cfg.productId,
        name,
        phone,
        quantity: this.qty,
        address_text: address,
        delivery_notes: notes,
        s: new URLSearchParams(window.location.search).get('s') || '',
      };
      if (this.lat) payload.latitude = this.lat;
      if (this.lng) payload.longitude = this.lng;
      if (this.accuracy) payload.geo_accuracy = this.accuracy;
      if (this.status === 'success') payload.geo_method = 'gps';
      if (cfg.shareRef) payload.ref = cfg.shareRef;
      if (cfg.trackingSource) payload.src = cfg.trackingSource;

      this.submitting = true;
      try {
        const orderKey = hfOrderKey(cfg.flashSaleId, cfg.productId, phone);
        const answer = await hfPostOrder(
          orderKey, cfg.apiUrl, { 'Content-Type': 'application/json' }, payload,
        );
        const res = answer.res;
        const data = answer.data;
        if (!res.ok || !data) {
          this.submitError = hfOrderErrorMessage(res, data);
          window.dispatchEvent(new CustomEvent('hf-toast', {
            detail: { msg: this.submitError, type: 'error' },
          }));
          return;
        }
        this.orderNotice = hfOrderNotice(data, this.qty);
        if (this.orderNotice) this.qty = data.quantity;
        this.orderResult = data;
        this.submitted = true;
        if (window.hfInstallInvite) window.hfInstallInvite('buyer', { delay: 2500 });
        window.dispatchEvent(new CustomEvent('hf-toast', {
          detail: { msg: 'Commande envoyée !', type: 'success' },
        }));
      } catch (e) {
        this.submitError = hfOrderErrorMessage(null, null);
      } finally {
        this.submitting = false;
      }
    },
  };
}

// ---------------------------------------------------------------------------
// imagePreview()
// Usage: x-data="imagePreview()" sur le wrapper du champ file
// ---------------------------------------------------------------------------
function imagePreview() {
  return {
    preview: null,
    onChange(event) {
      const file = event.target.files[0];
      this.preview = file ? URL.createObjectURL(file) : null;
    },
    clear() {
      this.preview = null;
    },
  };
}
