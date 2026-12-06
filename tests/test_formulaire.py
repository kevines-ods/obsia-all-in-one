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

import http.client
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

    def _requete_host(self, url, host_envoye, method="GET", corps=None):
        """Une requête brute vers 127.0.0.1, avec l'en-tête Host imposé.

        Seule façon de simuler un rebinding DNS : le trafic part bien vers
        l'adresse de ``url`` (boucle locale), mais l'en-tête Host est celui
        d'un autre domaine. Renvoie ``(code, corps_en_utf8, en_tetes)``.
        """
        u = urllib.parse.urlparse(url)
        cible = (u.path if u.path else "/") + (("?" + u.query) if u.query else "")
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
        try:
            # skip_host=True : pas d'Host auto-injecté par http.client, sinon
            # l'en-tête imposé (celui d'un autre domaine) n'arriverait pas.
            conn.putrequest(method, cible, skip_host=True)
            conn.putheader("Host", host_envoye)
            if corps is not None:
                conn.putheader("Content-Length", str(len(corps)))
            conn.endheaders()
            if corps is not None:
                conn.send(corps)
            reponse = conn.getresponse()
            return reponse.status, reponse.read().decode("utf-8"), dict(reponse.headers)
        finally:
            conn.close()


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

    def test_403_host_etranger(self):
        # Anti DNS rebinding : un Host autre que 127.0.0.1:<port> ou
        # localhost:<port> est refusé, même si le trafic part bien de 127.0.0.1.
        url, serveur = formulaire.demarrer(SONE)
        try:
            code, _corps, _h = self._requete_host(url, "evil.example")
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_403_host_autre_port(self):
        # Même en boucle, un port déclaré dans le Host qui ne correspond pas → 403.
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            code, _corps, _h = self._requete_host(url, "127.0.0.1:%d" % (u.port + 1))
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_200_host_localhost(self):
        # localhost:<port> est admis, en plus de 127.0.0.1:<port>.
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            code, corps, _h = self._requete_host(url, "localhost:%d" % u.port)
            self.assertEqual(code, 200)
            self.assertIn('data-nom="obsia"', corps)
        finally:
            formulaire.arreter(serveur)

    def test_413_corps_trop_volumineux(self):
        # Plus de 64 Kio de charge utile → 413, sans lire le corps.
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            base = "%s://%s/" % (u.scheme, u.netloc)
            code, _corps = self._requete(base, method="POST", corps=b"x" * (65 * 1024))
            self.assertEqual(code, 413)
        finally:
            formulaire.arreter(serveur)

    def test_413_limite_exacte(self):
        # 64 Kio pile → pas 413 (lecture seule : 405) ; juste au-dessus → 413.
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            base = "%s://%s/" % (u.scheme, u.netloc)
            code_limite, _ = self._requete(base, method="POST", corps=b"x" * (64 * 1024))
            self.assertEqual(code_limite, 405)
            code_audela, _ = self._requete(base, method="POST", corps=b"x" * (64 * 1024 + 1))
            self.assertEqual(code_audela, 413)
        finally:
            formulaire.arreter(serveur)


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


#: La valeur attendue de l'en-tête Content-Security-Policy, posé sur toute réponse.
_CSP_ATTENDU = ("default-src 'none'; style-src 'unsafe-inline'; "
                "form-action 'self'; frame-ancestors 'none'")


class EnTetesSecuriteTests(_BaseFormulaire):
    def test_en_tetes_sur_la_page_200(self):
        url, serveur = formulaire.demarrer(SONE)
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=5) as r:
                # HTTPResponse : les en-têtes vivent sur .headers (Message).
                entetes = r.headers
                self.assertEqual(entetes.get("Content-Security-Policy"), _CSP_ATTENDU)
                self.assertEqual(entetes.get("X-Frame-Options"), "DENY")
                self.assertEqual(entetes.get("Referrer-Policy"), "no-referrer")
                self.assertEqual(entetes.get("Cache-Control"), "no-store")
                self.assertEqual(entetes.get("X-Content-Type-Options"), "nosniff")
        finally:
            formulaire.arreter(serveur)

    def test_en_tetes_sur_refus_403(self):
        # Les en-têtes de sécurité sont posés sur TOUTES les réponses, pas
        # seulement sur la page 200 : un refus (403) les porte aussi.
        url, serveur = formulaire.demarrer(SONE)
        try:
            u = urllib.parse.urlparse(url)
            sans = "%s://%s/" % (u.scheme, u.netloc)
            req = urllib.request.Request(sans, method="GET")
            try:
                urllib.request.urlopen(req, timeout=5)
                self.fail("attendu 403")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 403)
                self.assertEqual(e.headers.get("Content-Security-Policy"), _CSP_ATTENDU)
                self.assertEqual(e.headers.get("X-Frame-Options"), "DENY")
                self.assertEqual(e.headers.get("Referrer-Policy"), "no-referrer")
                self.assertEqual(e.headers.get("Cache-Control"), "no-store")
                self.assertEqual(e.headers.get("X-Content-Type-Options"), "nosniff")
        finally:
            formulaire.arreter(serveur)


class DocumentationTests(_BaseFormulaire):
    def test_jeton_valable_pendant_la_vie_du_serveur(self):
        """Le jeton reste valable pour toute la vie du serveur (rechargement inclus).

        Les docstrings ne doivent plus promettre un jeton « à usage unique ».
        """
        for doc in (formulaire.__doc__, formulaire.demarrer.__doc__):
            self.assertIsNotNone(doc)
            self.assertNotIn("usage unique", doc)
            self.assertNotIn("one-time", doc)
        self.assertIn("vie du serveur", formulaire.__doc__)
        self.assertIn("vie du serveur", formulaire.demarrer.__doc__)


if __name__ == "__main__":
    unittest.main()
