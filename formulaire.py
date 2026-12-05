"""formulaire — formulaire d'installation en lecture seule, sur localhost.

FR: Sert la page HTML du formulaire d'installation, construite à partir de la
chaîne JSON de ``--sonder --json`` (celle que ``sonder_machine()`` obtient dans
``amorcer.py``). Lecture seule par principe : n'écrit rien sur disque, ne
traite aucun POST (405), ne tient aucun état (ni session, ni fichier de
réponses). Un jeton à usage unique, exigé dans l'URL (``/?t=<jeton>``), protège
l'accès ; seul l'adresse 127.0.0.1 est admise.

EN: Serves the read-only installation form, built from the ``--sonder --json``
probe string (the one ``sonder_machine()`` captures in ``amorcer.py``). Read
only by design: writes nothing to disk, handles no POST (405), keeps no state
(no session, no response file). A one-time token in the URL (``/?t=<token>``)
guards access; only 127.0.0.1 is accepted.

FR: T2.1 — pas de branchement dans ``main()`` d'``amorcer.py`` (c'est T2.4).
EN: T2.1 — not yet wired into ``amorcer.py`` ``main()`` (that is T2.4).
"""

import html
import hmac
import ipaddress
import json
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# Le formulaire n'écrit aucun fichier : ni bytecode, ni journal, rien.
sys.dont_write_bytecode = True

#: L'état d'une sonde, mêmes libellés FR que l'installeur (``etat_sonde``).
#: Les clés ``True``/``False``/``None`` correspondent aux verdicts du JSON.
_ETATS = {True: "détecté", False: "absent", None: "indécidable"}

#: Les libellés FR de la machine, dans l'ordre de l'installeur ; mêmes clés que
#: le dictionnaire ``systeme`` du JSON de sonde.
_SYSTEME = (
    ("nom_distribution", "Distribution"),
    ("gestionnaire_paquets", "Gestionnaire de paquets"),
    ("conteneurs", "Conteneurs"),
    ("init", "Init"),
    ("coffre_parent", "Coffre parent"),
)


def _libelle_module(m):
    """Le texte FR d'un module : le libellé de l'installeur s'il est là, sinon le nom.

    Le JSON de sonde ne porte aujourd'hui que ``name`` ; les ``description`` et
    ``question`` de l'installeur apparaîtront quand le schéma les ajoutera.
    """
    return m.get("description") or m.get("question") or m.get("name") or ""


def _ligne_module(index, m):
    """La ligne HTML d'un module, tout en échappé.

    Un module ``essentiel`` est affiché fixe : coché et non modifiable. Un autre
    module est coché sauf si la sonde est « absent » (verdict faux).
    """
    nom = m.get("name") or ""
    essentiel = bool(m.get("essentiel"))
    verdict = m.get("verdict")
    requiert = m.get("requiert") or []

    nom_e = html.escape(nom, quote=True)
    titre = html.escape(_libelle_module(m), quote=False)

    cochee = essentiel or (verdict is not False)
    etat = _ETATS.get(verdict, "indécidable")

    attributes = 'type="checkbox" name="modules" value="%s" id="mod-%d"' % (nom_e, index)
    if cochee:
        attributes += " checked"
    if essentiel:
        attributes += " disabled"

    detail = '<span class="etat"> · %s</span>' % html.escape(etat, quote=False)
    if requiert:
        detail += (' <span class="requiert"> · requiert : %s</span>'
                   % html.escape(", ".join(str(r) for r in requiert), quote=False))

    classe = "module essentiel" if essentiel else "module"
    return ('<li class="%s" data-nom="%s">'
            '<input %s>'
            '<label for="mod-%d"><strong>%s</strong>%s</label>'
            '</li>' % (classe, nom_e, attributes, index, titre, detail))


def _section_systeme(systeme):
    """Le bloc « Machine » : les lignes présentes, échappées, ou vide."""
    lignes = []
    for cle, libelle in _SYSTEME:
        valeur = systeme.get(cle)
        if valeur in (None, ""):
            continue
        lignes.append('<dt>%s</dt><dd>%s</dd>'
                      % (html.escape(libelle, quote=False),
                         html.escape(str(valeur), quote=False)))
    if not lignes:
        return ""
    return ('<section aria-label="machine"><h2>Machine</h2>'
            '<dl>%s</dl></section>' % "\n".join(lignes))


def _construire_page(sonde):
    """La page HTML complète du formulaire, tout en échappé."""
    modules = sonde.get("modules")
    if not isinstance(modules, list):
        modules = []
    systeme = sonde.get("systeme")
    if not isinstance(systeme, dict):
        systeme = {}

    corps_modules = "\n".join(_ligne_module(i, m) for i, m in enumerate(modules))
    section_modules = ('<section aria-label="modules"><h2>Modules</h2>'
                       '<ul>%s</ul></section>' % corps_modules)

    return (
        '<!DOCTYPE html>\n'
        '<html lang="fr">\n'
        '<head>\n'
        '<meta charset="utf-8">\n'
        '<title>Installation d\'OBSIA</title>\n'
        '</head>\n'
        '<body>\n'
        '<main>\n'
        '<h1>Installation d\'OBSIA</h1>\n'
        '%s\n'
        '%s\n'
        '<p>Formulaire en lecture seule : les réponses prises en compte à '
        'l\'étape suivante.</p>\n'
        '</main>\n'
        '</body>\n'
        '</html>\n'
    ) % (_section_systeme(systeme), section_modules)


def _fabrique_handler(sonde, jeton):
    """Fabrique la classe de requête pour cette instance (``sonde`` + ``jeton``)."""

    class FormulaireHandler(BaseHTTPRequestHandler):
        _jeton = jeton
        _sonde = sonde

        def _jeton_de_la_requete(self):
            """Le paramètre ``t`` de la requête, ou ``None`` s'il est absent."""
            valeurs = parse_qs(urlparse(self.path).query).get("t", [])
            return valeurs[0] if valeurs else None

        def _verifie_acces(self):
            """Vrai si le client est sur 127.0.0.1 et porte le bon jeton."""
            adresse = self.client_address[0]
            try:
                if not ipaddress.ip_address(adresse).is_loopback:
                    return False
            except ValueError:
                return False
            token = self._jeton_de_la_requete()
            return token is not None and hmac.compare_digest(token, self._jeton)

        def _reponse(self, code, contenu_type, corps):
            self.send_response(code)
            self.send_header("Content-Type", contenu_type)
            self.end_headers()
            self.wfile.write(corps.encode("utf-8"))

        def _draine(self):
            """Écoule la charge utile pour fermer la connexion proprement."""
            try:
                longueur = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                longueur = 0
            if longueur > 0:
                self.rfile.read(longueur)

        def do_GET(self):
            if not self._verifie_acces():
                self._reponse(403, "text/plain; charset=utf-8", "Accès refusé.")
                return
            self._reponse(200, "text/html; charset=utf-8", _construire_page(self._sonde))

        def _methode_non_autorisee(self):
            """Tout ce qui n'est pas une lecture : refusé, lecture seule (T2.1)."""
            self._draine()
            self._reponse(405, "text/plain; charset=utf-8", "Méthode non autorisée.")

        do_POST = _methode_non_autorisee
        do_PUT = _methode_non_autorisee
        do_DELETE = _methode_non_autorisee
        do_PATCH = _methode_non_autorisee

        def log_message(self, format, *args):
            """Pas de journal : le formulaire ne laisse aucune trace."""
            pass

    return FormulaireHandler


def demarrer(sonde_json):
    """Démarrer le formulaire et renvoyer ``(url, serveur)``.

    ``sonde_json`` est la chaîne JSON de ``--sonder --json``. Le serveur est lié
    à 127.0.0.1 sur un port aléatoire (port 0) et tourne en arrière-plan ;
    ``url`` porte le jeton d'accès à usage unique. Arrêter : ``arreter(serveur)``.
    """
    sonde = json.loads(sonde_json)
    jeton = secrets.token_urlsafe()
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), _fabrique_handler(sonde, jeton))
    port = serveur.server_address[1]
    thread = threading.Thread(target=serveur.serve_forever, name="formulaire",
                              daemon=True)
    thread.start()
    url = "http://127.0.0.1:%d/?t=%s" % (port, jeton)
    return url, serveur


def arreter(serveur):
    """Arrêter proprement : sortir de ``serve_forever`` puis fermer le socket."""
    serveur.shutdown()
    serveur.server_close()
