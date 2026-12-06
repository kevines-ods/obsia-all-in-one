"""formulaire — formulaire d'installation, sur localhost.

FR: Sert la page HTML du formulaire d'installation, construite à partir de la
chaîne JSON de ``--sonder --json`` (celle que ``sonder_machine()`` obtient dans
``amorcer.py``), et traite l'envoi des choix (POST). Aucun écriture disque,
aucun état persistant (ni session, ni fichier de réponses) : le seul état est
en mémoire, le temps de la vie du serveur. Un jeton, exigé dans l'URL
(``/?t=<jeton>``) et valable pour toute la vie du serveur (rechargement de page
inclus), protège l'accès ; seul l'adresse 127.0.0.1 est admise. Le POST est
validé strictement (chaque module doit exister dans la sonde) puis transmis UNE
fois à la fonction ``appliquer`` injectée par l'appelant ; après un POST valide,
la page de résultat est servie puis le serveur s'arrête de lui-même (une seule
installation par serveur : un second POST reçoit 409).

EN: Serves the installation form, built from the ``--sonder --json`` probe
string (the one ``sonder_machine()`` captures in ``amorcer.py``), and handles
the submission (POST). No disk writes, no persistent state (no session, no
response file): the only state is in memory, for the server's lifetime. A token
in the URL (``/?t=<token>``), valid for the server's whole lifetime (page reload
included), guards access; only 127.0.0.1 is accepted. The POST is strictly
validated (each module must exist in the probe) then handed over ONCE to the
caller-injected ``appliquer`` function; after a valid POST, the result page is
served then the server shuts itself down (one install per server: a second POST
gets 409).

FR: T2.2 — ``demarrer(sonde_json, appliquer)`` reçoit la fonction d'application
injectée ; formulaire.py ne lance aucun sous-processus et ne connaît aucun
chemin. Pas encore de branchement dans ``main()`` d'``amorcer.py`` (c'est T2.4).
EN: T2.2 — ``demarrer(sonde_json, appliquer)`` takes the injected apply
function; formulaire.py launches no subprocess and knows no path. Not yet
wired into ``amorcer.py`` ``main()`` (that is T2.4).
"""

import html
import hmac
import ipaddress
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

#: Limite de taille de charge utile : au-delà, on refuse sans lire le corps (413).
_LIMITE_CORPS = 64 * 1024

#: En-têtes de sécurité posés sur toute réponse : lecture seule, aucun script,
#: aucune lecture hors de soi, rien à mettre en cache.
_EN_TETES_SECURITE = (
    ("Content-Security-Policy",
     "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
     "frame-ancestors 'none'"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
)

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


def _textes_fr(m):
    """``(description, question)`` FR d'un module, toujours deux chaînes.

    Toute clé absente ou valeur non-str devient "" : jamais d'exception, le
    repli se fait côté affichage.
    """
    textes = m.get("textes") if isinstance(m, dict) else None
    fr = textes.get("fr") if isinstance(textes, dict) else None
    if not isinstance(fr, dict):
        fr = {}
    description = fr.get("description")
    question = fr.get("question")
    return (description if isinstance(description, str) else "",
            question if isinstance(question, str) else "")


def _ligne_module(index, m):
    """La ligne HTML d'un module, tout en échappé.

    Le titre est la question FR, sinon la description, sinon le nom ; la
    description est reprise en sous-texte si elle n'est pas déjà le titre.
    Un module ``essentiel`` est affiché fixe : coché et non modifiable. Un
    autre module est coché sauf si la sonde est « absent » (verdict faux).
    """
    nom = m.get("name") or ""
    essentiel = bool(m.get("essentiel"))
    verdict = m.get("verdict")
    requiert = m.get("requiert") or []
    description, question = _textes_fr(m)

    nom_e = html.escape(nom, quote=True)
    titre = question or description or nom
    titre_e = html.escape(titre, quote=False)
    sous_texte = ""
    if description and description != titre:
        sous_texte = ' <span class="description">%s</span>' % html.escape(description, quote=False)

    cochee = essentiel or (verdict is not False)
    etat = _ETATS.get(verdict, "indécidable")

    attributes = 'type="checkbox" name="module" value="%s" id="mod-%d"' % (nom_e, index)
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
            '<label for="mod-%d"><strong>%s</strong>%s%s</label>'
            '</li>' % (classe, nom_e, attributes, index, titre_e, sous_texte, detail))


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


def _a_controle(texte):
    """Vrai si la chaîne porte un caractère de contrôle (ou DEL)."""
    return any(ord(c) < 32 or ord(c) == 127 for c in texte)


def _moteur_url_valide(valeur):
    """Vide, ou http/https avec un hôte, ≤ 2048 car., sans contrôle ni espace."""
    if not valeur:
        return True
    if len(valeur) > 2048 or _a_controle(valeur) or any(c.isspace() for c in valeur):
        return False
    p = urlparse(valeur)
    return p.scheme in ("http", "https") and bool(p.hostname)


def _cle_valide(valeur):
    """≤ 4096 car., aucun caractère de contrôle."""
    return len(valeur) <= 4096 and not _a_controle(valeur)


def _construire_page(sonde, action_form):
    """La page HTML complète du formulaire, tout en échappé."""
    modules = sonde.get("modules")
    if not isinstance(modules, list):
        modules = []
    systeme = sonde.get("systeme")
    if not isinstance(systeme, dict):
        systeme = {}

    corps_modules = "\n".join(_ligne_module(i, m) for i, m in enumerate(modules))
    action_e = html.escape(action_form, quote=True)
    champs_moteur = (
        '<fieldset><legend>Moteur de modèles (facultatif)</legend>'
        '<p><label for="moteur_url">Adresse du moteur (compatible OpenAI)</label><br>'
        '<input type="url" name="moteur_url" id="moteur_url" '
        'placeholder="http://127.0.0.1:8090/v1" size="48"></p>'
        '<p><label for="cle">Clé d\'API (facultative)</label><br>'
        '<input type="password" name="cle" id="cle" autocomplete="off" size="48"></p>'
        '</fieldset>')
    section_modules = (
        '<section aria-label="modules"><h2>Modules</h2>'
        '<form method="post" action="%s">'
        '<ul>%s</ul>'
        '%s'
        '<p><button type="submit">Installer</button></p>'
        '</form></section>' % (action_e, corps_modules, champs_moteur))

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
        '</main>\n'
        '</body>\n'
        '</html>\n'
    ) % (_section_systeme(systeme), section_modules)


def _construire_resultat(ok, message, note=""):
    """La page de résultat servie après un POST valide, tout en échappé."""
    titre = "Installation terminée." if ok else "Échec de l'installation."
    return (
        '<!DOCTYPE html>\n'
        '<html lang="fr">\n'
        '<head>\n'
        '<meta charset="utf-8">\n'
        '<title>Installation d\'OBSIA</title>\n'
        '</head>\n'
        '<body>\n'
        '<main>\n'
        '<h1>%s</h1>\n'
        '<p>%s</p>\n'
        '%s\n'
        '</main>\n'
        '</body>\n'
        '</html>\n'
    ) % (html.escape(titre, quote=False), html.escape(message, quote=False),
         '<p>%s</p>' % html.escape(note, quote=False) if note else '')


class _Etat:
    """L'état en mémoire d'une instance : une seule installation par serveur."""

    def __init__(self):
        self.verrou = threading.Lock()
        self.termine = False
        self.resultat = None  # (ok, message) une fois l'installation faite
        self.evenement = threading.Event()


def _fabrique_handler(sonde, jeton, appliquer, etat, action_form, note=""):
    """Fabrique la classe de requête pour cette instance."""

    class FormulaireHandler(BaseHTTPRequestHandler):
        _jeton = jeton
        _sonde = sonde
        _appliquer = staticmethod(appliquer)
        _etat = etat
        _action_form = action_form
        _note = note

        @property
        def _modules_sonde(self):
            """Les modules de la sonde sous forme de liste (ou liste vide)."""
            modules = self._sonde.get("modules")
            return modules if isinstance(modules, list) else []

        def _jeton_de_la_requete(self):
            """Le paramètre ``t`` de la requête, ou ``None`` s'il est absent."""
            valeurs = parse_qs(urlparse(self.path).query).get("t", [])
            return valeurs[0] if valeurs else None

        def _host_autorise(self):
            """Vrai si l'en-tête Host désigne ce serveur (127.0.0.1 ou localhost).

            Contrôle anti DNS rebinding : un client qui pointe 127.0.0.1 mais
            déclare un autre Host ne reçoit pas la page.
            """
            port = self.server.server_address[1]
            h = self.headers.get("Host")
            if h is None:
                return False
            h = h.strip().lower()
            return h in ("127.0.0.1:%d" % port, "localhost:%d" % port)

        def _verifie_acces(self):
            """Vrai si le Host est le nôtre, le client est en boucle, jeton bon."""
            if not self._host_autorise():
                return False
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
            for nom, valeur in _EN_TETES_SECURITE:
                self.send_header(nom, valeur)
            self.end_headers()
            self.wfile.write(corps.encode("utf-8"))

        def _longueur_corps(self):
            """Le Content-Length de la requête (entier >= 0), ou 0 s'il est faux."""
            try:
                longueur = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                longueur = 0
            return longueur if longueur >= 0 else 0

        def _draine(self):
            """Écoule la charge utile ; renvoie 413 si elle dépasse la limite.

            Au-delà de ``_LIMITE_CORPS``, on ne lit rien (413) : on n'absorbe
            pas un corps qu'on refuse, et la réponse fermera la connexion.
            """
            longueur = self._longueur_corps()
            if longueur > _LIMITE_CORPS:
                return 413
            if longueur > 0:
                self.rfile.read(longueur)
            return None

        def do_GET(self):
            if not self._verifie_acces():
                self._reponse(403, "text/plain; charset=utf-8", "Accès refusé.")
                return
            self._reponse(200, "text/html; charset=utf-8",
                          _construire_page(self._sonde, self._action_form))

        def _lire_corps(self):
            """Lit le corps borné, ou renvoie le code d'erreur (413)."""
            longueur = self._longueur_corps()
            if longueur > _LIMITE_CORPS:
                return 413
            if longueur > 0:
                return self.rfile.read(longueur)
            return b""

        def _liste_modules_validee(self, corps):
            """Valide le corps urlencoded et renvoie la liste des modules.

            Chaque ``module`` doit être un name présent dans la sonde, sinon
            ``None`` (400). Doublons retirés ; les ``essentiel`` sont toujours
            ajoutés ; l'ordre est celui de la sonde.
            """
            champs = parse_qs(corps.decode("utf-8", "replace"))
            noms = {m.get("name") for m in self._modules_sonde
                    if isinstance(m, dict)}
            envoyes = champs.get("module", [])
            for valeur in envoyes:
                if valeur not in noms:
                    return None
            moteur_url = champs.get("moteur_url", [""])[0]
            cle = champs.get("cle", [""])[0]
            if not _moteur_url_valide(moteur_url) or not _cle_valide(cle):
                return None
            coches = set(envoyes)
            liste = []
            for m in self._modules_sonde:
                if not isinstance(m, dict):
                    continue
                if m.get("name") in coches or m.get("essentiel"):
                    liste.append(m.get("name"))
            return {"modules": liste, "moteur_url": moteur_url, "cle": cle}

        def do_POST(self):
            if not self._host_autorise():
                self._reponse(403, "text/plain; charset=utf-8", "Accès refusé.")
                return
            corps = self._lire_corps()
            if corps == 413:
                self._reponse(413, "text/plain; charset=utf-8", "Corps trop volumineux.")
                return
            if not self._verifie_acces():
                self._reponse(403, "text/plain; charset=utf-8", "Accès refusé.")
                return
            choix = self._liste_modules_validee(corps)
            if choix is None:
                self._reponse(400, "text/plain; charset=utf-8", "Requête invalide.")
                return
            with self._etat.verrou:
                if self._etat.termine:
                    self._reponse(409, "text/plain; charset=utf-8",
                                  "Installation déjà demandée.")
                    return
                self._etat.termine = True
            try:
                ok, message = self._appliquer(choix)
            except Exception as e:
                # Ni le message brut ni la trace ne sortent : ils peuvent
                # porter des chemins. Le nom de l'exception suffit.
                ok, message = False, "L'installation a échoué : %s" % type(e).__name__
            with self._etat.verrou:
                self._etat.resultat = (ok, message)
                self._etat.evenement.set()
            self._reponse(200, "text/html; charset=utf-8",
                          _construire_resultat(ok, message, self._note))
            # Le serveur s'arrête de lui-même, depuis un autre thread :
            # appeler shutdown() depuis le thread du handler bloquerait.
            threading.Thread(target=arreter, args=(self.server,),
                             name="formulaire-arret", daemon=True).start()

        def _methode_non_autorisee(self):
            """PUT/DELETE/PATCH restent refusés (405)."""
            if not self._host_autorise():
                self._reponse(403, "text/plain; charset=utf-8", "Accès refusé.")
                return
            code = self._draine()
            if code == 413:
                self._reponse(413, "text/plain; charset=utf-8", "Corps trop volumineux.")
                return
            self._reponse(405, "text/plain; charset=utf-8", "Méthode non autorisée.")

        do_PUT = _methode_non_autorisee
        do_DELETE = _methode_non_autorisee
        do_PATCH = _methode_non_autorisee

        def log_message(self, format, *args):
            """Pas de journal : le formulaire ne laisse aucune trace."""
            pass

    return FormulaireHandler


def demarrer(sonde_json, appliquer, note_lancement=""):
    """Démarrer le formulaire et renvoyer ``(url, serveur)``.

    ``sonde_json`` est la chaîne JSON de ``--sonder --json`` ; ``appliquer`` est
    la fonction injectée ``appliquer(choix) -> tuple[bool, str]`` avec
    ``choix = {"modules": [...], "moteur_url": str, "cle": str}``,
    appelée UNE fois après un POST valide. Ce module ne lance aucun
    sous-processus et ne connaît aucun chemin. Le serveur est lié à 127.0.0.1
    sur un port aléatoire (port 0) et tourne en arrière-plan ; ``url`` porte le
    jeton d'accès, valable pour toute la vie du serveur (rechargement de page
    inclus). Après un POST valide, le serveur s'arrête de lui-même — la réponse
    au POST arrive à la fin d'``appliquer`` (elle est synchrone). Arrêter
    sinon : ``arreter(serveur)`` ; attendre la fin : ``attendre(serveur, delai)``.
    """
    sonde = json.loads(sonde_json)
    jeton = secrets.token_urlsafe()
    etat = _Etat()
    serveur = ThreadingHTTPServer(("127.0.0.1", 0),
                                  _fabrique_handler(sonde, jeton, appliquer, etat,
                                                    "/?t=%s" % jeton, note_lancement))
    serveur._etat = etat
    port = serveur.server_address[1]
    thread = threading.Thread(target=serveur.serve_forever, name="formulaire",
                              daemon=True)
    thread.start()
    url = "http://127.0.0.1:%d/?t=%s" % (port, jeton)
    return url, serveur


def attendre(serveur, delai=10.0):
    """Attendre la fin de l'installation côté appelant.

    Renvoie le résultat ``(ok, message)`` si le serveur s'est arrêté après un
    POST valide dans le délai, sinon ``None``.
    """
    etat = getattr(serveur, "_etat", None)
    if etat is None:
        return None
    if etat.evenement.wait(delai):
        return etat.resultat
    return None


def arreter(serveur):
    """Arrêter proprement : sortir de ``serve_forever`` puis fermer le socket."""
    serveur.shutdown()
    serveur.server_close()
