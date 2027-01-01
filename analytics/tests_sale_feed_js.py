"""Bulles de la page de vente : le vrai ``static/js/hf-sale-feed.js``, execute par Node.

F-269 : les bulles ne recouvrent jamais un element cliquable.
F-270 : le premier message attend 7 secondes de page visible.
La verification sur la vraie page est dans ``scripts/captures_fil_vente.py``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest import skipIf

from django.conf import settings
from django.test import SimpleTestCase

HARNESS = Path(__file__).resolve().parent / "js_tests" / "sale_feed_harness.js"
NODE = shutil.which("node")
GAP = 8  # marge minimale entre une bulle et un element cliquable


def box(top: int, bottom: int, left: int = 30, right: int = 330) -> dict:
    return {"top": top, "bottom": bottom, "left": left, "right": right}


@skipIf(NODE is None and not os.environ.get("CI"), "Node absent : test JavaScript ignoré en local")
class _FeedScript(SimpleTestCase):
    def _run(self, steps: list, obstacles: list | None = None) -> list[dict]:
        payload = {
            "script": str(Path(settings.BASE_DIR) / "static" / "js" / "hf-sale-feed.js"),
            "obstacles": obstacles or [],
            "steps": steps,
        }
        done = subprocess.run(
            [NODE or "node", str(HARNESS), json.dumps(payload)],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)


class BubblePlacementTests(_FeedScript):
    def _shown(self, obstacles: list) -> dict:
        # 12 s : au-dela de tout delai d'arrivee, en pleine salve.
        return self._run([["advance", 9000], ["read", None]], obstacles)[0]

    def _assert_clear(self, state: dict, obstacles: list) -> None:
        self.assertFalse(state["parked"])
        top, bottom = state["top"], state["top"] + state["height"]
        left, right = 10, 10 + state["width"]
        for o in obstacles:
            if o["right"] > left and o["left"] < right:
                self.assertTrue(
                    bottom <= o["top"] - GAP or top >= o["bottom"] + GAP,
                    f"cadre des bulles {top}-{bottom} sur l'element {o}",
                )

    def test_free_page_keeps_the_usual_place(self) -> None:
        state = self._shown([])
        self.assertEqual((state["top"] + state["height"], state["height"]), (684, 134))

    def test_moves_above_a_button_at_the_bottom(self) -> None:
        obstacles = [box(640, 700)]
        state = self._shown(obstacles)
        self._assert_clear(state, obstacles)
        self.assertEqual(state["top"] + state["height"], 632)

    def test_shows_fewer_lines_in_a_small_gap(self) -> None:
        obstacles = [box(100, 500), box(560, 700)]  # 44 px libres : une ligne
        state = self._shown(obstacles)
        self._assert_clear(state, obstacles)
        self.assertEqual(state["height"], 42)

    def test_narrows_beside_a_small_button_on_the_right(self) -> None:
        obstacles = [box(600, 684, left=296, right=340)]
        state = self._shown(obstacles)
        self._assert_clear(state, obstacles)
        self.assertEqual((state["width"], state["top"] + state["height"]), (278, 684))

    def test_no_room_shows_nothing_and_keeps_the_messages(self) -> None:
        full = [box(0, 740)]
        states = self._run(
            [["advance", 9000], ["read", None],
             ["obstacles", []], ["advance", 1500], ["read", None]], full)
        self.assertEqual((states[0]["items"], states[0]["parked"]), (0, True))
        self.assertGreater(states[1]["items"], 0)

    def test_hidden_while_scrolling_then_placed_again(self) -> None:
        states = self._run(
            [["advance", 9000], ["obstacles", [box(640, 700)]], ["scroll", None], ["read", None],
             ["advance", 300], ["read", None]])
        self.assertTrue(states[0]["parked"])
        self.assertFalse(states[1]["parked"])
        self.assertEqual(states[1]["top"] + states[1]["height"], 632)

    def test_content_that_shifts_is_followed(self) -> None:
        """Sans defilement : une image qui charge deplace un bouton sous les bulles."""
        states = self._run(
            [["advance", 2000], ["obstacles", [box(640, 700)]], ["advance", 250], ["read", None]])
        self.assertEqual(states[0]["top"] + states[0]["height"], 632)


class BubbleStylesheetTests(SimpleTestCase):
    def test_exit_never_moves_the_frame(self) -> None:
        """Le cadre place par le script ne bouge pas : seules les lignes montent, rognees par lui."""
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        rule = css.split(".hf-feed--leaving {", 1)[1].split("}", 1)[0]
        self.assertNotIn("transform", rule)
