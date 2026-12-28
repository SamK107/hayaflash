"""Bulles flottantes de la page de vente (static/js/hf-sale-feed.js) : de vrais
evenements seulement, une toutes les 4 a 6 s, 3 a l'ecran au plus, masquees pendant
la saisie. Le vrai script tourne sous node avec une horloge factice."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
import unittest
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = Path(settings.BASE_DIR) / "static" / "js" / "hf-sale-feed.js"

HARNESS = textwrap.dedent(
    """
    const fs = require('fs'), vm = require('vm');
    const { polls, entry } = JSON.parse(process.argv[2]);
    const listeners = {};
    let now = 0, ids = 0, timers = [], call = 0;
    const clock = {
      setTimeout: (fn, ms) => { timers.push({ id: ++ids, at: now + ms, fn }); return ids; },
      clearTimeout: (id) => { timers = timers.filter(t => t.id !== id); },
    };
    const store = {};
    const window = { addEventListener(n, f) { (listeners[n] = listeners[n] || []).push(f); }, sessionStorage: {
      getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; } } };
    const document = { hidden: false, readyState: 'complete', addEventListener(n, f) { (listeners[n] = listeners[n] || []).push(f); },
      getElementById: () => null, body: {} };
    const ctx = { window, document, console, ...clock, Date: { now: () => now },
      fetch: async () => {
        const poll = polls[Math.min(call++, polls.length - 1)];
        const messages = poll.messages, events = poll.events;
        return { ok: true, status: 200, json: async () => ({ state: 'live', seconds_left: 7200,
          messages, events, shop_name: 'Awa', shop_key: 'awa', countries: [],
          time_template: 'x', time_title: 'x', time_detail: 'x' }) };
      } };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
    const app = ctx.window.hfSaleFeed();
    app.$el = { dataset: { feedUrl: '/feed/' } };
    const shown = [];
    const seen = new Set();
    let most = 0;
    const look = () => {
      most = Math.max(most, app.items.length);
      for (const m of app.items) if (!seen.has(m.key)) {
        seen.add(m.key);
        shown.push({ title: m.title, kind: m.kind, start: now, hidden: app.off });
      }
    };
    const flush = () => new Promise(r => setImmediate(r));
    (async () => {
      app.init();
      if (entry) timers.push({ id: ++ids, at: entry[0], fn: () => listeners['hf-order-entry'].forEach(f => f({ detail: true })) },
                             { id: ++ids, at: entry[1], fn: () => listeners['hf-order-entry'].forEach(f => f({ detail: false })) });
      for (;;) {
        await flush(); await flush(); look();
        timers.sort((a, b) => a.at - b.at || a.id - b.id);
        const next = timers.shift();
        if (!next || next.at > 200000) break;
        now = next.at; next.fn(); look();
      }
      process.stdout.write(JSON.stringify({ shown, most, left: app.items.length }));
    })();
    """
)


def _msg(kind: str, title: str) -> dict:
    return {"id": f"{kind}-{title}", "kind": kind, "text": title, "title": title,
            "detail": "d", "image": ""}


def _order(n: int) -> dict:
    return {"id": f"e{n}", "kind": "order", "title": f"Commande {n}", "detail": "Sac",
            "image": "", "text": f"e{n}"}


def _poll(messages=(), events=()) -> dict:
    return {"messages": list(messages), "events": list(events)}


def _run(polls: list[dict], entry: tuple[int, int] | None = None) -> dict:
    result = subprocess.run(
        ["node", "-e", HARNESS, str(SCRIPT), json.dumps({"polls": polls, "entry": entry})],
        capture_output=True, text=True, timeout=30, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "node absent")
class SaleBubbleTests(SimpleTestCase):
    def test_nothing_happens_only_one_welcome(self) -> None:
        state = [_msg("product", "Disponible"), _msg("stock", "Plus que 2")]
        out = _run([_poll(state), _poll(state)])
        self.assertEqual([b["kind"] for b in out["shown"]], ["welcome"])
        self.assertEqual(out["left"], 0)

    def test_one_every_four_to_six_seconds_three_at_most(self) -> None:
        out = _run([_poll(events=[_order(n) for n in range(5)])])
        starts = [b["start"] for b in out["shown"]]
        self.assertEqual(len(starts), 6)  # bienvenue + 5 commandes
        for before, after in zip(starts, starts[1:]):
            self.assertTrue(4000 <= after - before <= 6000, starts)
        self.assertEqual(out["most"], 3)
        self.assertEqual(out["left"], 0)

    def test_each_event_is_shown_once_and_changes_are_events(self) -> None:
        first = _poll([_msg("product", "Disponible")], [_order(1)])
        second = _poll([_msg("product", "Disponible"), _msg("stock", "Plus que 2"),
                        _msg("orders", "4 commandes")], [_order(1), _order(2)])
        out = _run([first, second, second, second])
        titles = [b["title"] for b in out["shown"] if b["kind"] != "welcome"]
        self.assertEqual(sorted(titles), ["Commande 1", "Commande 2", "Plus que 2"])

    def test_nothing_appears_while_an_order_is_typed(self) -> None:
        out = _run([_poll(events=[_order(n) for n in range(4)])], entry=(1000, 60000))
        later = [b for b in out["shown"] if b["start"] > 1000]
        self.assertTrue(later)
        self.assertGreaterEqual(min(b["start"] for b in later), 60000)
