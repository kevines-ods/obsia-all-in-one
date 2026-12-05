"""Tests pour le module ``formulaire`` — T2.1, formulaire en lecture seule.

Couvre l'accès (jeton, 127.0.0.1, 403/405), le contenu HTML (cases, essentiel
non modifiable, échappement) et l'invariant « rien d'écrit sur disque ».
Un vrai serveur tourne sur localhost, sur un port aléatoire, pendant les tests.
"""
# Garde-fou : configuration et données de la machine redirigées (voir garde_environnement).
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import garde_environnement  # noqa: E402,F401

# Le module racine formulaire vit au parent de tests/ : l'ajouter au path.
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import html
import json
import re
import unittest
import urllib.error
import urllib.parse
import urllib.request

import formulaire


#: Une sonde réaliste, à la forme de la sortie de ``--sonder --json`` :
#: un module essentiel détecté, un module absent, un indécidable, un nom à
#: échapper pour prouver que tout le contenu est neutralisé.
SONE = json.dumps({
    "schema_version": 1,
    "systeme": {
        "nom_distribution": "Debian 12",
        "gestionnaire_paquets": "apt",
        "conteneurs": "docker",
        "init": "systemd",
        "coffre_parent": "/srv/coffre",
    },
    "modules": [
        {"name": "obsia", "essentiel": True, "requiert": [], "verdict": True},
        {"name": "obsia-ui", "essentiel": False, "requiert": ["obsia"], "verdict": False},
        {"name": "moteur-local", "essentiel": False, "requiert": [], "verdict": None},
        {"name": "outil <script> & co", "essentiel": False, "requiert": [], "verdict": True},
    ],
})


class _BaseFormulaire(unittest.TestCase):
    """Helpers de requête et de lecture du HTML, partagés par les suites."""

    def _requete(self, url, method="GET", corps=None):
        """Une requête vers le serveur ; renvoie ``(code, corps_en_utf8)``."""
        req = urllib.request.Request(url, method=method)
        if corps is not None:
            req.data = corps
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.getcode(), r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            corps = e.read().decode("utf-8")
            e.close()
            return e.code, corps
        except urllib.error.URLError as e:
            self.fail("URL injoignable : %s" % e)

    def _page_servie(self):
        """La page HTML réellement servie (200), serveur arrêté à la sortie."""
        url, serveur = formulaire.demarrer(SONE)
        try:
            code, corps = self._requete(url)
            self.assertEqual(code, 200)
            return corps
        finally:
            formulaire.arreter(serveur)

    def _bloc_module(self, corps, nom):
        """Le sous-bloc ``<li>…</li>`` du module de nom donné, ou échec."""
        nom_e = html.escape(nom, quote=True)
        m = re.search(r'<li\b[^>]*data-nom="%s"[^>]*>.*?</li>' % re.escape(nom_e),
                     corps, re.DOTALL)
        self.assertIsNotNone(m, "module %r absent de la page" % nom)
        return m.group(0)

    def _input_dans(self, bloc):
        """La balise ``<input …>`` d'un bloc de module, ou échec."""
        m = re.search(r'<input\b[^>]*>', bloc)
        self.assertIsNotNone(m, "pas de <input> dans le bloc")
        return m.group(0)


class AccesReseauTests(_BaseFormulaire):
    def test_403_sans_jeton(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            sans = "%s://%s/" % (u.scheme, u.netloc)
            code, _ = self._requete(sans)
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_403_jeton_mauvais(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            mauvais = "%s://%s/?t=jeton-qui-n-existe-pas" % (u.scheme, u.netloc)
            code, _ = self._requete(mauvais)
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_200_avec_jeton(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            code, corps = self._requete(url)
            self.assertEqual(code, 200)
            self.assertIn('data-nom="obsia"', corps)
        finally:
            formulaire.arreter(serveur)

    def test_post_405(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            code, _ = self._requete(url, method="POST", corps=b"modules=obsia")
            self.assertEqual(code, 405)
        finally:
            formulaire.arreter(serveur)

    def test_autres_methodes_405(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            for methode in ("PUT", "DELETE", "PATCH"):
                code, _ = self._requete(url, method=methode)
                self.assertEqual(code, 405, "méthode %s" % methode)
        finally:
            formulaire.arreter(serveur)

    def test_liaison_127_0_0_1(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            self.assertEqual(serveur.server_address[0], "127.0.0.1")
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            jeton = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("t")
            self.assertTrue(jeton, "le jeton doit être présent dans l'URL")
        finally:
            formulaire.arreter(serveur)

    def test_arret_propriete(self):
        url, serveur = formulaire.demarrer(SONE)
        formulaire.arreter(serveur)
        # Le socket d'écoute est fermé : plus aucune connexion n'aboutit.
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(url, timeout=3)


class ContenuHtmlTests(_BaseFormulaire):
    def test_case_non_cochee_si_verdict_absent(self):
        corps = self._page_servie()
        # Verdict « absent » (faux) : la case est décochée.
        self.assertNotIn("checked", self._input_dans(self._bloc_module(corps, "obsia-ui")))
        # Verdict indécidable (null) et détecté (vrai) : la case reste cochée.
        self.assertIn("checked", self._input_dans(self._bloc_module(corps, "moteur-local")))
        self.assertIn("checked", self._input_dans(self._bloc_module(corps, "obsia")))

    def test_essentiel_non_modifiable(self):
        corps = self._page_servie()
        bloc = self._bloc_module(corps, "obsia")
        self.assertIn('class="module essentiel"', bloc)
        entree = self._input_dans(bloc)
        self.assertIn("checked", entree)
        self.assertIn("disabled", entree)

    def test_echappement_html(self):
        corps = self._page_servie()
        # Le balisage brut doit être neutralisé ; l'échappé doit être présent.
        self.assertNotIn("<script>", corps)
        self.assertIn("&lt;script&gt;", corps)
        self.assertIn("outil &lt;script&gt; &amp; co", corps)


class AucunEcritureTests(_BaseFormulaire):
    def test_rien_d_ecrit_sur_disque(self):
        # Le serveur (lecture seule) ne doit créer aucun fichier : ni session,
        # ni réponses, ni journal. On mesure le dossier du module, avant et
        # après un GET et un POST.
        dossier = _os.path.dirname(_os.path.abspath(formulaire.__file__))
        avant = set(_os.listdir(dossier))
        url, serveur = formulaire.demarrer(SONE)
        try:
            self._requete(url)
            self._requete(url, method="POST", corps=b"modules=obsia")
        finally:
            formulaire.arreter(serveur)
        apres = set(_os.listdir(dossier))
        nouveaux = apres - avant
        self.assertEqual(nouveaux, set(),
                         "le formulaire a écrit sur disque : %s" % nouveaux)


if __name__ == "__main__":
    unittest.main()
