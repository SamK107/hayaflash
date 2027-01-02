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
            [["advance", 9000], ["obstacles", [box(640, 700)]], ["advance", 250], ["read", None]])
        self.assertEqual(states[0]["top"] + states[0]["height"], 632)


class BubbleStylesheetTests(SimpleTestCase):
    def test_exit_never_moves_the_frame(self) -> None:
        """Le cadre place par le script ne bouge pas : seules les lignes montent, rognees par lui."""
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        rule = css.split(".hf-feed--leaving {", 1)[1].split("}", 1)[0]
        self.assertNotIn("transform", rule)


class BubbleLookTests(SimpleTestCase):
    """Bulle blanche a halo doux, police Poppins, montee sans rebond."""

    def _rule(self, selector: str) -> str:
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        return css.split(selector + " {", 1)[1].split("}", 1)[0]

    def test_white_bubble_with_soft_halo_and_friendly_font(self) -> None:
        rule = self._rule("\n.hf-feed-msg")
        self.assertIn("background: #fff", rule)
        self.assertIn("box-shadow:", rule)
        self.assertIn("Poppins", self._rule("\n.hf-feed-title"))
        self.assertNotIn("text-shadow", rule)

    def test_bubbles_are_fully_opaque(self) -> None:
        """Une bulle palie laisserait voir le texte de la page a travers elle."""
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        self.assertNotIn("nth-last-of-type", css)

    def test_rises_without_bounce(self) -> None:
        css = (Path(settings.BASE_DIR) / "static" / "css" / "hf-sale-feed.css").read_text("utf-8")
        self.assertNotIn("scale(", css)
        self.assertNotIn("1.25)", css)

    def test_disappears_at_once_and_fades_back(self) -> None:
        """Un fondu a la disparition laisserait la bulle passer sur un bouton (F-269)."""
        self.assertIn("visibility: hidden", self._rule("\n.hf-feed--off"))
        self.assertIn("animation: hf-back", self._rule(".hf-feed:not(.hf-feed--off)"))


class FirstMessageDelayTests(_FeedScript):
    """F-270 : 7 secondes de page visible avant le premier message, a l'arrivee seulement."""

    def _counts(self, steps: list) -> list[int]:
        return [state["items"] for state in self._run(steps)]

    def test_nothing_before_seven_seconds(self) -> None:
        self.assertEqual(
            self._counts([["advance", 6999], ["read", None], ["advance", 1], ["read", None]]), [0, 1])

    def test_background_tab_does_not_count(self) -> None:
        self.assertEqual(
            self._counts([
                ["advance", 3000], ["hidden", True], ["advance", 60000], ["read", None],
                ["hidden", False], ["advance", 3999], ["read", None],
                ["advance", 1], ["read", None],
            ]), [0, 0, 1])

    def test_page_opened_in_a_background_tab(self) -> None:
        self.assertEqual(
            self._counts([
                ["hidden", True], ["advance", 30000], ["hidden", False],
                ["advance", 6000], ["read", None], ["advance", 1000], ["read", None],
            ]), [0, 1])

    def test_lines_arrive_one_by_one(self) -> None:
        # Salve a 7 s : une bulle toutes les 1,5 s.
        self.assertEqual(
            self._counts([
                ["advance", 8499], ["read", None], ["advance", 1], ["read", None],
                ["advance", 1500], ["read", None],
            ]), [1, 2, 3])

    def test_three_bubbles_stay_five_seconds_then_twenty_quiet(self) -> None:
        # Complete a 10 s, sortie a 15 s, vide a 15,8 s, salve suivante a 35,8 s.
        self.assertEqual(
            self._counts([
                ["advance", 15799], ["read", None], ["advance", 1], ["read", None],
                ["advance", 19999], ["read", None], ["advance", 1], ["read", None],
            ]), [3, 0, 0, 1])

    def test_coming_back_later_does_not_wait_again(self) -> None:
        self.assertEqual(
            self._counts([
                ["advance", 9000], ["hidden", True], ["advance", 60000], ["hidden", False],
                ["advance", 100], ["read", None],
            ]), [1])

    def test_the_duration_is_written_once(self) -> None:
        js = (Path(settings.BASE_DIR) / "static" / "js" / "hf-sale-feed.js").read_text("utf-8")
        self.assertEqual(js.count("7000"), 1)
        self.assertIn("var FIRST_DELAY_MS = 7000;", js)
