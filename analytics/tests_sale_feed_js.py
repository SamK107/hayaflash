"""Bulles de la page de vente (static/js/hf-sale-feed.js) : des evenements seulement,
une a la fois, 3 a 4 s, au moins 10 s d'ecart. Le vrai script tourne sous node avec
une horloge factice."""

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
    const polls = JSON.parse(process.argv[2]);
    let now = 0, ids = 0, timers = [], call = 0;
    const clock = {
      setTimeout: (fn, ms) => { timers.push({ id: ++ids, at: now + ms, fn }); return ids; },
      clearTimeout: (id) => { timers = timers.filter(t => t.id !== id); },
    };
    const store = {};
    const window = { addEventListener() {}, sessionStorage: {
      getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; } } };
    const document = { hidden: false, readyState: 'complete', addEventListener() {},
      getElementById: () => null, body: {} };
    const ctx = { window, document, console, ...clock, Date: { now: () => now },
      fetch: async () => {
        const messages = polls[Math.min(call++, polls.length - 1)];
        return { ok: true, status: 200, json: async () => ({ state: 'live', seconds_left: 7200,
          messages, shop_name: 'Awa', shop_key: 'awa', countries: [],
          time_template: 'x', time_title: 'x', time_detail: 'x' }) };
      } };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
    const app = ctx.window.hfSaleFeed();
    app.$el = { dataset: { feedUrl: '/feed/' } };
    const shown = [];
    let current = null;
    const look = () => {
      const key = app.bubble ? app.bubble.key : null;
      if (key === (current && current.key)) return;
      if (current) current.end = now;
      current = key === null ? null : { key, title: app.bubble.title, kind: app.bubble.kind, start: now };
      if (current) shown.push(current);
    };
    const flush = () => new Promise(r => setImmediate(r));
    (async () => {
      app.init();
      for (;;) {
        await flush(); await flush(); look();
        timers.sort((a, b) => a.at - b.at || a.id - b.id);
        const next = timers.shift();
        if (!next || next.at > 200000) break;
        now = next.at; next.fn(); look();
      }
      process.stdout.write(JSON.stringify(shown));
    })();
    """
)


def _msg(kind: str, title: str) -> dict:
    return {"id": f"{kind}-{title}", "kind": kind, "text": title, "title": title,
            "detail": "d", "image": ""}


def _run(polls: list[list[dict]]) -> list[dict]:
    result = subprocess.run(
        ["node", "-e", HARNESS, str(SCRIPT), json.dumps(polls)],
        capture_output=True, text=True, timeout=30, encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "node absent")
class SaleBubbleTests(SimpleTestCase):
    def test_nothing_changes_only_the_welcome(self) -> None:
        same = [_msg("product", "Disponible"), _msg("stock", "Plus que 2")]
        shown = _run([same, same])
        self.assertEqual([b["kind"] for b in shown], ["welcome"])

    def test_events_one_at_a_time_with_a_gap(self) -> None:
        first = [_msg("product", "Disponible")]
        second = first + [_msg("orders", "4 commandes"), _msg("stock", "Plus que 2"),
                          _msg("promo", "900 FCFA")]
        shown = _run([first, second])
        events = [b for b in shown if b["kind"] != "welcome"]
        self.assertEqual([b["title"] for b in events], ["Plus que 2", "4 commandes", "900 FCFA"])
        for bubble in shown:
            self.assertTrue(3000 <= bubble["end"] - bubble["start"] <= 4000, bubble)
        for before, after in zip(shown, shown[1:]):
            self.assertGreaterEqual(after["start"] - before["end"], 10000)

    def test_an_event_is_not_repeated(self) -> None:
        first = [_msg("product", "Disponible")]
        second = first + [_msg("stock", "Plus que 2")]
        shown = _run([first, second, second, second])
        self.assertEqual([b["title"] for b in shown if b["kind"] != "welcome"], ["Plus que 2"])

    def test_a_message_no_longer_true_is_dropped(self) -> None:
        # Releves toutes les 20 s ; bulles a 20 s, 33,5 s puis 47 s : la troisieme
        # n'est plus vraie au releve de 40 s.
        first = [_msg("product", "Disponible")]
        burst = first + [_msg("stock", "Plus que 2"), _msg("orders", "4 commandes"),
                         _msg("promo", "900 FCFA")]
        gone = first + [_msg("stock", "Plus que 2"), _msg("orders", "4 commandes")]
        shown = _run([first, burst, gone])
        self.assertEqual([b["title"] for b in shown if b["kind"] != "welcome"],
                         ["Plus que 2", "4 commandes"])
