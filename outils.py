"""outils.py — Téléchargement et installation des outils épinglés (sops, age).

FR: Module d'installation des outils binaires épinglés par ``versions.json``.
Chaque outil est téléchargé, son empreinte SHA-256 est vérifiée, puis seuls
les membres d'archive listés sont extraits dans le dossier des outils, HORS
du coffre. Les cibles sont écrites via fichier temporaire + ``os.replace``.

EN: Pinned binary tool installer (sops, age). Each tool is downloaded, its
SHA-256 digest is verified, then only the listed archive members are
extracted into the tools directory, OUTSIDE the vault. Targets are written
through a temporary file + ``os.replace``.

Bibliothèque standard uniquement. Les tests mockent ``urllib.request.urlopen``
(aucun réseau).
"""
import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Dict


class OutilError(Exception):
    """FR/EN base error for the tools installer (bilingual message)."""

    def __init__(self, fr: str, en: str) -> None:
        self.fr = fr
        self.en = en
        super().__init__(f"{fr} — {en}")


class OutilNonSupporte(OutilError):
    """FR: Plateforme non supportée / EN: Unsupported platform."""

    def __init__(self, plateforme: str = "") -> None:
        super().__init__(
            f"Plateforme non supportée : {plateforme}",
            f"Unsupported platform: {plateforme}",
        )
        self.plateforme = plateforme


class EmpreinteInvalide(OutilError):
    """FR: Empreinte SHA-256 invalide / EN: Invalid SHA-256 digest."""

    def __init__(self, attendu: str, obtenu: str, nom: str = "") -> None:
        super().__init__(
            f"Empreinte SHA-256 invalide pour {nom} : attendu {attendu}, obtenu {obtenu}",
            f"Invalid SHA-256 digest for {nom}: expected {attendu}, got {obtenu}",
        )
        self.attendu = attendu
        self.obtenu = obtenu
        self.nom = nom


class MembreInvalide(OutilError):
    """FR: Membre d'archive invalide / EN: Invalid archive member."""

    def __init__(self, membre: str, pourquoi: str = "") -> None:
        super().__init__(
            f"Membre d'archive invalide : {membre} ({pourquoi})",
            f"Invalid archive member: {membre} ({pourquoi})",
        )
        self.membre = membre
        self.pourquoi = pourquoi


def plateforme() -> str:
    """FR: Détecte la plateforme / EN: Detects the platform.

    Returns:
        "linux-x64" or "windows-x64".

    Raises:
        OutilNonSupporte: si la plateforme/architecture n'est pas supportée.
    """
    if sys.platform.startswith("win"):
        arch = os.environ.get("PROCESSOR_ARCHITECTURE", "").strip().lower()
        if arch in ("amd64", "x86_64"):
            return "windows-x64"
        raise OutilNonSupporte(f"windows/{arch or 'architecture inconnue'}")
    if sys.platform.startswith("linux"):
        machine = os.uname().machine if hasattr(os, "uname") else ""
        if machine in ("x86_64", "amd64"):
            return "linux-x64"
        raise OutilNonSupporte(f"linux/{machine or 'architecture inconnue'}")
    raise OutilNonSupporte(sys.platform)


def dossier_outils() -> Path:
    """FR/EN: Dossier des outils, HORS du coffre.

    Linux : ``$XDG_DATA_HOME/obsia/bin`` sinon ``~/.local/share/obsia/bin``.
    Windows : ``%LOCALAPPDATA%\\obsia\\bin``.
    """
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA", "").strip()
        if not local:
            local = str(Path.home() / "AppData" / "Local")
        return Path(local) / "obsia" / "bin"
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg:
        base = Path(xdg)
    else:
        base = Path.home() / ".local" / "share"
    return base / "obsia" / "bin"


def installer_outil(nom: str, entree: Dict, dossier) -> str:
    """FR/EN: Installe un outil épinglé à partir d'une entrée de ``versions.json``.

    Args:
        nom: Nom de l'outil (ex. "sops", "age") — pour les messages.
        entree: Dictionnaire de plateforme : {"url", "sha256", "type", "fichiers"}.
            "fichiers" mappe chaque membre d'archive (source) vers une cible.
        dossier: Dossier cible des outils (Path ou str).

    Returns:
        "deja-present" si toutes les cibles existent et ont l'empreinte épinglée
        (aucun téléchargement), sinon "installe".

    Raises:
        EmpreinteInvalide: si l'empreinte SHA-256 ne correspond pas.
        MembreInvalide: si un membre d'archive est absolu, contient "..", ou absent.
    """
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    fichiers: Dict[str, str] = entree["fichiers"]
    type_ = entree["type"]
    url = entree["url"]
    sha256_attendu = entree["sha256"]

    # Validation de tous les noms (source + cible) AVANT tout téléchargement.
    for source, cible in fichiers.items():
        _valider_membre(source)
        _valider_membre(cible)

    # Idempotence : toutes les cibles présentes ET conformes à leur empreinte →
    # ne fait rien. Un fichier présent mais différent (corrompu, autre version,
    # substitué) est réinstallé, jamais conservé en silence.
    empreintes: Dict[str, str] = entree.get("empreintes", {})
    cibles = {cible: dossier / cible for cible in fichiers.values()}
    if all(c.is_file() for c in cibles.values()) and all(
        nom_cible in empreintes and _sha256_fichier(chemin) == empreintes[nom_cible]
        for nom_cible, chemin in cibles.items()
    ):
        return "deja-present"

    tmp_download = None
    try:
        tmp_download = _telecharger(url, dossier)
        data = tmp_download.read_bytes()
        obtenu = hashlib.sha256(data).hexdigest()
        if obtenu != sha256_attendu:
            raise EmpreinteInvalide(sha256_attendu, obtenu, nom)
        _extraire(type_, tmp_download, data, fichiers, dossier, empreintes, nom)
        return "installe"
    finally:
        # Supprime tout temporaire, même en cas d'exception.
        if tmp_download is not None and tmp_download.exists():
            tmp_download.unlink()


def _valider_membre(nom: str) -> None:
    """FR/EN: Refuse tout chemin absolu ou contenant '..'."""
    # Jugé à la fois en POSIX et en Windows : sous Windows, « /etc/age » n'est pas
    # « absolu » (pas de lecteur) mais écrirait quand même à la racine du disque.
    posix, windows = PurePosixPath(nom), PureWindowsPath(nom)
    if posix.is_absolute() or windows.is_absolute() or windows.root or windows.drive:
        raise MembreInvalide(nom, "chemin absolu")
    if ".." in posix.parts or ".." in windows.parts:
        raise MembreInvalide(nom, "contient '..'")


def _telecharger(url: str, dossier: Path) -> Path:
    """FR/EN: Télécharge ``url`` vers un fichier temporaire du même dossier (timeout 120 s).

    Le temporaire est supprimé si le téléchargement échoue.
    """
    fd, tmp_path = tempfile.mkstemp(dir=str(dossier), prefix=".~telechargement-")
    try:
        with os.fdopen(fd, "wb") as f:
            with urllib.request.urlopen(url, timeout=120) as resp:
                shutil.copyfileobj(resp, f)
        return Path(tmp_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _ecrir_cible(dossier: Path, nom_cible: str, data: bytes) -> None:
    """FR/EN: Écrit la cible via fichier temporaire + ``os.replace``, chmod 0755 hors Windows."""
    cible = dossier / nom_cible
    _valider_membre(nom_cible)
    fd, tmp_path = tempfile.mkstemp(dir=str(dossier), prefix=".~cible-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if os.name != "nt":
            os.chmod(tmp_path, 0o755)
        os.replace(tmp_path, str(cible))
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def _sha256_fichier(chemin: Path) -> str:
    """FR/EN: Empreinte SHA-256 d'un fichier, lu par blocs."""
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def _verifier_cible(nom_cible: str, data: bytes, empreintes: Dict[str, str], nom: str) -> None:
    """FR/EN: Refuse un fichier extrait dont l'empreinte diffère de celle épinglée."""
    attendu = empreintes.get(nom_cible)
    if attendu is None:
        return
    obtenu = hashlib.sha256(data).hexdigest()
    if obtenu != attendu:
        raise EmpreinteInvalide(attendu, obtenu, f"{nom}/{nom_cible}")


def _extraire(type_: str, tmp_path: Path, data: bytes, fichiers: Dict[str, str], dossier: Path,
              empreintes: Dict[str, str] = None, nom: str = "") -> None:
    """FR/EN: Extrait UNIQUEMENT les membres listés, selon ``type``. Jamais extractall."""
    if type_ == "binaire":
        # Le téléchargement est lui-même le binaire : un seul membre.
        if len(fichiers) != 1:
            raise MembreInvalide("binaire", "type 'binaire' attend un seul membre")
        (_source, cible), = fichiers.items()
        _verifier_cible(cible, data, empreintes or {}, nom)
        _ecrir_cible(dossier, cible, data)
    elif type_ == "tar.gz":
        with tarfile.open(str(tmp_path), "r:gz") as tf:
            for source, cible in fichiers.items():
                _extraire_tar(tf, source, cible, dossier, empreintes or {}, nom)
    elif type_ == "zip":
        with zipfile.ZipFile(str(tmp_path)) as zf:
            for source, cible in fichiers.items():
                _extraire_zip(zf, source, cible, dossier, empreintes or {}, nom)
    else:
        raise MembreInvalide(type_, "type d'archive non supporté")


def _extraire_tar(tf: tarfile.TarFile, source: str, cible: str, dossier: Path,
                  empreintes: Dict[str, str], nom: str) -> None:
    """FR/EN: Extrait un membre d'une archive tar.gz vers sa cible."""
    try:
        member = tf.getmember(source)
    except KeyError:
        raise MembreInvalide(source, "membre absent de l'archive")
    _valider_membre(member.name)  # défense en profondeur
    data = tf.extractfile(member).read()
    _verifier_cible(cible, data, empreintes, nom)
    _ecrir_cible(dossier, cible, data)


def _extraire_zip(zf: zipfile.ZipFile, source: str, cible: str, dossier: Path,
                  empreintes: Dict[str, str], nom: str) -> None:
    """FR/EN: Extrait un membre d'une archive zip vers sa cible."""
    if source not in zf.namelist():
        raise MembreInvalide(source, "membre absent de l'archive")
    info = zf.getinfo(source)
    _valider_membre(info.filename)  # défense en profondeur
    data = zf.read(source)
    _verifier_cible(cible, data, empreintes, nom)
    _ecrir_cible(dossier, cible, data)
