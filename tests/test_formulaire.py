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

    def _demarrer(self, sonde=SONE, appliquer=None):
        """``demarrer`` avec une fonction ``appliquer`` par défaut bidon."""
        if appliquer is None:
            appliquer = lambda modules: (True, "OK")
        return formulaire.demarrer(sonde, appliquer)

    def _requete(self, url, method="GET", corps=None, langue=None):
        """Une requête vers le serveur ; renvoie ``(code, corps_en_utf8)``."""
        req = urllib.request.Request(url, method=method)
        if langue is not None:
            req.add_header("Accept-Language", langue)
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
        url, serveur = self._demarrer()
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

    def _post(self, url, corps_texte, host=None):
        corps = corps_texte.encode("utf-8")
        if host is None:
            return self._requete(url, method="POST", corps=corps)
        return self._requete_host(url, host, method="POST", corps=corps)[:2]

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


    def _requete_langue(self, url, langue=None, method="GET", corps=None):
        u = urllib.parse.urlparse(url)
        cible = (u.path if u.path else "/") + (("?" + u.query) if u.query else "")
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
        try:
            conn.putrequest(method, cible, skip_host=True)
            conn.putheader("Host", "127.0.0.1:%d" % u.port)
            if langue is not None:
                conn.putheader("Accept-Language", langue)
            if corps is not None:
                conn.putheader("Content-Length", str(len(corps)))
                conn.putheader("Content-Type", "application/x-www-form-urlencoded")
            conn.endheaders()
            if corps is not None:
                conn.send(corps)
            r = conn.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            conn.close()


class AccesReseauTests(_BaseFormulaire):
    def test_403_sans_jeton(self):
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            sans = "%s://%s/" % (u.scheme, u.netloc)
            code, _ = self._requete(sans)
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_403_jeton_mauvais(self):
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            mauvais = "%s://%s/?t=jeton-qui-n-existe-pas" % (u.scheme, u.netloc)
            code, _ = self._requete(mauvais)
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_200_avec_jeton(self):
        url, serveur = self._demarrer()
        try:
            code, corps = self._requete(url)
            self.assertEqual(code, 200)
            self.assertIn('data-nom="obsia"', corps)
        finally:
            formulaire.arreter(serveur)

    def test_post_sans_jeton_403(self):
        # Un POST sans jeton est refusé comme un GET sans jeton.
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            sans = "%s://%s/" % (u.scheme, u.netloc)
            code, _ = self._requete(sans, method="POST", corps=b"module=obsia")
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_post_host_etranger_403(self):
        url, serveur = self._demarrer()
        try:
            code, _corps, _h = self._requete_host(url, "evil.example",
                                                  method="POST", corps=b"module=obsia")
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_autres_methodes_405(self):
        url, serveur = self._demarrer()
        try:
            for methode in ("PUT", "DELETE", "PATCH"):
                code, _ = self._requete(url, method=methode)
                self.assertEqual(code, 405, "méthode %s" % methode)
        finally:
            formulaire.arreter(serveur)

    def test_liaison_127_0_0_1(self):
        url, serveur = self._demarrer()
        try:
            self.assertEqual(serveur.server_address[0], "127.0.0.1")
            self.assertTrue(url.startswith("http://127.0.0.1:"))
            jeton = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("t")
            self.assertTrue(jeton, "le jeton doit être présent dans l'URL")
        finally:
            formulaire.arreter(serveur)

    def test_arret_propriete(self):
        url, serveur = self._demarrer()
        formulaire.arreter(serveur)
        # Le socket d'écoute est fermé : plus aucune connexion n'aboutit.
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(url, timeout=3)

    def test_403_host_etranger(self):
        # Anti DNS rebinding : un Host autre que 127.0.0.1:<port> ou
        # localhost:<port> est refusé, même si le trafic part bien de 127.0.0.1.
        url, serveur = self._demarrer()
        try:
            code, _corps, _h = self._requete_host(url, "evil.example")
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_403_host_autre_port(self):
        # Même en boucle, un port déclaré dans le Host qui ne correspond pas → 403.
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            code, _corps, _h = self._requete_host(url, "127.0.0.1:%d" % (u.port + 1))
            self.assertEqual(code, 403)
        finally:
            formulaire.arreter(serveur)

    def test_200_host_localhost(self):
        # localhost:<port> est admis, en plus de 127.0.0.1:<port>.
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            code, corps, _h = self._requete_host(url, "localhost:%d" % u.port)
            self.assertEqual(code, 200)
            self.assertIn('data-nom="obsia"', corps)
        finally:
            formulaire.arreter(serveur)

    def test_413_corps_trop_volumineux(self):
        # Plus de 64 Kio de charge utile → 413, sans lire le corps.
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            base = "%s://%s/" % (u.scheme, u.netloc)
            code, _corps = self._requete(base, method="POST", corps=b"x" * (65 * 1024))
            self.assertEqual(code, 413)
        finally:
            formulaire.arreter(serveur)

    def test_413_limite_exacte(self):
        # 64 Kio pile → pas 413 (lecture seule : 405) ; juste au-dessus → 413.
        url, serveur = self._demarrer()
        try:
            u = urllib.parse.urlparse(url)
            base = "%s://%s/" % (u.scheme, u.netloc)
            code_limite, _ = self._requete(base, method="POST", corps=b"x" * (64 * 1024))
            self.assertEqual(code_limite, 403)  # 64 Kio pile : lu, mais jeton absent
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
        url, serveur = self._demarrer()
        try:
            self._requete(url)
            self._requete(url, method="POST", corps=b"module=obsia")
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
        url, serveur = self._demarrer()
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
        url, serveur = self._demarrer()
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


#: Une sonde avec textes FR, et un module sans textes / avec textes non-str.
SONE_TEXTES = json.dumps({
    "schema_version": 1,
    "systeme": {"nom_distribution": "Debian 12"},
    "modules": [
        {"name": "obsia", "essentiel": True, "requiert": [], "verdict": True,
         "textes": {"fr": {"description": "Le socle <b>", "question": "Installer le socle ?"}}},
        {"name": "obsia-ui", "essentiel": False, "requiert": ["obsia"], "verdict": False,
         "textes": {"fr": {"description": "L'interface.", "question": ""}}},
        {"name": "moteur-local", "essentiel": False, "requiert": [], "verdict": None},
        {"name": "etrange", "essentiel": False, "requiert": [], "verdict": None,
         "textes": {"fr": {"description": 123, "question": ["x"]}}},
    ],
})


class _Enregistreur:
    """Une fonction ``appliquer`` qui enregistre ses appels."""

    def __init__(self, resultat=(True, "Installation terminée.")):
        self.resultat = resultat
        self.appels = []

    def __call__(self, choix):
        self.appels.append(choix)
        return self.resultat


class TextesFrTests(_BaseFormulaire):
    def test_question_en_titre_description_en_sous_texte(self):
        url, serveur = self._demarrer(SONE_TEXTES)
        try:
            code, corps = self._requete(url)
            self.assertEqual(code, 200)
            bloc = self._bloc_module(corps, "obsia")
            self.assertIn("<strong>Installer le socle ?</strong>", bloc)
            self.assertIn("Le socle &lt;b&gt;", bloc)
        finally:
            formulaire.arreter(serveur)

    def test_repli_sur_description_puis_nom(self):
        url, serveur = self._demarrer(SONE_TEXTES)
        try:
            _, corps = self._requete(url)
            # question vide -> description en titre, pas de sous-texte doublon.
            bloc_ui = self._bloc_module(corps, "obsia-ui")
            self.assertIn("<strong>L'interface.</strong>", bloc_ui)
            # sans textes du tout -> le name.
            bloc_ml = self._bloc_module(corps, "moteur-local")
            self.assertIn("<strong>moteur-local</strong>", bloc_ml)
        finally:
            formulaire.arreter(serveur)

    def test_textes_non_str_sans_exception(self):
        url, serveur = self._demarrer(SONE_TEXTES)
        try:
            code, corps = self._requete(url)
            self.assertEqual(code, 200)
            bloc = self._bloc_module(corps, "etrange")
            self.assertIn("<strong>etrange</strong>", bloc)
        finally:
            formulaire.arreter(serveur)

    def test_textes_fr_echappes(self):
        url, serveur = self._demarrer(SONE_TEXTES)
        try:
            _, corps = self._requete(url)
            self.assertNotIn("<b>", corps)
            self.assertIn("&lt;b&gt;", corps)
        finally:
            formulaire.arreter(serveur)


class FormulaireHtmlTests(_BaseFormulaire):
    def test_form_post_action_jeton(self):
        url, serveur = self._demarrer()
        try:
            _, corps = self._requete(url, langue="fr")
            jeton = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["t"][0]
            action = "/?t=%s" % jeton
            self.assertIn('<form method="post" action="%s">' % html.escape(action, quote=True),
                          corps)
            self.assertIn('type="submit"', corps)
            self.assertIn("Installer", corps)
        finally:
            formulaire.arreter(serveur)

    def test_cases_nommees_module(self):
        url, serveur = self._demarrer()
        try:
            _, corps = self._requete(url, langue="fr")
            for nom in ("obsia", "obsia-ui", "moteur-local"):
                bloc = self._bloc_module(corps, nom)
                entree = self._input_dans(bloc)
                self.assertIn('name="module"', entree)
                self.assertIn('value="%s"' % html.escape(nom, quote=True), entree)
        finally:
            formulaire.arreter(serveur)

    def test_pas_de_javascript(self):
        url, serveur = self._demarrer()
        try:
            _, corps = self._requete(url, langue="fr")
            self.assertNotIn("<script", corps)
        finally:
            formulaire.arreter(serveur)


class EnvoiPostTests(_BaseFormulaire):
    def test_post_valide_applique_une_fois_ordre_sonde(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, corps = self._post(url, "module=obsia-ui&module=moteur-local")
            self.assertEqual(code, 200, corps)
            self.assertEqual(appli.appels, [{"modules": ["obsia", "obsia-ui", "moteur-local"], "moteur_url": "", "cle": ""}])
        finally:
            formulaire.arreter(serveur)

    def test_doublons_retires_et_essentiel_toujours_present(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, _ = self._post(url, "module=obsia-ui&module=obsia-ui&module=obsia")
            self.assertEqual(code, 200)
            self.assertEqual(appli.appels, [{"modules": ["obsia", "obsia-ui"], "moteur_url": "", "cle": ""}])
        finally:
            formulaire.arreter(serveur)

    def test_module_inconnu_400_sans_appliquer(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, _ = self._post(url, "module=obsia&module=inconnu")
            self.assertEqual(code, 400)
            self.assertEqual(appli.appels, [])
            # Le serveur tourne encore : un POST valide passe après le 400.
            code, _ = self._post(url, "module=obsia-ui")
            self.assertEqual(code, 200)
            self.assertEqual(appli.appels, [{"modules": ["obsia", "obsia-ui"], "moteur_url": "", "cle": ""}])
        finally:
            formulaire.arreter(serveur)

    def test_post_sans_jeton_403_sans_appliquer(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            u = urllib.parse.urlparse(url)
            sans = "%s://%s/" % (u.scheme, u.netloc)
            code, _ = self._requete(sans, method="POST", corps=b"module=obsia")
            self.assertEqual(code, 403)
            self.assertEqual(appli.appels, [])
        finally:
            formulaire.arreter(serveur)

    def test_post_mauvais_host_403(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, _ = self._post(url, "module=obsia", host="evil.example")
            self.assertEqual(code, 403)
            self.assertEqual(appli.appels, [])
        finally:
            formulaire.arreter(serveur)

    def test_deuxieme_post_409(self):
        # Deux POST valides concurrents, appliquer lent (tenu par un Event) :
        # exactement un 200 et un 409, appliquer appelé une seule fois.
        import threading
        appli = _Enregistreur()
        portier = threading.Event()

        def appliquer_lent(modules):
            portier.wait(5)
            return appli(modules)

        url, serveur = self._demarrer(SONE_TEXTES, appliquer_lent)
        resultats = []
        try:
            def poster():
                resultats.append(self._post(url, "module=obsia-ui"))

            t1 = threading.Thread(target=poster)
            t2 = threading.Thread(target=poster)
            t1.start()
            t2.start()
            import time
            time.sleep(0.3)  # les deux requêtes sont arrivées, appliquer bloque
            portier.set()
            t1.join(5)
            t2.join(5)
            codes = sorted(code for code, _ in resultats)
            self.assertEqual(codes, [200, 409])
            self.assertEqual(len(appli.appels), 1)
        finally:
            portier.set()
            formulaire.arreter(serveur)

    def test_appliquer_qui_leve(self):
        # Une exception d'applier ne fuite ni message brut ni trace : la page
        # de résultat porte le nom de l'exception, attendre() aussi, et le
        # serveur s'arrête quand même.
        def applique_qui_leve(modules):
            raise RuntimeError("détail interne /chemin/secret")

        url, serveur = self._demarrer(SONE_TEXTES, applique_qui_leve)
        code, corps = self._post(url, "module=obsia-ui")
        self.assertEqual(code, 200)
        self.assertIn("L'installation a échoué : RuntimeError", corps)
        self.assertNotIn("/chemin/secret", corps)
        self.assertNotIn("Traceback", corps)
        self.assertEqual(formulaire.attendre(serveur, 5),
                         (False, "L'installation a échoué : RuntimeError"))
        with self.assertRaises((urllib.error.URLError, OSError, http.client.HTTPException)):
            urllib.request.urlopen(url, timeout=3)

    def test_serveur_s_arrete_apres_post_et_attendre(self):
        appli = _Enregistreur((True, "Terminé."))
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        code, _ = self._post(url, "module=obsia-ui")
        self.assertEqual(code, 200)
        resultat = formulaire.attendre(serveur, 5)
        self.assertEqual(resultat, (True, "Terminé."))
        with self.assertRaises((urllib.error.URLError, OSError, http.client.HTTPException)):
            urllib.request.urlopen(url, timeout=3)

    def test_attendre_renvoie_none_si_rien(self):
        url, serveur = self._demarrer()
        try:
            self.assertIsNone(formulaire.attendre(serveur, 0.2))
        finally:
            formulaire.arreter(serveur)

    def test_echec_appliquer_message_echappe(self):
        appli = _Enregistreur((False, "Échec <b>grave</b>"))
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        code, corps = self._post(url, "module=obsia-ui")
        self.assertEqual(code, 200)
        self.assertIn("Échec &lt;b&gt;grave&lt;/b&gt;", corps)
        self.assertNotIn("<b>grave</b>", corps)
        self.assertEqual(formulaire.attendre(serveur, 5), (False, "Échec <b>grave</b>"))
        formulaire.arreter(serveur)


class ChampsMoteurEtCleTests(_BaseFormulaire):
    def test_champs_presents(self):
        url, serveur = self._demarrer()
        try:
            _, corps = self._requete(url, langue="fr")
            self.assertIn('type="url"', corps)
            self.assertIn('name="moteur_url"', corps)
            self.assertIn('placeholder="http://127.0.0.1:8090/v1"', corps)
            self.assertIn("Adresse du moteur (compatible OpenAI)", corps)
            self.assertIn('type="password"', corps)
            self.assertIn('name="cle"', corps)
            self.assertIn('autocomplete="off"', corps)
            self.assertIn("Clé d'API (facultative)", corps)
            self.assertNotIn("<script", corps)
        finally:
            formulaire.arreter(serveur)


class ValidationMoteurEtCleTests(_BaseFormulaire):
    def test_appliquer_recoit_le_dict_complet(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, _ = self._post(url, "module=obsia-ui&moteur_url=http://127.0.0.1:8090/v1&cle=sk-test-123")
            self.assertEqual(code, 200)
            self.assertEqual(appli.appels, [{"modules": ["obsia", "obsia-ui"],
                                             "moteur_url": "http://127.0.0.1:8090/v1",
                                             "cle": "sk-test-123"}])
        finally:
            formulaire.arreter(serveur)

    def test_moteur_url_invalide_400(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            for mauvaise in ("ftp://example.com/v1", "http://exa mple.com",
                             "http://\n", "http://", "x" * 2049):
                code, _ = self._post(url, "module=obsia&moteur_url=" +
                                     urllib.parse.quote(mauvaise, safe=""))
                self.assertEqual(code, 400, "moteur_url=%r" % mauvaise)
            self.assertEqual(appli.appels, [])
        finally:
            formulaire.arreter(serveur)

    def test_cle_avec_controle_400(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, _ = self._post(url, "module=obsia&cle=abc%00def")
            self.assertEqual(code, 400)
            self.assertEqual(appli.appels, [])
        finally:
            formulaire.arreter(serveur)

    def test_cle_jAMAIS_dans_les_reponses(self):
        # La clé n'apparaît dans aucune réponse : page de résultat, erreur,
        # ni exception (le nom seul est transmis). Ni dans attendre().
        la_cle = "sk-SUPERSECRET-ne-doit-pas-fuir-123"

        def applique_qui_leve(choix):
            raise RuntimeError("boom " + choix["cle"])

        url, serveur = self._demarrer(SONE_TEXTES, applique_qui_leve)
        code, corps = self._post(url, "module=obsia&cle=" + urllib.parse.quote(la_cle))
        self.assertEqual(code, 200)
        self.assertNotIn(la_cle, corps)
        self.assertNotIn("boom", corps)
        resultat = formulaire.attendre(serveur, 5)
        self.assertEqual(resultat[0], False)
        self.assertNotIn(la_cle, resultat[1])
        formulaire.arreter(serveur)

        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, corps = self._post(url, "module=obsia&cle=" + urllib.parse.quote(la_cle))
            self.assertEqual(code, 200)
            self.assertNotIn(la_cle, corps)
            code, corps = self._post2(url)  # 409 après installation
            self.assertNotIn(la_cle, corps)
        finally:
            formulaire.arreter(serveur)

    def _post2(self, url):
        # Le serveur peut déjà être arrêté (auto-arrêt) : aucune réponse non plus.
        req = urllib.request.Request(url, method="POST", data=b"module=obsia")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.getcode(), r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")
        except (urllib.error.URLError, OSError):
            return None, ""


if __name__ == "__main__":
    unittest.main()


class NoteLancementTests(_BaseFormulaire):
    def test_page_resultat_porte_la_note_lancement(self):
        appli = _Enregistreur()
        url, serveur = formulaire.demarrer(
            SONE_TEXTES, appli,
            note_lancement="OBSIA-UI démarre dans le terminal.")
        try:
            code, corps = self._post(url, "module=obsia-ui")
            self.assertEqual(code, 200)
            self.assertIn("OBSIA-UI démarre dans le terminal.", corps)
        finally:
            formulaire.arreter(serveur)

    def test_page_resultat_sans_note_par_defaut(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_TEXTES, appli)
        try:
            code, corps = self._post(url, "module=obsia-ui")
            self.assertEqual(code, 200)
            self.assertNotIn("terminal", corps)
        finally:
            formulaire.arreter(serveur)


SONE_BILINGUE = json.dumps({
    "schema_version": 1,
    "systeme": {"nom_distribution": "Debian 12"},
    "modules": [
        {"name": "obsia", "essentiel": True, "requiert": [], "verdict": True,
         "textes": {"fr": {"description": "Le socle.", "question": "Socle ?"},
                    "en": {"description": "The core.", "question": "Core?"}}},
        {"name": "only-fr", "essentiel": False, "requiert": [], "verdict": None,
         "textes": {"fr": {"description": "Seulement FR <b>", "question": ""}}},
    ],
})


class BilingueTests(_BaseFormulaire):
    """T2.7 — langue lue dans Accept-Language à chaque requête, aucun état."""

    def test_fr_si_preferee(self):
        url, serveur = self._demarrer(SONE_BILINGUE)
        try:
            code, corps = self._requete_langue(url, "fr-FR,fr;q=0.9")
            self.assertEqual(code, 200)
            self.assertIn('<html lang="fr">', corps)
            self.assertIn("Socle ?", corps)
            self.assertIn("Le socle.", corps)
            self.assertIn("Installer", corps)
        finally:
            formulaire.arreter(serveur)

    def test_en_si_preferee_ou_absent(self):
        url, serveur = self._demarrer(SONE_BILINGUE)
        try:
            for langue in ("en-US,en;q=0.8", None, "malformé ;;"):
                code, corps = self._requete_langue(url, langue)
                self.assertEqual(code, 200)
                self.assertIn('<html lang="en">', corps)
                self.assertIn("Core?", corps)
                self.assertIn("Install", corps)
        finally:
            formulaire.arreter(serveur)

    def test_de_prefere_fr_en_second_choisit_en(self):
        url, serveur = self._demarrer(SONE_BILINGUE)
        try:
            code, corps = self._requete_langue(url, "de, fr;q=0.5")
            self.assertIn('<html lang="en">', corps)
        finally:
            formulaire.arreter(serveur)

    def test_repli_en_puis_fr_puis_name(self):
        url, serveur = self._demarrer(SONE_BILINGUE)
        try:
            _, corps_en = self._requete_langue(url, "en")
            # only-fr n'a pas de textes.en : repli sur le FR en page EN.
            self.assertIn("Seulement FR &lt;b&gt;", corps_en)
            _, corps_fr = self._requete_langue(url, "fr")
            self.assertIn("Seulement FR &lt;b&gt;", corps_fr)
        finally:
            formulaire.arreter(serveur)

    def test_page_resultat_et_400_dans_la_langue_choisie(self):
        appli = _Enregistreur()
        url, serveur = self._demarrer(SONE_BILINGUE, appli)
        try:
            code, corps = self._requete_langue(url, "en", method="POST",
                                               corps=b"module=inconnu")
            self.assertEqual(code, 400)
            self.assertIn("Invalid", corps)
            code, corps = self._requete_langue(url, "fr", method="POST",
                                               corps=b"module=obsia")
            self.assertEqual(code, 200)
            self.assertIn('<html lang="fr">', corps)
            self.assertIn("Installation terminée.", corps)
        finally:
            formulaire.arreter(serveur)


class EtatsBilinguesTests(_BaseFormulaire):
    """T2.7 — les états de sonde (_ETATS) suivent la langue de la page."""

    def test_etats_en_et_fr(self):
        url, serveur = self._demarrer(SONE_BILINGUE)
        try:
            _, corps_en = self._requete_langue(url, "en")
            self.assertIn("detected", corps_en)
            self.assertNotIn("détecté", corps_en)
            _, corps_fr = self._requete_langue(url, "fr")
            self.assertIn("détecté", corps_fr)
            self.assertNotIn("detected", corps_fr)
        finally:
            formulaire.arreter(serveur)
