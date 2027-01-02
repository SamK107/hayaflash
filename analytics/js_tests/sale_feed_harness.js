/* Execute le vrai static/js/hf-sale-feed.js avec une horloge et une page factices.
 * Entree (argument) : {script, obstacles, steps}. Sortie : un etat par pas « read ». */
'use strict';
const fs = require('fs');
const vm = require('vm');
const input = JSON.parse(process.argv[2]);

let now = 0;
let seq = 0;
const timers = new Map();
const listeners = {};
const on = (name, fn) => { (listeners[name] = listeners[name] || []).push(fn); };
const fire = (name, detail) => (listeners[name] || []).forEach((fn) => fn({ target: {}, detail }));

let obstacles = input.obstacles || [];
const element = (box) => ({
  closest: () => null,
  getBoundingClientRect: () => ({ ...box, width: box.right - box.left, height: box.bottom - box.top }),
});
const feed = { style: {} };
const document = {
  hidden: false,
  addEventListener: on,
  body: {},
  getElementById: () => null,
  querySelectorAll: () => obstacles.map(element),
};
const window = {
  innerHeight: 740,
  innerWidth: 360,
  addEventListener: on,
  getComputedStyle: () => ({ bottom: '56px', visibility: 'visible' }),
  sessionStorage: { getItem: () => null, setItem: () => {} },
};
const payload = {
  state: 'live', shop_key: 'k', shop_name: 'Awa', events: [],
  messages: ['Disponible', 'Promo', 'Stock'].map((t) => ({ kind: 'fact', title: t, detail: t, text: t })),
};
const sandbox = {
  window,
  document,
  JSON,
  Math,
  Date: { now: () => now },
  fetch: () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(payload) }),
  setTimeout: (fn, ms) => { seq += 1; timers.set(seq, { at: now + (ms || 0), fn }); return seq; },
  clearTimeout: (id) => { timers.delete(id); },
};
vm.runInNewContext(fs.readFileSync(input.script, 'utf8'), sandbox);

const flush = () => new Promise((resolve) => setImmediate(resolve));
async function advance(ms) {
  const target = now + ms;
  for (;;) {
    await flush();
    let next = null;
    for (const [id, t] of timers) if (t.at <= target && (!next || t.at < next[1].at)) next = [id, t];
    if (!next) break;
    timers.delete(next[0]);
    now = next[1].at;
    next[1].fn();
  }
  now = target;
  await flush();
}

(async () => {
  const feedState = sandbox.window.hfSaleFeed();
  feedState.$el = { dataset: { feedUrl: '/feed/' }, querySelector: () => feed };
  feedState.init();
  const out = [];
  for (const [step, value] of input.steps) {
    if (step === 'advance') await advance(value);
    else if (step === 'hidden') { document.hidden = value; fire('visibilitychange'); await flush(); }
    else if (step === 'scroll') { fire('scroll'); await flush(); }
    else if (step === 'obstacles') obstacles = value;
    else if (step === 'read') {
      out.push({
        items: feedState.items.length,
        parked: !!feedState.parked,
        top: parseFloat(feed.style.top),
        height: parseFloat(feed.style.height),
        width: parseFloat(feed.style.width),
      });
    }
  }
  process.stdout.write(JSON.stringify(out));
})();
