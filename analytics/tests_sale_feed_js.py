"""Messages flottants de la page de vente (static/js/hf-sale-feed.js) : trois lignes qui
entrent coup sur coup, montent et disparaissent, puis 7 a 8 s d'ecran libre. Rien que
des faits de la vente. Le vrai script tourne sous node avec une horloge factice."""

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
    const shown = [], bursts = [];
    const seen = new Set();
    let most = 0, open = null;
    const look = () => {
      most = Math.max(most, app.items.length);
      if (app.items.length && !open) { open = { start: now }; bursts.push(open); }
      if (!app.items.length && open) { open.end = now; open = null; }
      for (const m of app.items) if (!seen.has(m.key)) {
        seen.add(m.key);
        shown.push({ title: m.title, detail: m.detail, kind: m.kind, start: now });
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
      process.stdout.write(JSON.stringify({ shown, bursts: bursts.filter(b => b.end), most, left: app.items.length }));
    })();
    """
)


def _msg(kind: str, title: str) -> dict:
    return {"id": f"{kind}-{title}", "kind": kind, "text": title, "title": title,
            "detail": "d", "image": ""}


def _order(n: int, product: str = "") -> dict:
    return {"id": f"e{n}", "kind": "order", "title": f"Commande {n}",
            "detail": product or f"Article {n}", "image": "", "text": f"e{n}"}


def _poll(messages=(), events=()) -> dict:
    return {"messages": list(messages), "events": list(events)}


def _run(polls: list[dict], entry: tuple[int, int] | None = None) -> dict:
    result = subprocess.run(
        ["node", "-e", HARNESS, str(SCRIPT), json.dumps({"polls": polls, "entry": entry})],
        capture_output=True, text=True, timeout=30, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _events(out: dict) -> list[str]:
    return [b["title"] for b in out["shown"] if b["kind"] != "welcome"]


@unittest.skipUnless(shutil.which("node"), "node absent")
class SaleBubbleTests(SimpleTestCase):
    def test_three_lines_of_real_facts_then_a_clear_screen(self) -> None:
        state = [_msg("product", "Disponible"), _msg("stock", "Plus que 2"),
                 _msg("promo", "900 FCFA")]
        out = _run([_poll(state)])
        self.assertEqual(out["most"], 3)
        self.assertEqual(sum(b["kind"] == "welcome" for b in out["shown"]), 1)
        self.assertLessEqual(
            {b["title"] for b in out["shown"] if b["kind"] != "welcome"},
            {"Disponible", "Plus que 2", "900 FCFA"},
        )
        self.assertGreaterEqual(len(out["bursts"]), 4)
        for burst in out["bursts"]:
            self.assertTrue(5000 <= burst["end"] - burst["start"] <= 7500, out["bursts"])
        for before, after in zip(out["bursts"], out["bursts"][1:]):
            self.assertTrue(7000 <= after["start"] - before["end"] <= 8000, out["bursts"])
        second = [b["start"] for b in out["shown"] if b["start"] >= out["bursts"][1]["start"]][:3]
        self.assertTrue(all(300 <= y - x <= 900 for x, y in zip(second, second[1:])), second)

    def test_an_empty_sale_shows_only_the_welcome(self) -> None:
        out = _run([_poll()])
        self.assertEqual([b["kind"] for b in out["shown"]], ["welcome"])
        self.assertEqual(out["left"], 0)

    def test_an_event_comes_back_once_only(self) -> None:
        out = _run([_poll(events=[_order(1)])])
        self.assertEqual(_events(out), ["Commande 1", "Commande 1"])

    def test_a_change_during_the_visit_shows_at_the_next_burst(self) -> None:
        first = _poll([_msg("product", "Disponible")])
        second = _poll([_msg("product", "Disponible"), _msg("stock", "Plus que 2")])
        out = _run([first, second])
        starts = [b["start"] for b in out["shown"] if b["title"] == "Plus que 2"]
        self.assertTrue(starts and 20000 <= starts[0] <= 34000, starts)

    def test_orders_of_one_product_are_grouped(self) -> None:
        out = _run([_poll(events=[_order(n, "Sac") for n in range(3)])])
        self.assertEqual(_events(out), ["3 commandes", "3 commandes"])

    def test_a_cancelled_order_does_not_come_back(self) -> None:
        out = _run([_poll(events=[_order(1)]), _poll()], entry=(6000, 25000))
        self.assertEqual(_events(out), ["Commande 1"])

    def test_nothing_appears_while_an_order_is_typed(self) -> None:
        out = _run([_poll(events=[_order(n) for n in range(4)])], entry=(1000, 60000))
        later = [b for b in out["shown"] if b["start"] > 1000]
        self.assertTrue(later)
        self.assertGreaterEqual(min(b["start"] for b in later), 60000)
