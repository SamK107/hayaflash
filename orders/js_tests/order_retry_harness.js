// Execute les vrais formulaires de commande (static/js) hors navigateur et
// affiche, en JSON, les corps envoyes a /api/v1/orders/ (F-247).
// Entree (argv[2], JSON) : { form: 'drawer'|'page', steps: [...] }
//   { tap: 'lost' }       requete partie, reponse jamais recue
//   { tap: 'unreadable' } reponse illisible (page d'erreur HTML)
//   { tap: 'ok' }         reponse 201
//   { set: {qty: 2} }     modifie le formulaire
//   { reload: true }      recharge la page (memes donnees de session)
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const root = path.resolve(__dirname, '..', '..');
const scenario = JSON.parse(process.argv[2]);
const sent = [];
const session = {};
const sessionStorage = {
  getItem: (k) => (k in session ? session[k] : null),
  setItem: (k, v) => { session[k] = String(v); },
  removeItem: (k) => { delete session[k]; },
};
let outcome = 'ok';

function load() {
  const noop = () => {};
  const document = {
    cookie: '', addEventListener: noop, querySelector: () => null,
    querySelectorAll: () => [], getElementById: () => null,
    body: { addEventListener: noop },
  };
  const window = { addEventListener: noop, dispatchEvent: noop, location: { search: '' } };
  const context = {
    window, document, sessionStorage, console, URLSearchParams, setTimeout, clearTimeout,
    setInterval: noop, clearInterval: noop, navigator: { onLine: true },
    CustomEvent: function CustomEvent() {},
    fetch: async (url, options) => {
      sent.push(JSON.parse(options.body));
      if (outcome === 'lost') throw new TypeError('network');
      if (outcome === 'unreadable') {
        return { ok: false, json: async () => { throw new SyntaxError('html'); } };
      }
      return { ok: true, json: async () => ({ id: 1 }) };
    },
  };
  window.sessionStorage = sessionStorage;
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
  let form = buildForm(load(), state);
  for (const step of scenario.steps) {
    if (step.set) { state = { ...state, ...step.set }; Object.assign(form, step.set); }
    if (step.reload) { form = buildForm(load(), state); }
    if (step.tap) { outcome = step.tap; await form.submitOrder(); }
  }
  process.stdout.write(JSON.stringify(sent), () => process.exit(0));
})();
