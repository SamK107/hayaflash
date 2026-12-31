"""Messages d'erreur à la commande : chaque cas a le sien (le réseau n'est plus accusé à tort),
et un vocal trop long est signalé au lieu d'être supprimé."""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from orders import tests_double_commande as double
from orders.services.client_order import MAX_AUDIO_BASE64_LENGTH, _clean_audio_base64

SANS_REPONSE = (
    "Votre commande n'est pas confirmée. Vérifiez votre connexion, "
    "puis appuyez de nouveau sur Commander."
)
NOTRE_COTE = (
    "Un problème est survenu de notre côté. Votre commande est peut-être déjà enregistrée. "
    "Réessayez dans un instant. (erreur {})"
)
VOCAL_TROP_LONG = (
    "Votre message vocal est trop long. Enregistrez-en un plus court ou écrivez votre adresse."
)


class VocalServeurTests(SimpleTestCase):
    def test_vocal_trop_long_refuse_avec_message(self):
        with self.assertRaises(ValidationError) as ctx:
            _clean_audio_base64("A" * (MAX_AUDIO_BASE64_LENGTH + 1))
        self.assertEqual(ctx.exception.message_dict, {"delivery": [VOCAL_TROP_LONG]})

    def test_vocal_a_la_limite_accepte(self):
        value = "A" * MAX_AUDIO_BASE64_LENGTH
        self.assertEqual(_clean_audio_base64(value), value)


class MessagesTiroirEtPageTests(double.DoubleCommandeTests):
    """Réutilise le banc d'essai JavaScript ; les tests hérités ne sont pas relancés."""

    def _message(self, form, step):
        return self._executer(form, [step])["error"]

    def test_messages(self):
        cases = [
            ({"tap": "lost"}, SANS_REPONSE),
            ({"tap": "status", "status": 500}, NOTRE_COTE.format(500)),
            ({"tap": "status", "status": 502}, NOTRE_COTE.format(502)),
            ({"tap": "status", "status": 504}, NOTRE_COTE.format(504)),
            ({"tap": "status", "status": 413}, VOCAL_TROP_LONG),
            ({"tap": "status", "status": 400, "data": {"name": ["Nom refusé."]}}, "Nom refusé."),
            ({"tap": "status", "status": 429, "data": {"detail": "Patientez."}}, "Patientez."),
        ]
        for form in double.FORMS:
            for step, expected in cases:
                with self.subTest(form=form, step=step):
                    self.assertEqual(self._message(form, step), expected)

    def test_page_d_erreur_4xx_sans_json(self):
        for form in double.FORMS:
            for code, expected in ((400, "(erreur 400)"), (403, "(erreur 403)"), (429, "Patientez")):
                with self.subTest(form=form, code=code):
                    message = self._message(form, {"tap": "status", "status": code})
                    self.assertIn(expected, message)
                    self.assertNotIn("réseau", message)
                    self.assertNotIn("connexion", message.lower())

    def test_succes_illisible_garde_l_identifiant(self):
        # Sinon le réappui créerait une seconde commande.
        for form in double.FORMS:
            with self.subTest(form=form):
                result = self._executer(form, [{"tap": "status", "status": 201}, {"tap": "ok"}])
                first, second = result["sent"]
                self.assertEqual(first["client_request_id"], second["client_request_id"])

    def test_succes_illisible_est_explique(self):
        for form in double.FORMS:
            with self.subTest(form=form):
                message = self._message(form, {"tap": "status", "status": 201})
                self.assertIn("peut-être déjà enregistrée", message)

    def test_vocal_trop_long_signale_des_l_enregistrement(self):
        result = self._executer("drawer", [{"voice": MAX_AUDIO_BASE64_LENGTH + 1}])
        self.assertEqual((result["error"], result["audio"]), (VOCAL_TROP_LONG, 0))

    def test_vocal_court_conserve(self):
        result = self._executer("drawer", [{"voice": 1000}])
        self.assertEqual((result["error"], result["audio"]), ("", 1000))


# Les tests hérités sont déjà lancés par leur propre module.
for _name in [n for n in vars(double.DoubleCommandeTests) if n.startswith("test_")]:
    setattr(MessagesTiroirEtPageTests, _name, None)
