// Execute les vrais formulaires de commande (static/js) hors navigateur et
// affiche, en JSON, les corps envoyes a /api/v1/orders/ (F-247).
// Entree (argv[2], JSON) : { form: 'drawer'|'page', steps: [...] }
//   { tap: 'lost' }       requete partie, reponse jamais recue
//   { tap: 'unreadable' } reponse illisible (page d'erreur HTML)
//   { tap: 'ok', data }   reponse 201 (data : corps renvoye par le serveur)
//   { tap: 'truncated' }  201 recu mais corps illisible
//   { newTab: true }      meme telephone, nouvel onglet (sessionStorage vide)
//   { set: {qty: 2} }     modifie le formulaire
//   { reload: true }      recharge la page (memes donnees de session)
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const root = path.resolve(__dirname, '..', '..');
const scenario = JSON.parse(process.argv[2]);
const sent = [];
function storage() {
  const values = {};
  return {
    getItem: (k) => (k in values ? values[k] : null),
    setItem: (k, v) => { values[k] = String(v); },
    removeItem: (k) => { delete values[k]; },
  };
}
const localStorage = storage();
let sessionStorage = storage();
let outcome = 'ok';
let reply = null;
let form = null;

function load() {
  const noop = () => {};
  const document = {
    cookie: '', addEventListener: noop, querySelector: () => null,
    querySelectorAll: () => [], getElementById: () => null,
    body: { addEventListener: noop },
  };
  const window = { addEventListener: noop, dispatchEvent: noop, location: { search: '' } };
  const context = {
    window, document, sessionStorage, localStorage, console, URLSearchParams, setTimeout, clearTimeout,
    setInterval: noop, clearInterval: noop, navigator: { onLine: true },
    CustomEvent: function CustomEvent() {},
    fetch: async (url, options) => {
      sent.push(JSON.parse(options.body));
      const current = outcome;
      const data = reply || { id: 1 };
      outcome = 'ok'; reply = null; // un renvoi automatique recoit une reponse normale
      if (current === 'lost') throw new TypeError('network');
      if (current === 'unreadable') {
        return { ok: false, json: async () => { throw new SyntaxError('html'); } };
      }
      if (current === 'truncated') {
        return { ok: true, status: 201, json: async () => { throw new SyntaxError('cut'); } };
      }
      return { ok: true, json: async () => data };
    },
  };
  window.sessionStorage = sessionStorage;
  window.localStorage = localStorage;
  vm.createContext(context);
  for (const file of ['static/js/hf-components.js', 'static/js/hf-public.js']) {
    vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context, { filename: file });
  }
  return context;
}

function buildForm(context, state) {
  const { saleId, productId, name, phone, address } = scenario;
  if (scenario.form === 'drawer') {
    const form = context.orderDrawer(saleId);
    Object.assign(form, {
      productId, customerName: name, customerPhone: phone, address,
    }, state);
    return form;
  }
  const form = context.clientOrderForm({ flashSaleId: saleId, productId, apiUrl: '/api/v1/orders/' });
  form.$refs = {
    customerName: { value: name }, customerPhone: { value: phone },
    deliveryAddress: { value: address }, deliveryNotes: { value: '' },
  };
  Object.assign(form, state);
  return form;
}

(async () => {
  let state = { qty: 1 };
  form = buildForm(load(), state);
  for (const step of scenario.steps) {
    if (step.set) { state = { ...state, ...step.set }; Object.assign(form, step.set); }
    if (step.newTab) { sessionStorage = storage(); }
    if (step.reload || step.newTab) { form = buildForm(load(), state); }
    if (step.tap) { outcome = step.tap; reply = step.data || null; await form.submitOrder(); }
  }
  const result = { sent, notice: form.orderNotice || '' };
  process.stdout.write(JSON.stringify(result), () => process.exit(0));
})();
