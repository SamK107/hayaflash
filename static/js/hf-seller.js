/* HayaFlash — pages vendeur (formulaires, Publication rapide, paiement).
 *
 * Charge par flash_sales/create.html, products/product_form.html,
 * products/quick_publish.html et subscriptions/payment_pending.html. Ex-scripts
 * inline deplaces ici pour la CSP (GOVERNANCE_SECURITE.md categorie 4). Les
 * composants Alpine restent des fonctions globales (x-data="audioRec(...)").
 */

/* ── Envoi de formulaire avec fichier capture hors <input> ──
 * <form data-hf-file-fallback="champ" data-hf-file-var="__hfXxx"> : si le
 * navigateur n'a pas pu injecter la photo dans l'input (DataTransfer absent,
 * iOS < 15), le composant Alpine la garde dans window[data-hf-file-var] ; on
 * poste alors le formulaire en fetch avec ce fichier. */
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('form[data-hf-file-fallback]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      var file = window[form.dataset.hfFileVar];
      if (!file) return;
      e.preventDefault();
      var fd = new FormData(form);
      fd.set(form.dataset.hfFileFallback, file, file.name);
      fetch(form.action || window.location.pathname, { method: 'POST', body: fd })
        .then(function (r) {
          if (r.redirected) { window.location.href = r.url; return null; }
          return r.text();
        })
        .then(function (html) {
          if (!html) return;
          document.open(); document.write(html); document.close();
        })
        .catch(function () {
          if (!form.dataset.hfSent) return;  // formulaire sans data-hf-once : inchange
          hfReleaseForm(form);
          hfToastError(HF_CUT);
        });
    });
  });
});

/* ── Paiement en attente : recharge toutes les 10 s ── */
document.addEventListener('DOMContentLoaded', function () {
  var el = document.querySelector('[data-hf-autoreload]');
  if (el) setTimeout(function () { location.reload(); }, Number(el.dataset.hfAutoreload) || 10000);
});

/* Composant Alpine audioRec(fieldName) — enregistreur micro générique */
function audioRec(fieldName) {
  return {
    recording: false,
    hasAudio: false,
    audioUrl: null,
    mediaRecorder: null,
    chunks: [],
    elapsed: 0,
    _timer: null,
    fieldName: fieldName,
    init() { lucide.createIcons(); },
    formatTime(s) {
      const m = Math.floor(s/60);
      const sec = s % 60;
      return (m<10?'0':'')+m+':'+(sec<10?'0':'')+sec;
    },
    async start() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        alert('Votre appareil ne supporte pas l\'enregistrement audio.'); return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        this.chunks = [];
        this.elapsed = 0;
        const mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : 'audio/ogg';
        this.mediaRecorder = new MediaRecorder(stream, { mimeType });
        this.mediaRecorder.ondataavailable = e => { if (e.data.size > 0) this.chunks.push(e.data); };
        this.mediaRecorder.onstop = () => {
          stream.getTracks().forEach(t => t.stop());
          const blob = new Blob(this.chunks, { type: mimeType });
          this.audioUrl = URL.createObjectURL(blob);
          this.hasAudio = true;
          /* Injecter dans le <input type="file"> caché */
          const ext = mimeType.includes('webm') ? 'webm' : 'ogg';
          const file = new File([blob], 'vocal-' + Date.now() + '.' + ext, { type: mimeType });
          try {
            const dt = new DataTransfer();
            dt.items.add(file);
            this.$refs.audioInput.files = dt.files;
          } catch(e) {
            console.warn('DataTransfer audio not supported');
          }
          lucide.createIcons();
        };
        this.mediaRecorder.start();
        this.recording = true;
        this._timer = setInterval(() => this.elapsed++, 1000);
        lucide.createIcons();
      } catch(err) {
        alert('Micro inaccessible : ' + (err.message || err.name));
      }
    },
    stop() {
      if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
        this.mediaRecorder.stop();
      }
      clearInterval(this._timer);
      this.recording = false;
    },
    clear() {
      this.hasAudio = false;
      this.audioUrl = null;
      this.chunks = [];
      this.$refs.audioInput.value = '';
      lucide.createIcons();
    }
  };
}

/* ── Nouveau produit sans ecrire (products/_simple_fields.html, lot E) ── */

// Groupe de tailles a montrer : un enfant a ses propres tailles.
function hfSizeGroup(group, forWhom) {
  if (forWhom !== 'Enfant') return group || '';
  if (group === 'lettres' || group === 'pantalon') return 'enfant';
  return group === 'pointure' ? 'enfant_pointure' : (group || '');
}

// Famille et type choisis -> ce qui a un sens (le type prime sur la famille).
function hfApplies(families, familyCode, typeCode) {
  const family = (families || []).find(f => f.code === familyCode);
  const type = family && family.types.find(t => t.code === typeCode);
  const rules = type || family || {};
  return { forWhom: !!rules.for_whom, colors: !!rules.colors, sizes: (type && type.sizes) || '' };
}

function simpleProduct() {
  return {
    family: '',
    type: '',
    forWhom: '',
    state: '',
    more: false,
    families: [],
    init() {
      const data = document.getElementById('hf-simple-catalog');
      this.families = data ? JSON.parse(data.textContent).families : [];
      const checked = name => (this.$el.querySelector(`input[name="${name}"]:checked`) || {}).value || '';
      this.family = checked('family');
      this.type = checked('article_type');
      this.forWhom = checked('for_whom');
      this.state = checked('state');
      const more = this.$el.querySelector('[data-more]');
      this.more = !!more && more.dataset.more === '1';
    },
    get applies() {
      return hfApplies(this.families, this.family, this.type);
    },
    get sizeGroup() {
      return hfSizeGroup(this.applies.sizes, this.applies.forWhom ? this.forWhom : '');
    },
    pickFamily(value) {
      this.family = value;
      this.type = '';
      this.$el.closest('.hf-simple').querySelectorAll('input[name="article_type"], input[name="sizes"]')
        .forEach(input => { input.checked = false; });
    },
    pick(field, value) {
      this[field] = value;
      // « Autre » : le champ Nom s'ouvre.
      if (field === 'type' && value === 'Autre') this.more = true;
    },
    // Un choix facultatif se retire en le touchant une seconde fois.
    untap(input, field) {
      if (this[field] === input.value) {
        input.checked = false;
        this[field] = '';
      } else {
        this[field] = input.value;
      }
    },
  };
}

/* <form data-hf-once> : un seul envoi, meme si on touche deux fois le bouton.
 * En capture : passe avant l'envoi en fetch de data-hf-file-fallback. */
function hfToastError(msg) {
  window.dispatchEvent(new CustomEvent('hf-toast', { detail: { msg: msg, type: 'error' } }));
}

// Rend le bouton a nouveau actif.
function hfReleaseForm(form) {
  delete form.dataset.hfSent;
  form.querySelectorAll('[type=submit]').forEach(b => { b.removeAttribute('aria-disabled'); b.style.opacity = ''; });
}

document.addEventListener('submit', function (e) {
  const form = e.target;
  if (!form.hasAttribute || !form.hasAttribute('data-hf-once')) return;
  const offline = navigator.onLine === false;
  if (offline) hfToastError('Pas de connexion. Vérifie ton réseau puis réessaie.');
  if (offline || form.dataset.hfSent) {
    e.preventDefault();
    e.stopImmediatePropagation();
    return;
  }
  form.dataset.hfSent = '1';
  form.querySelectorAll('[type=submit]').forEach(b => { b.setAttribute('aria-disabled', 'true'); b.style.opacity = '0.6'; });
}, true);

const HF_CUT = 'Connexion coupée. Vérifie ton réseau et ta vente avant de réessayer.';

// Reseau coupe pendant l'envoi.
window.addEventListener('offline', function () {
  document.querySelectorAll('form[data-hf-once]').forEach(form => {
    if (!form.dataset.hfSent) return;
    hfReleaseForm(form);
    hfToastError(HF_CUT);
  });
});

// Retour arriere du navigateur : la page restauree doit pouvoir renvoyer.
window.addEventListener('pageshow', function () {
  document.querySelectorAll('form[data-hf-once]').forEach(hfReleaseForm);
});

/* ── Publication rapide (products/quick_publish.html) ── */
function quickPublishApp() {
  const cfg = (document.getElementById('qp-config') || {}).dataset || {};
  // Lot E : mode simple par defaut quand le reglage est actif (catalogue fourni).
  const catalogEl = document.getElementById('qp-simple-config');
  const catalog = catalogEl ? JSON.parse(catalogEl.textContent) : null;
  const toNumber = v => (v === '' || v === null || v === undefined ? null : Number(v));
  return {
    simple: cfg.simple === '1',
    advanced: cfg.simple !== '1',
    liveSale: cfg.live === '1',
    rows: [],
    dragOver: false,
    uploadingCount: 0,
    loading: false,
    message: '',
    messageType: 'success',
    showDiscount: false,
    showStock: false,
    discountPercent: 10,
    defaultStock: 10,
    duplicateFromId: '',
    lastFamily: (catalog && catalog.selected) || '',  // preselection d'une nouvelle ligne

    // URLs d'API posees par le template sur <div id="qp-config" data-*> (CSP :
    // aucune interpolation Django dans le JS).
    apiCatalogUrl: cfg.catalogUrl,
    apiBulkUpdateUrl: cfg.bulkUpdateUrl,
    priceConfirms: {},
    apiBulkUploadUrl: cfg.bulkUploadUrl,
    apiPreviewImagesUrl: cfg.previewImagesUrl,
    apiAddImageUrl: cfg.addImageUrl,
    apiAssignImageUrl: cfg.assignImageUrl,
    apiDuplicateUrl: cfg.duplicateUrl,
    apiArchiveProductUrl: cfg.archiveProductUrl,
    apiDeleteProductUrl: cfg.deleteProductUrl,
    showArchived: false,
    saleDetailUrl: cfg.saleDetailUrl,
    pendingUploadRow: null,
    pendingAddRow: null,
    maxPhotos: null,   // limite du plan par produit (null = pas de limite)
    preview: null,     // envoi groupe en attente de confirmation

    get selectedCount() {
      return this.rows.filter(r => r.selected).length;
    },

    // Mode simple (lot E) : lignes en vente qu'on a decochees « En vente ».
    get removedRows() {
      if (!this.simple || this.advanced) return [];
      return this.rows.filter(r => !r.selected && r.inSale && r.linkActive);
    },

    // Mode simple : une ligne n'est a publier que si la publication changerait
    // quelque chose (apres « Publier » puis retour, rien n'est a renvoyer).
    editState(row) {
      return JSON.stringify([row.price, row.promo_price, row.stock, row.display_order, row.sp, row.op]
        .map(v => String(v ?? '')));
    },

    get publishCount() {
      const pending = !this.simple ? this.selectedCount : this.rows.filter(r => r.selected
        && (r.isNew || !r.inSale || !r.linkActive || this.editState(r) !== r.loadedState)).length;
      return pending + this.removedRows.length;
    },

    get publishLabel() {
      if (this.simple && !this.publishCount) return this.selectedCount ? 'Tout est publié' : 'Publier 0 produit(s)';
      return !this.selectedCount && this.removedRows.length
        ? 'Publier' : `Publier ${this.selectedCount} produit(s)`;
    },

    csrfToken() {
      const m = document.cookie.match(/csrftoken=([^;]+)/);
      return m ? m[1] : '';
    },

    async init() {
      // Retour arriere apres « Publier » : la page restauree reste sur
      // « Publication... ». On la recharge (relancer creerait des doublons).
      if (this.simple) {
        window.addEventListener('pageshow', e => { if (e.persisted && this.loading) location.reload(); });
      }
      await this.loadCatalog();
    },

    // lucide.createIcons() (templates/base.html) ne tourne qu'au chargement
    // initial de la page et apres un swap htmx -- cette page n'utilise pas
    // htmx pour sa grille (Alpine seul), donc toute icone ajoutee/mise a
    // jour dynamiquement (lignes chargees en async, nouvelle ligne, bascule
    // masque/actif...) restait une balise <i> vide, invisible. On force
    // une passe lucide apres chaque mutation qui ajoute ou change une icone.
    refreshIcons() {
      this.$nextTick(() => { if (window.lucide) lucide.createIcons(); });
    },

    async loadCatalog() {
      try {
        const url = this.apiCatalogUrl + (this.showArchived
          ? (this.apiCatalogUrl.includes('?') ? '&' : '?') + 'include_archived=1'
          : '');
        const res = await fetch(url, { headers: { 'Accept': 'application/json' }, cache: 'no-store' });
        if (!res.ok) throw new Error('Erreur de chargement du catalogue.');
        const data = await res.json();
        const existingByProductId = {};
        (data.flash_sale_products || []).forEach(fsp => { existingByProductId[fsp.product.id] = fsp; });

        this.maxPhotos = data.max_photos;
        this.rows = (data.catalog || []).map(p => {
          const link = existingByProductId[p.id];
          return {
            key: 'p' + p.id,
            isNew: false,
            product_id: p.id,
            name: p.name,
            price: parseFloat(p.price),
            image_url: (p.media && p.media[0]) ? p.media[0].file_url : null,
            photo_count: (p.media || []).filter(m => m.media_type === 'image' && m.file_url).length,
            pendingPhotos: [],
            // Mode simple : un produit retire de la vente reste decoche.
            selected: !!link && (!this.simple || link.is_active),
            linkActive: !!link && link.is_active,
            linkPromo: link && link.promo_price ? parseFloat(link.promo_price) : null,
            linkOrder: link ? link.display_order : 0,
            promo_price: link && link.promo_price ? parseFloat(link.promo_price) : null,
            stock: p.stock_available,
            loadedStock: p.stock_available,
            display_order: link ? link.display_order : 0,
            isActive: p.is_active,
            inSale: !!link,
          };
        });
        this.rows.forEach(r => { this.prepareSimple(r); r.loadedState = this.editState(r); });
        this.refreshIcons();
      } catch (e) {
        this.setMessage(e.message || 'Erreur de chargement.', 'error');
      }
    },

    addBlankRow(overrides) {
      const row = Object.assign({
        key: 'new' + Date.now() + Math.random(),
        isNew: true,
        product_id: null,
        name: '',
        price: 0,
        image_url: null,
        photo_count: 0,
        pendingPhotos: [],  // {file, role} : le produit n'existe pas encore,
        // les photos partent apres sa creation (cf. publish()).
        selected: true,
        promo_price: null,
        stock: this.advanced ? 0 : 1,
        display_order: 0,
        isActive: true,
      }, overrides || {});
      this.prepareSimple(row);
      this.rows.unshift(row);
      this.refreshIcons();
      return row;
    },

    /* ── Mode simple (lot E) : « Prix » = ce que la cliente paie, « Ancien
     * prix » = ce qui est barre. row.price / row.promo_price restent les seules
     * valeurs envoyees ; row.sp / row.op sont la saisie simple. */
    prepareSimple(row) {
      if (!this.simple) return;
      if (!row.choices) {
        row.choices = { family: this.lastFamily, type: '', for_whom: '', colors: [], sizes: [], state: '', brand: '' };
        row.more = false;
        row.error = '';
      }
      this.syncSimple(row);
    },

    // Prix a enregistrer pour la saisie simple d'une ligne.
    simplePrices(row) {
      const paid = toNumber(row.sp);
      if (!row.isNew) {
        return { price: row.price, promo: paid === null || paid === row.price ? null : paid };
      }
      const old = toNumber(row.op);
      if (old === null) return { price: paid || 0, promo: null };
      // Ancien prix sans prix : rien de publiable (jamais l'ancien prix facturé).
      return paid === null ? { price: 0, promo: null } : { price: old, promo: paid };
    },

    // Grille avancee -> saisie simple (la saisie est gardee si rien n'a change).
    syncSimple(row) {
      if (row.sp !== undefined) {
        const same = this.simplePrices(row);
        if (same.price === row.price && same.promo === (row.promo_price || null)) return;
      }
      const promo = toNumber(row.promo_price) || null;
      row.sp = promo !== null ? promo : (row.price || '');
      row.op = promo !== null && row.price > promo ? row.price : '';
    },

    applySimple(row) {
      const next = this.simplePrices(row);
      row.price = next.price;
      row.promo_price = next.promo;
      row.error = '';
    },

    setSimplePrice(row, value) {
      row.sp = value;
      this.applySimple(row);
      if (!row.isNew) row.op = toNumber(value) !== null && Number(value) < row.price ? row.price : '';
    },

    setOldPrice(row, value) {
      row.op = value;
      this.applySimple(row);
    },

    setAdvanced(value) {
      this.advanced = value;
      if (!value) this.rows.forEach(r => this.syncSimple(r));
      this.refreshIcons();
    },

    // Vente en cours : le prix d'un produit deja en vente est fige (F-192).
    priceFrozen(row) {
      return this.liveSale && !!row.inSale;
    },

    stepStock(row, delta) {
      row.error = '';
      row.stock = Math.max(0, (Number(row.stock) || 0) + delta);
    },

    chooseFamily(row, value) {
      this.lastFamily = value;
      if (row.choices.family === value) return;  // retoucher n'efface rien
      row.choices.family = value;
      row.choices.type = '';
      row.choices.sizes = [];
      row.error = '';
      this.refreshIcons();
    },

    rowApplies(row) {
      return hfApplies(catalog && catalog.families, row.choices.family, row.choices.type);
    },

    toggleColor(row, color) {
      const colors = row.choices.colors;
      row.choices.colors = colors.includes(color) ? colors.filter(c => c !== color) : colors.concat(color);
    },

    // « Pour qui » et couleurs sans objet pour ce type ne partent pas.
    sentChoices(row) {
      const applies = this.rowApplies(row);
      return Object.assign({}, row.choices, {
        for_whom: applies.forWhom ? row.choices.for_whom : '',
        colors: applies.colors ? row.choices.colors : [],
      });
    },

    chooseType(row, value) {
      row.choices.type = value;
      row.choices.sizes = [];
      row.error = '';
      if (value === 'Autre') row.more = true;
    },

    toggleChoice(row, field, value) {
      row.choices[field] = row.choices[field] === value ? '' : value;
      if (field === 'for_whom') row.choices.sizes = [];
    },

    toggleSize(row, size) {
      const sizes = row.choices.sizes;
      row.choices.sizes = sizes.includes(size) ? sizes.filter(s => s !== size) : sizes.concat(size);
    },

    rowSizeGroup(row) {
      const applies = this.rowApplies(row);
      return hfSizeGroup(applies.sizes, applies.forWhom ? row.choices.for_whom : '');
    },

    simpleError(row) {
      if (row.isNew && !row.name.trim() && !row.choices.type) return 'Choisis le type d\'article.';
      const paid = toNumber(row.sp);
      // Prix vide ou 0 : la cliente paierait le prix catalogue sans qu'on le voie.
      if (!this.priceFrozen(row) && !(paid > 0)) return 'Mets le prix.';
      if (!row.isNew) return '';
      const old = toNumber(row.op);
      if (old !== null && old <= paid) return 'L\'ancien prix doit être plus grand que le prix.';
      if (!(Number(row.stock) > 0)) return 'Mets la quantité.';
      return '';
    },

    checkSimple(selected) {
      this.rows.forEach(r => { r.error = ''; });
      selected.forEach(r => { r.error = this.simpleError(r); });
      const wrong = selected.find(r => r.error);
      if (!wrong) return true;
      this.setMessage(wrong.error, 'error');
      this.showRowError();
      return false;
    },

    // Refus du serveur : chaque message sur sa ligne (`sent` = ordre d'envoi).
    showServerErrors(sent, errors) {
      const shown = ['choices', 'price', 'sale_locked', 'stock_changed'];
      (errors || []).forEach(e => {
        if (sent[e.index] && shown.includes(e.code)) sent[e.index].error = e.error;
      });
      this.showRowError();
    },

    // Fait defiler jusqu'a la premiere ligne en erreur.
    showRowError() {
      const row = this.rows.find(r => r.error);
      if (!row) return;
      this.$nextTick(() => {
        const el = document.querySelector(`[data-row-key="${row.key}"]`);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    },

    removeRow(idx) {
      // Ligne pas encore publiee (aucun produit cree cote serveur) : simple
      // retrait local, rien a synchroniser.
      this.rows.splice(idx, 1);
    },

    async archiveRow(idx) {
      const row = this.rows[idx];
      if (row.isNew) { this.removeRow(idx); return; }
      if (!confirm(`Masquer « ${row.name} » ? Il n'apparaitra plus dans cette liste (ni dans les prochaines ventes) mais rien n'est supprime -- vous pourrez le reafficher via « Voir les produits masqués ».`)) return;

      try {
        const res = await fetch(this.apiArchiveProductUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
          body: JSON.stringify({ product_id: row.product_id, is_active: false }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erreur pendant le masquage.');
        this.rows.splice(idx, 1);
        this.setMessage(`« ${row.name} » masqué.`, 'success');
      } catch (e) {
        this.setMessage(e.message, 'error');
      }
    },

    async reactivateRow(idx) {
      const row = this.rows[idx];
      try {
        const res = await fetch(this.apiArchiveProductUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
          body: JSON.stringify({ product_id: row.product_id, is_active: true }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erreur pendant la réactivation.');
        row.isActive = true;
        this.refreshIcons();
        this.setMessage(`« ${row.name} » réaffiché.`, 'success');
      } catch (e) {
        this.setMessage(e.message, 'error');
      }
    },

    async deleteRow(idx) {
      const row = this.rows[idx];
      if (row.isNew) { this.removeRow(idx); return; }
      const simpleView = this.simple && !this.advanced;
      if (!confirm(simpleView
        ? `Supprimer définitivement « ${row.name} » ? Impossible de revenir en arrière.`
        : `Supprimer définitivement « ${row.name} » ? Cette action est irréversible. Si ce produit a déjà été vendu, la suppression sera refusée -- utilisez plutôt « masquer » dans ce cas.`)) return;

      try {
        const res = await fetch(this.apiDeleteProductUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
          body: JSON.stringify(Object.assign({ product_id: row.product_id }, simpleView ? { simple: true } : {})),
        });
        if (res.status === 409) {
          const data = await res.json();
          this.setMessage(data.detail, 'warning');
          return;
        }
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          throw new Error(data.detail || 'Erreur pendant la suppression.');
        }
        this.rows.splice(idx, 1);
        this.setMessage(`« ${row.name} » supprimé.`, 'success');
      } catch (e) {
        this.setMessage(e.message, 'error');
      }
    },

    async toggleShowArchived() {
      this.showArchived = !this.showArchived;
      await this.loadCatalog();
    },

    toggleAll(checked) {
      this.rows.forEach(r => { r.selected = checked; });
    },

    applyDiscount() {
      const factor = 1 - (this.discountPercent || 0) / 100;
      this.rows.filter(r => r.selected).forEach(r => {
        r.promo_price = Math.max(0, Math.round(r.price * factor));
      });
      this.showDiscount = false;
    },

    applyDefaultStock() {
      this.rows.filter(r => r.selected).forEach(r => {
        r.stock = this.defaultStock;
      });
      this.showStock = false;
    },

    openRowFilePicker(row) {
      this.pendingUploadRow = row;
      this.$refs.rowFileInput.click();
    },

    // Envoie une photo (reduite si elle est lourde) ; leve en cas de refus.
    async sendPhoto(url, productId, file, role) {
      const photo = window.hfShrinkPhoto ? await window.hfShrinkPhoto(file) : file;
      const formData = new FormData();
      formData.append('file', photo, photo.name || file.name);
      formData.append('product_id', productId);
      if (role) formData.append('role', role);
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'X-CSRFToken': this.csrfToken() },
        body: formData,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || 'Erreur pendant l\'envoi de la photo.');
      const row = this.rows.find(r => r.product_id === data.product_id);
      if (row) {
        row.image_url = data.primary_url;
        row.photo_count = data.photo_count;
      }
      return data;
    },

    // Bouton sur la vignette : remplace la photo principale.
    async uploadRowImage(file) {
      const row = this.pendingUploadRow;
      this.pendingUploadRow = null;
      if (!file || !row) return;

      if (row.isNew) {
        // Produit pas encore cree : photo gardee en memoire jusqu'a publish().
        row.pendingPhotos.splice(0, 1, { file, role: '' });
        row.image_url = URL.createObjectURL(file);
        return;
      }
      if (!row.product_id) return;
      try {
        await this.sendPhoto(this.apiAssignImageUrl, row.product_id, file);
        this.setMessage('Photo principale mise à jour.', 'success');
      } catch (e) {
        this.setMessage(e.message, 'error');
      }
    },

    // Bouton « + » : ajoute a la galerie.
    photoCount(row) {
      return row.isNew ? row.pendingPhotos.length : row.photo_count;
    },

    galleryFull(row) {
      return this.maxPhotos !== null && this.photoCount(row) >= this.maxPhotos;
    },

    openAddPicker(row) {
      this.pendingAddRow = row;
      this.$refs.addFileInput.click();
    },

    async addPhotos(fileList) {
      const row = this.pendingAddRow;
      this.pendingAddRow = null;
      const files = Array.from(fileList || []);
      if (!row || !files.length) return;
      const room = this.maxPhotos === null ? files.length : Math.max(0, this.maxPhotos - this.photoCount(row));
      const kept = files.slice(0, room);
      const dropped = files.slice(room).map(f => f.name);
      const refused = [];
      if (row.isNew) {
        kept.forEach(file => row.pendingPhotos.push({ file, role: '' }));
        if (!row.image_url && kept.length) row.image_url = URL.createObjectURL(kept[0]);
      } else {
        for (const file of kept) {
          try {
            await this.sendPhoto(this.apiAddImageUrl, row.product_id, file);
          } catch (e) {
            refused.push(`${file.name} (${e.message})`);
          }
        }
      }
      const parts = [`${kept.length - refused.length} photo(s) ajoutée(s)`];
      if (dropped.length) parts.push(`écartée(s), limite de ${this.maxPhotos} photos par produit : ${dropped.join(', ')}`);
      if (refused.length) parts.push(`refusée(s) : ${refused.join(', ')}`);
      this.setMessage(parts.join(' · ') + '.', dropped.length || refused.length ? 'warning' : 'success');
    },

    // Envoi groupe : on demande une proposition, rien n'est envoye avant
    // la confirmation dans l'apercu.
    async handleFiles(fileList) {
      const files = Array.from(fileList || []).filter(f => (f.type || '').startsWith('image/'));
      if (files.length === 0) return;
      const productOrder = this.rows.filter(r => !r.isNew && r.product_id).map(r => r.product_id);
      try {
        const res = await fetch(this.apiPreviewImagesUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
          body: JSON.stringify({ filenames: files.map(f => f.name), product_order: productOrder }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erreur pendant la préparation des photos.');
        this.maxPhotos = data.max_photos;
        this.preview = {
          products: data.products,
          lines: data.assignments.map(a => ({
            key: 'l' + a.index,
            file: files[a.index],
            url: URL.createObjectURL(files[a.index]),
            filename: a.filename,
            target: a.product_id ? String(a.product_id) : 'new',
            role: a.role,
            mode: 'add',
            newName: a.new_name,
            how: a.match_kind === 'name' ? 'Reconnue par son nom'
              : a.match_kind === 'position' ? 'Placée selon l\'ordre des lignes'
              : 'À vérifier',
          })),
        };
        this.refreshIcons();
      } catch (e) {
        this.setMessage(e.message, 'error');
      }
    },

    previewProduct(line) {
      return this.preview && this.preview.products.find(p => String(p.id) === line.target);
    },

    // {cle de ligne: raison} pour les photos qui ne partiront pas.
    previewExcluded() {
      const excluded = {};
      if (!this.preview) return excluded;
      const counts = {};
      const replaced = {};
      this.preview.lines.forEach(line => {
        if (line.target === 'skip') return;
        const product = this.previewProduct(line);
        if (product && line.mode === 'replace' && product.photo_count > 0) {
          if (replaced[line.target]) excluded[line.key] = 'Une autre photo remplace déjà la principale de ce produit.';
          replaced[line.target] = true;
          return;
        }
        const group = product ? line.target : 'new:' + (line.newName || line.key);
        if (!(group in counts)) counts[group] = product ? product.photo_count : 0;
        if (this.maxPhotos !== null && counts[group] >= this.maxPhotos) {
          excluded[line.key] = `Écartée : limite de ${this.maxPhotos} photos par produit atteinte.`;
          return;
        }
        counts[group] += 1;
      });
      return excluded;
    },

    previewSendCount() {
      if (!this.preview) return 0;
      const excluded = this.previewExcluded();
      return this.preview.lines.filter(l => l.target !== 'skip' && !excluded[l.key]).length;
    },

    closePreview() {
      this.preview = null;
    },

    async confirmPreview() {
      const excluded = this.previewExcluded();
      const lines = this.preview.lines.filter(l => l.target !== 'skip' && !excluded[l.key]);
      const existing = lines.filter(l => this.previewProduct(l)).map(l => ({
        line: l,
        productId: Number(l.target),
        replace: l.mode === 'replace' && this.previewProduct(l).photo_count > 0,
      }));
      const fresh = lines.filter(l => !this.previewProduct(l));
      const dropped = Object.keys(excluded).length;
      this.preview = null;
      this.uploadingCount = existing.length;

      // Les remplacements d'abord : ils ne consomment pas de place.
      existing.sort((a, b) => Number(b.replace) - Number(a.replace));
      let sent = 0;
      const refused = [];
      for (const item of existing) {
        try {
          const url = item.replace ? this.apiAssignImageUrl : this.apiAddImageUrl;
          await this.sendPhoto(url, item.productId, item.line.file, item.line.role);
          sent += 1;
        } catch (e) {
          refused.push(`${item.line.filename} (${e.message})`);
        }
        this.uploadingCount -= 1;
      }

      // Nouveaux produits : une ligne par photo, regroupees quand les noms
      // HayaStudio designent le meme produit.
      const groups = {};
      fresh.forEach(line => {
        const key = line.newName || line.key;
        if (!groups[key]) groups[key] = { name: line.newName, photos: [] };
        groups[key].photos.push(line);
      });
      const newRows = Object.values(groups);
      newRows.reverse().forEach(group => {
        this.addBlankRow({
          name: group.name,
          image_url: group.photos[0].url,
          pendingPhotos: group.photos.map(l => ({ file: l.file, role: l.role })),
        });
      });
      this.uploadingCount = 0;

      const parts = [`${sent} photo(s) envoyée(s)`];
      if (newRows.length) parts.push(`${newRows.length} nouvelle(s) ligne(s) à compléter puis publier`);
      if (dropped) parts.push(`${dropped} photo(s) écartée(s)`);
      if (refused.length) parts.push(`refusée(s) : ${refused.join(', ')}`);
      this.setMessage(parts.join(' · ') + '.', dropped || refused.length ? 'warning' : 'success');
    },

    async duplicateFrom() {
      if (!this.duplicateFromId) return;
      this.loading = true;
      try {
        const res = await fetch(this.apiDuplicateUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
          body: JSON.stringify({ previous_sale_id: this.duplicateFromId }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erreur.');
        this.setMessage(`${data.duplicated_count} produit(s) repris.`, 'success');
        await this.loadCatalog();
      } catch (e) {
        this.setMessage(e.message, 'error');
      } finally {
        this.loading = false;
      }
    },

    async publish() {
      // Mode simple : un second appui pendant l'envoi ou la redirection est ignore.
      if (this.simple && this.loading) return;
      let leaving = false;
      const selected = this.rows.filter(r => r.selected);
      const simpleView = this.simple && !this.advanced;
      const removed = this.removedRows;
      if (selected.length === 0 && removed.length === 0) return;
      if (this.simple && this.publishCount === 0) return;
      if (simpleView && !this.checkSimple(selected)) return;
      // Lignes envoyees, dans l'ordre des mutations (retraits a la fin).
      const sent = selected.concat(removed);
      this.loading = true;
      try {
        const mutations = selected.map(r => {
          const base = {
            promo_price: r.promo_price || null,
            display_order: r.display_order || 0,
            is_active: true,
          };
          if (r.isNew) {
            base.product_new = {
              name: r.name, price: r.price, stock: r.stock || 0, unit: 'piece',
            };
            // Lot E : le serveur compose le nom a partir des choix touches.
            if (this.simple && (!this.advanced || r.choices.type)) base.product_new.choices = this.sentChoices(r);
          } else {
            base.product_id = r.product_id;
            if (this.priceConfirms[r.product_id]) base.price_confirm = this.priceConfirms[r.product_id];
            // Stock envoye seulement s'il a ete modifie, avec la valeur vue au
            // chargement : sinon les ventes passees entre-temps seraient effacees.
            if (r.stock !== r.loadedStock && r.stock !== '' && r.stock !== null) {
              base.stock = r.stock;
              base.stock_seen = r.loadedStock;
            }
          }
          if (simpleView && !this.priceFrozen(r)) base.paid_price = toNumber(r.sp);
          return base;
        });
        // Retrait : rien d'autre ne change (prix et ordre du lien, pas de stock).
        removed.forEach(r => mutations.push({
          product_id: r.product_id,
          promo_price: r.linkPromo,
          display_order: r.linkOrder,
          is_active: false,
        }));

        const res = await fetch(this.apiBulkUpdateUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
          body: JSON.stringify({ mutations }),
        });
        const data = await res.json();
        if (!res.ok) {
          // F-195 : prix sous le prix conseille ou a perte, le vendeur confirme puis on renvoie.
          const prices = (data.errors || []).filter(e => e.code === 'price_confirm');
          if (prices.length && prices.length === data.errors.length) {
            const question = prices.some(e => e.level === 'loss')
              ? 'ATTENTION, VENTE À PERTE. Confirmer quand même ?'
              : 'Publier quand même à ce prix ?';
            if (window.confirm(prices.map(e => e.error).join('\n\n') + '\n\n' + question)) {
              prices.forEach(e => { this.priceConfirms[e.product_id] = e.level; });
              setTimeout(() => this.publish(), 0);
              return;
            }
            this.setMessage('Publication annulée : aucun prix modifié.', 'error');
            return;
          }
          const moved = (data.errors || []).find(e => ['stock_changed', 'sale_locked', 'choices', 'price'].includes(e.code));
          const detail = (moved && moved.error) || data.detail || 'Certaines lignes sont invalides.';
          this.setMessage(detail, 'error');
          if (simpleView) this.showServerErrors(sent, data.errors);
          return;
        }

        // Photos des produits qui viennent d'etre crees : une par une, dans
        // l'ordre (la premiere devient la principale).
        const refused = [];
        for (let i = 0; i < selected.length; i += 1) {
          const result = (data.results || [])[i];
          if (!result) continue;
          for (const pending of selected[i].pendingPhotos || []) {
            try {
              await this.sendPhoto(this.apiAddImageUrl, result.product_id, pending.file, pending.role);
            } catch (e) {
              refused.push(`${pending.file.name} (${e.message})`);
            }
          }
          selected[i].pendingPhotos = [];
        }
        if (refused.length) {
          // Les produits sont publies : on le dit et on laisse lire, sans rediriger.
          this.setMessage(`Produits publiés, mais photo(s) refusée(s) : ${refused.join(', ')}.`, 'warning');
          await this.loadCatalog();
          return;
        }

        this.setMessage(selected.length
          ? `${data.created_count + data.updated_count} produit(s) publié(s).`
          : 'Modifications enregistrées.', 'success');
        leaving = this.simple;
        setTimeout(() => { window.location.href = this.saleDetailUrl; }, 900);
      } catch (e) {
        this.setMessage('Erreur pendant la publication.', 'error');
      } finally {
        this.loading = leaving;
      }
    },

    setMessage(text, type) {
      this.message = text;
      this.messageType = type;
      setTimeout(() => { this.message = ''; }, 6000);
    },
  };
}

/* <input type="file" data-hf-shrink> : les photos lourdes sont reduites
 * (1600 px, JPEG) avant l'envoi, pour que plusieurs photos de telephone
 * tiennent sous la limite Nginx de 10 Mo par requete. */
(function () {
  'use strict';
  var SMALL_ENOUGH = 1024 * 1024;
  window.hfShrinkPhoto = shrink;  // aussi utilise par la publication rapide

  function shrink(file) {
    if (file.size <= SMALL_ENOUGH) return Promise.resolve(file);
    return new Promise(function (resolve) {
      var url = URL.createObjectURL(file);
      var img = new Image();
      img.onload = function () {
        var scale = Math.min(1, 1600 / Math.max(img.width, img.height));
        var canvas = document.createElement('canvas');
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
        URL.revokeObjectURL(url);
        canvas.toBlob(function (blob) {
          if (!blob || blob.size >= file.size) return resolve(file);
          var name = file.name.replace(/\.[^.]*$/, '') + '.jpg';
          resolve(new File([blob], name, { type: 'image/jpeg' }));
        }, 'image/jpeg', 0.82);
      };
      img.onerror = function () { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  }

  document.addEventListener('change', function (e) {
    var input = e.target;
    if (!input.matches || !input.matches('input[type=file][data-hf-shrink]')) return;
    if (!window.DataTransfer || !input.files.length) return;
    var buttons = input.form ? input.form.querySelectorAll('[type=submit]') : [];
    buttons.forEach(function (b) { b.disabled = true; });
    Promise.all(Array.prototype.map.call(input.files, shrink)).then(function (files) {
      var dt = new DataTransfer();
      files.forEach(function (f) { dt.items.add(f); });
      input.files = dt.files;
    }).catch(function () { /* on envoie les originaux */ }).then(function () {
      buttons.forEach(function (b) { b.disabled = false; });
    });
  });
})();
