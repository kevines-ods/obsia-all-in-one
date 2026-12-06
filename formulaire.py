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

#: L'état d'une sonde, libellés FR et EN (mêmes libellés que l'installeur côté
#: FR, ``etat_sonde``). Les clés ``True``/``False``/``None`` correspondent aux
#: verdicts du JSON.
_ETATS = {True: {"fr": "détecté", "en": "detected"},
          False: {"fr": "absent", "en": "not found"},
          None: {"fr": "indécidable", "en": "undetermined"}}

#: Les libellés de la machine, dans l'ordre de l'installeur, FR et EN ; mêmes
#: clés que le dictionnaire ``systeme`` du JSON de sonde.
_SYSTEME = (
    ("nom_distribution", {"fr": "Distribution", "en": "Distribution"}),
    ("gestionnaire_paquets", {"fr": "Gestionnaire de paquets", "en": "Package manager"}),
    ("conteneurs", {"fr": "Conteneurs", "en": "Containers"}),
    ("init", {"fr": "Init", "en": "Init"}),
    ("coffre_parent", {"fr": "Coffre parent", "en": "Parent vault"}),
)

#: Libellés propres au formulaire, FR et EN (aucune dépendance).
_LIBELLES = {
    "fr": {
        "titre": "Installation d'OBSIA",
        "machine": "Machine",
        "modules": "Modules",
        "moteur_legend": "Moteur de modèles (facultatif)",
        "moteur_label": "Adresse du moteur (compatible OpenAI)",
        "cle_label": "Clé d'API (facultative)",
        "bouton": "Installer",
        "requiert": "requiert : ",
        "ok": "Installation terminée.",
        "ko": "Échec de l'installation.",
        "acces_refuse": "Accès refusé.",
        "corps_trop_volumineux": "Corps trop volumineux.",
        "methode_non_autorisee": "Méthode non autorisée.",
        "requete_invalide": "Requête invalide.",
        "deja_demandee": "Installation déjà demandée.",
    },
    "en": {
        "titre": "OBSIA installation",
        "machine": "Machine",
        "modules": "Modules",
        "moteur_legend": "Model engine (optional)",
        "moteur_label": "Engine address (OpenAI-compatible)",
        "cle_label": "API key (optional)",
        "bouton": "Install",
        "requiert": "requires: ",
        "ok": "Installation complete.",
        "ko": "Installation failed.",
        "acces_refuse": "Access denied.",
        "corps_trop_volumineux": "Body too large.",
        "methode_non_autorisee": "Method not allowed.",
        "requete_invalide": "Invalid request.",
        "deja_demandee": "Installation already requested.",
    },
}


def _choisir_langue(en_tete):
    """La langue de la page : « fr » si la première langue préférée de
    l'en-tête ``Accept-Language`` commence par « fr », sinon « en ».

    Parseur tolérant, sans dépendance : poids q triés au mieux, en-tête absent
    ou malformé -> « en ». Aucun état : la langue se décide à chaque requête.
    """
    if not en_tete or not isinstance(en_tete, str):
        return "en"
    entrees = []
    for morceau in en_tete.split(","):
        morceau = morceau.strip()
        if not morceau:
            continue
        langue, _, params = morceau.partition(";")
        q = 1.0
        for param in params.split(";"):
            param = param.strip()
            if param.startswith("q="):
                try:
                    q = float(param[2:])
                except ValueError:
                    q = 0.0
        entrees.append((q, langue.strip().lower()))
    if not entrees:
        return "en"
    entrees.sort(key=lambda e: e[0], reverse=True)
    premiere = entrees[0][1]
    return "fr" if premiere.startswith("fr") else "en"


def _textes_langue(m, langue):
    """``(description, question)`` d'un module dans la langue choisie, repli
    sur l'autre langue, toujours deux chaînes.

    Toute clé absente ou valeur non-str devient "" : jamais d'exception, le
    repli se fait côté affichage (puis sur le nom du module).
    """
    textes = m.get("textes") if isinstance(m, dict) else None
    if not isinstance(textes, dict):
        textes = {}
    autre = "en" if langue == "fr" else "fr"
    fr = textes.get(langue) if isinstance(textes.get(langue), dict) else {}
    repli = textes.get(autre) if isinstance(textes.get(autre), dict) else {}

    def _champ(cle):
        for source in (fr, repli):
            valeur = source.get(cle)
            if isinstance(valeur, str) and valeur:
                return valeur
        return ""

    return (_champ("description"), _champ("question"))


def _ligne_module(index, m, langue, lib):
    """La ligne HTML d'un module, tout en échappé.

    Le titre est la question dans la langue choisie (repli autre langue, puis
    nom), la description en sous-texte si elle n'est pas déjà le titre.
    Un module ``essentiel`` est affiché fixe : coché et non modifiable. Un
    autre module est coché sauf si la sonde est « absent » (verdict faux).
    """
    nom = m.get("name") or ""
    essentiel = bool(m.get("essentiel"))
    verdict = m.get("verdict")
    requiert = m.get("requiert") or []
    description, question = _textes_langue(m, langue)

    nom_e = html.escape(nom, quote=True)
    titre = question or description or nom
    titre_e = html.escape(titre, quote=False)
    sous_texte = ""
    if description and description != titre:
        sous_texte = ' <span class="description">%s</span>' % html.escape(description, quote=False)

    cochee = essentiel or (verdict is not False)
    etat = _ETATS.get(verdict, _ETATS[None])[langue]

    attributes = 'type="checkbox" name="module" value="%s" id="mod-%d"' % (nom_e, index)
    if cochee:
        attributes += " checked"
    if essentiel:
        attributes += " disabled"

    detail = '<span class="etat"> · %s</span>' % html.escape(etat, quote=False)
    if requiert:
        detail += (' <span class="requiert"> · %s%s</span>'
                   % (lib["requiert"],
                      html.escape(", ".join(str(r) for r in requiert), quote=False)))

    classe = "module essentiel" if essentiel else "module"
    return ('<li class="%s" data-nom="%s">'
            '<input %s>'
            '<label for="mod-%d"><strong>%s</strong>%s%s</label>'
            '</li>' % (classe, nom_e, attributes, index, titre_e, sous_texte, detail))


def _section_systeme(systeme, langue, lib):
    """Le bloc « Machine » : les lignes présentes, échappées, ou vide."""
    lignes = []
    for cle, libelle in _SYSTEME:
        valeur = systeme.get(cle)
        if valeur in (None, ""):
            continue
        lignes.append('<dt>%s</dt><dd>%s</dd>'
                      % (html.escape(libelle[langue], quote=False),
                         html.escape(str(valeur), quote=False)))
    if not lignes:
        return ""
    return ('<section aria-label="machine"><h2>%s</h2>'
            '<dl>%s</dl></section>' % (html.escape(lib["machine"], quote=False),
                                       "\n".join(lignes)))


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


def _construire_page(sonde, action_form, langue):
    """La page HTML complète du formulaire, tout en échappé, dans la langue."""
    lib = _LIBELLES[langue]
    modules = sonde.get("modules")
    if not isinstance(modules, list):
        modules = []
    systeme = sonde.get("systeme")
    if not isinstance(systeme, dict):
        systeme = {}

    corps_modules = "\n".join(_ligne_module(i, m, langue, lib)
                               for i, m in enumerate(modules))
    action_e = html.escape(action_form, quote=True)
    champs_moteur = (
        '<fieldset><legend>%s</legend>'
        '<p><label for="moteur_url">%s</label><br>'
        '<input type="url" name="moteur_url" id="moteur_url" '
        'placeholder="http://127.0.0.1:8090/v1" size="48"></p>'
        '<p><label for="cle">%s</label><br>'
        '<input type="password" name="cle" id="cle" autocomplete="off" size="48"></p>'
        '</fieldset>' % (html.escape(lib["moteur_legend"], quote=False),
                          html.escape(lib["moteur_label"], quote=False),
                          html.escape(lib["cle_label"], quote=False)))
    section_modules = (
        '<section aria-label="modules"><h2>%s</h2>'
        '<form method="post" action="%s">'
        '<ul>%s</ul>'
        '%s'
        '<p><button type="submit">%s</button></p>'
        '</form></section>' % (html.escape(lib["modules"], quote=False), action_e,
                               corps_modules, champs_moteur,
                               html.escape(lib["bouton"], quote=False)))

    return (
        '<!DOCTYPE html>\n'
        '<html lang="%s">\n'
        '<head>\n'
        '<meta charset="utf-8">\n'
        '<title>%s</title>\n'
        '</head>\n'
        '<body>\n'
        '<main>\n'
        '<h1>%s</h1>\n'
        '%s\n'
        '%s\n'
        '</main>\n'
        '</body>\n'
        '</html>\n'
    ) % (langue, html.escape(lib["titre"], quote=False),
         html.escape(lib["titre"], quote=False),
         _section_systeme(systeme, langue, lib), section_modules)


def _construire_resultat(ok, message, langue, note=""):
    """La page de résultat servie après un POST valide, tout en échappé."""
    lib = _LIBELLES[langue]
    titre = lib["ok"] if ok else lib["ko"]
    return (
        '<!DOCTYPE html>\n'
        '<html lang="%s">\n'
        '<head>\n'
        '<meta charset="utf-8">\n'
        '<title>%s</title>\n'
        '</head>\n'
        '<body>\n'
        '<main>\n'
        '<h1>%s</h1>\n'
        '<p>%s</p>\n'
        '%s\n'
        '</main>\n'
        '</body>\n'
        '</html>\n'
    ) % (langue, html.escape(lib["titre"], quote=False),
         html.escape(titre, quote=False), html.escape(message, quote=False),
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

        def _langue(self):
            """La langue de CETTE requête, d'après Accept-Language (jamais mémorisée)."""
            return _choisir_langue(self.headers.get("Accept-Language"))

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
            langue = self._langue()
            self._reponse(200, "text/html; charset=utf-8",
                          _construire_page(self._sonde, self._action_form, langue))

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
            langue = self._langue()
            lib = _LIBELLES[langue]
            if not self._host_autorise():
                self._reponse(403, "text/plain; charset=utf-8", lib["acces_refuse"])
                return
            corps = self._lire_corps()
            if corps == 413:
                self._reponse(413, "text/plain; charset=utf-8", lib["corps_trop_volumineux"])
                return
            if not self._verifie_acces():
                self._reponse(403, "text/plain; charset=utf-8", lib["acces_refuse"])
                return
            choix = self._liste_modules_validee(corps)
            if choix is None:
                self._reponse(400, "text/plain; charset=utf-8", lib["requete_invalide"])
                return
            with self._etat.verrou:
                if self._etat.termine:
                    self._reponse(409, "text/plain; charset=utf-8", lib["deja_demandee"])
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
                          _construire_resultat(ok, message, langue, self._note))
            # Le serveur s'arrête de lui-même, depuis un autre thread :
            # appeler shutdown() depuis le thread du handler bloquerait.
            threading.Thread(target=arreter, args=(self.server,),
                             name="formulaire-arret", daemon=True).start()

        def _methode_non_autorisee(self):
            """PUT/DELETE/PATCH restent refusés (405)."""
            lib = _LIBELLES[self._langue()]
            if not self._host_autorise():
                self._reponse(403, "text/plain; charset=utf-8", lib["acces_refuse"])
                return
            code = self._draine()
            if code == 413:
                self._reponse(413, "text/plain; charset=utf-8", lib["corps_trop_volumineux"])
                return
            self._reponse(405, "text/plain; charset=utf-8", lib["methode_non_autorisee"])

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
