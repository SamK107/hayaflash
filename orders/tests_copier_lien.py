"""« Copier le lien » dans le tiroir de commande : le clic doit atteindre hf-base.js."""

from __future__ import annotations

from html.parser import HTMLParser

from django.core.cache import cache
from django.test import TestCase, override_settings

from distrib.tests_models import make_seller
from orders.testing_confirmation import make_sale

VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _CopyAncestors(HTMLParser):
    """Pour chaque element data-hf-copy : les attributs de ses ancetres qui arretent le clic."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, list[str]]] = []
        self.buttons: list[list[str]] = []

    def handle_starttag(self, tag, attrs):
        names = [name for name, _ in attrs]
        if any(name.lstrip(":").startswith("data-hf-copy") for name in names):
            self.buttons.append([n for _, stops in self.stack for n in stops])
        if tag not in VOID:
            stops = [n for n in names if n.startswith(("@click", "x-on:click")) and ".stop" in n]
            self.stack.append((tag, stops))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return


@override_settings(CLIENT_CONFIRMATION_ENABLED=True)
class CopyLinkTests(TestCase):
    def test_no_ancestor_stops_the_click(self) -> None:
        """hf-base.js ecoute sur `document` : un @click.stop au-dessus du bouton le rend muet."""
        cache.clear()
        sale, _ = make_sale(make_seller())
        parser = _CopyAncestors()
        parser.feed(self.client.get(f"/f/{sale.public_slug}/").content.decode())
        self.assertEqual(len(parser.buttons), 1, "bouton « Copier le lien » du tiroir introuvable")
        self.assertEqual(parser.buttons[0], [])
