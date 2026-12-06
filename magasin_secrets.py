"""magasin_secrets.py — Clé age, règles sops, secrets chiffrés et réglages.

FR: Prépare ce que le lanceur d'OBSIA-UI attend, hors du coffre :
- la clé age (``<config>/sops/age/keys.txt``), créée seulement si elle manque ;
- les règles ``<config>/obsia/.sops.yaml`` ;
- le fichier commun ``secrets.enc.yaml`` (jeton de l'interface) et celui du
  service ``obsia-ui.secrets.enc.yaml`` (témoin ``OBSIA_FICHIER_DE_SERVICE``) ;
- les réglages non secrets ``obsia-ui.env``.
Rien d'existant n'est jamais écrasé : une clé age perdue rendrait tous les
secrets illisibles. Le YAML en clair n'existe qu'en mémoire et passe à sops
par l'entrée standard ; aucun secret n'est écrit en clair ni affiché.

EN: Prepares what the OBSIA-UI launcher expects, outside the vault: age key,
sops rules, the shared and service encrypted secret files, and non-secret
settings. Nothing existing is ever overwritten. The plaintext YAML only lives
in memory and reaches sops through standard input; no secret is ever written
in clear or printed.

Bibliothèque standard + les binaires sops/age installés par ``outils.py``.
"""
import json
import os
import secrets
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Dict

NOM_SERVICE = "obsia-ui"
TEMOIN_DU_SERVICE = "OBSIA_FICHIER_DE_SERVICE"
VARIABLE_JETON = "OBSIA_UI_TOKEN"
VARIABLE_CLE_MODELE = "OBSIA_UI_OPENAI_API_KEY"
VARIABLE_BASE_URL = "OBSIA_UI_OPENAI_BASE_URL"

# Réglages non secrets écrits dans obsia-ui.env (jamais de jeton ni de clé).
# Les noms sont ceux que lit OBSIA-UI (obsia_ui/config.py) ; la CI le vérifie
# sur le dépôt cloné. OBSIA_VAULT_PATH, obligatoire, est ajouté par ecrire_env.
REGLAGES = {"OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "8080"}


class SecretsError(Exception):
    """FR/EN: échec de préparation des secrets (message bilingue, sans valeur secrète)."""

    def __init__(self, fr: str, en: str) -> None:
        self.fr = fr
        self.en = en
        super().__init__(f"{fr} — {en}")


def dossier_config() -> Path:
    """FR/EN: ``$XDG_CONFIG_HOME`` ou ``~/.config`` (Linux), ``%APPDATA%`` (Windows)."""
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "").strip()
        return Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(xdg) if xdg else Path.home() / ".config"


def _exe(dossier_outils: Path, nom: str) -> Path:
    return Path(dossier_outils) / (nom + ".exe" if sys.platform.startswith("win") else nom)


def _derniere_ligne(texte: str) -> str:
    """FR/EN: dernière ligne non vide — seule partie d'une erreur sops rapportée."""
    for ligne in reversed((texte or "").strip().splitlines()):
        if ligne.strip():
            return ligne.strip()
    return ""


def _temporaire(cible: Path) -> Path:
    return cible.parent / f".{cible.name}.partiel-{os.getpid()}"


def _placer_sans_ecraser(tmp: Path, cible: Path) -> None:
    """FR/EN: met ``tmp`` à la place de ``cible`` seulement si ``cible`` n'existe pas.

    Un test ``exists()`` suivi d'un remplacement laisserait une fenêtre où un
    second amorçage concurrent écraserait la clé ou les secrets du premier.
    ``os.link`` échoue atomiquement si la cible existe ; à défaut de liens
    (système de fichiers qui n'en a pas), la cible est réservée par
    ``O_CREAT | O_EXCL`` puis remplie.
    """
    try:
        os.link(tmp, cible)
    except FileExistsError:
        raise SecretsError(f"Le fichier existe déjà, il n'est pas écrasé : {cible}",
                           f"The file already exists and is not overwritten: {cible}")
    except OSError:
        try:
            fd = os.open(cible, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        except FileExistsError:
            raise SecretsError(f"Le fichier existe déjà, il n'est pas écrasé : {cible}",
                               f"The file already exists and is not overwritten: {cible}")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(tmp.read_bytes())
        except BaseException:
            # Une cible à moitié écrite serait prise pour « déjà présente » à la relance.
            cible.unlink(missing_ok=True)
            raise
    tmp.unlink()


def _cle_publique(cle: Path) -> str:
    for ligne in cle.read_text(encoding="utf-8").splitlines():
        if ligne.startswith("# public key: "):
            return ligne.split(": ", 1)[1].strip()
    raise SecretsError(f"Clé publique introuvable dans {cle}",
                       f"Public key not found in {cle}")


def cle_age(config: Path, dossier_outils: Path) -> (str, str):
    """FR/EN: garde la clé existante ou la crée (0600). Renvoie (état, clé publique)."""
    cle = Path(config) / "sops" / "age" / "keys.txt"
    if cle.is_file():
        return "deja-present", _cle_publique(cle)
    cle.parent.mkdir(parents=True, exist_ok=True)
    tmp = _temporaire(cle)
    try:
        r = subprocess.run([str(_exe(dossier_outils, "age-keygen")), "-o", str(tmp)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SecretsError(f"age-keygen a échoué : {_derniere_ligne(r.stderr)}",
                               f"age-keygen failed: {_derniere_ligne(r.stderr)}")
        # age-keygen crée lui-même le fichier en 0600 (O_EXCL) : aucune fenêtre où
        # la clé serait lisible ; le chmod ne fait que le garantir. Sous Windows,
        # la clé hérite des droits de %APPDATA%, propre à l'utilisateur.
        if not sys.platform.startswith("win"):
            os.chmod(tmp, 0o600)
        _placer_sans_ecraser(tmp, cle)
    finally:
        if tmp.exists():
            tmp.unlink()
    return "cree", _cle_publique(cle)


def ecrire_regles_sops(config: Path, cle_publique: str) -> str:
    """FR/EN: écrit ``.sops.yaml`` seulement s'il n'existe pas."""
    regles = Path(config) / "obsia" / ".sops.yaml"
    if regles.exists():
        return "deja-present"
    regles.parent.mkdir(parents=True, exist_ok=True)
    contenu = ("creation_rules:\n"
               "  - path_regex: '.*\\.enc\\.yaml$'\n"
               f"    age: {cle_publique}\n")
    _ecrire_atomique(regles, contenu.encode("utf-8"))
    return "cree"


def _ecrire_atomique(cible: Path, donnees: bytes) -> None:
    tmp = _temporaire(cible)
    try:
        with open(tmp, "wb") as f:
            f.write(donnees)
        _placer_sans_ecraser(tmp, cible)
    finally:
        if tmp.exists():
            tmp.unlink()


def _chiffrer(config: Path, dossier_outils: Path, nom: str, valeurs: Dict[str, str]) -> str:
    """FR/EN: chiffre ``valeurs`` vers ``<config>/obsia/<nom>`` sans clair sur le disque."""
    dossier = Path(config) / "obsia"
    cible = dossier / nom
    if cible.exists():
        return "deja-present"
    # YAML construit en mémoire ; les valeurs (jeton url-safe, nom fixe) ne
    # demandent aucun échappement.
    clair = "".join(f"{cle}: {valeur}\n" for cle, valeur in valeurs.items()).encode("utf-8")
    tmp = _temporaire(cible)
    try:
        # sops ne cherche .sops.yaml que depuis le dossier courant : on s'y place,
        # et --filename-override (nom final, relatif) choisit la règle.
        r = subprocess.run([str(_exe(dossier_outils, "sops")), "encrypt",
                            "--input-type", "yaml", "--output-type", "yaml",
                            "--filename-override", nom, "--output", tmp.name],
                           input=clair, cwd=str(dossier), capture_output=True)
        del clair
        if r.returncode != 0:
            erreur = _derniere_ligne(r.stderr.decode("utf-8", "replace"))
            raise SecretsError(f"sops n'a pas pu chiffrer {nom} : {erreur}",
                               f"sops could not encrypt {nom}: {erreur}")
        _placer_sans_ecraser(tmp, cible)
    finally:
        if tmp.exists():
            tmp.unlink()
    return "cree"


def ecrire_env(config: Path, coffre: Path, moteur_url: str = "") -> str:
    """FR/EN: écrit ``obsia-ui.env`` (réglages NON secrets) seulement s'il n'existe pas.

    Les valeurs sont entre guillemets shell (``shlex.quote``) : le chemin du
    coffre peut porter espaces et accents, et le fichier est aussi sourcé par
    le lanceur bash. ``OBSIA_UI_OPENAI_BASE_URL`` n'est ajoutée qu'à la création,
    si ``moteur_url`` est non vide.
    """
    env = Path(config) / "obsia" / "obsia-ui.env"
    if env.exists():
        return "deja-present"
    env.parent.mkdir(parents=True, exist_ok=True)
    lignes = ["# Réglages d'OBSIA-UI — aucun secret ici (jeton et clés : fichiers sops).",
              "# OBSIA-UI settings — no secret here (token and keys: sops files)."]
    reglages = dict(REGLAGES, OBSIA_VAULT_PATH=str(Path(coffre)))
    if moteur_url:
        reglages[VARIABLE_BASE_URL] = moteur_url
    lignes += [f"{nom}={shlex.quote(valeur)}" for nom, valeur in reglages.items()]
    _ecrire_atomique(env, ("\n".join(lignes) + "\n").encode("utf-8"))
    return "cree"


def _etat_facultatif(cree_ou_existant: str, valeur_fournie: bool) -> str:
    """FR/EN: « ecrrite » à la création avec valeur, « ignoree-existant » si le
    fichier existait, « absente » sinon — jamais la valeur elle-même."""
    if cree_ou_existant == "deja-present":
        return "ignoree-existant"
    return "ecrite" if valeur_fournie else "absente"


def preparer(config: Path, dossier_outils: Path, coffre: Path,
             moteur_url: str = "", cle: str = "") -> Dict[str, str]:
    """FR/EN: clé age → règles → secrets commun et service → réglages.

    ``moteur_url`` et ``cle`` ne sont écrits qu'à la CRÉATION du fichier
    concerné (jamais dans un fichier existant). Renvoie l'état de chaque
    élément (« cree » / « deja-present » / « ecriite » / « ignoree-existant » /
    « absente »), jamais une valeur.
    """
    config = Path(config)
    etat = {}
    etat["cle_age"], publique = cle_age(config, dossier_outils)
    etat["regles"] = ecrire_regles_sops(config, publique)
    etat["secrets_commun"] = _chiffrer(config, dossier_outils, "secrets.enc.yaml",
                                       {VARIABLE_JETON: secrets.token_urlsafe(32)})
    valeurs_service = {TEMOIN_DU_SERVICE: NOM_SERVICE}
    if cle:
        # json.dumps produit un scalaire YAML valide (échappe tout) : la clé
        # passe telle quelle à sops, sans clair sur le disque.
        valeurs_service[VARIABLE_CLE_MODELE] = json.dumps(cle)
    etat["secrets_service"] = _chiffrer(config, dossier_outils,
                                        f"{NOM_SERVICE}.secrets.enc.yaml", valeurs_service)
    etat["cle_modele"] = _etat_facultatif(etat["secrets_service"], bool(cle))
    etat["reglages"] = ecrire_env(config, coffre, moteur_url)
    etat["moteur"] = _etat_facultatif(etat["reglages"], bool(moteur_url))
    return etat
