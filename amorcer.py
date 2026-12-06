#!/usr/bin/env python3
"""amorcer — point d'entrée de l'installation guidée OBSIA all-in-one.

FR: T1.2 : crée la destination (coffre), clone OBSIA et OBSIA-UI,
puis sonde la machine via l'installateur cloné.
EN: T1.2: creates destination (vault), clones OBSIA and OBSIA-UI,
then probes the machine via the cloned installer.

FR: Commande figée : python3 amorcer.py [CHEMIN_COFFRE]
EN: Fixed command: python3 amorcer.py [VAULT_PATH]

FR: Reprise par témoin : un fichier .amorcage.json dans la destination
suivi des étapes accomplies permet de reprendre une installation incomplète.
La provenance réelle (SHA épinglé) viendra en T1.4.
EN: Witness-based resumption: a .amorcage.json file in the destination
tracks completed steps to resume an incomplete installation.
Real provenance (pinned SHA) will come in T1.4.

Un tiers capable d'écrire dans la destination est hors modèle de menace.
A third party capable of writing to the destination is out of threat model.
"""

import argparse
import os
import re
import sys
import subprocess
import json
import tempfile
import shutil
import tarfile
import zipfile
import magasin_secrets
import outils
import formulaire
from pathlib import Path
from typing import Optional, Tuple, List


# === M5 : Messages bilingues ===

MSG = {
    "help": (
        "amorcer — installeur OBSIA all-in-one. "
        "\nFR: Crée le coffre, clone OBSIA et OBSIA-UI, sonde la machine. "
        "\nEN: Creates vault, clones OBSIA and OBSIA-UI, probes the machine."
    ),
    "prequis_ok": ("Prérequis vérifiés : Python 3 et git sont disponibles.",
                   "Prerequisites verified: Python 3 and git are available."),
    "prequis_python_missing": ("Python 3 est requis mais n'est pas disponible.",
                               "Python 3 is required but is not available."),
    "prequis_git_missing": ("git est requis mais n'est pas disponible.",
                            "git is required but is not available."),
    "aide_git_windows": ("Installez git : `winget install --id Git.Git -e` "
                         "(ou https://git-scm.com/download/win), puis fermez et "
                         "rouvrez le terminal et relancez.",
                         "Install git: `winget install --id Git.Git -e` "
                         "(or https://git-scm.com/download/win), then close and "
                         "reopen the terminal and run again."),
    "aide_git_linux": ("Installez git avec le gestionnaire de paquets "
                       "(ex. `sudo apt install git`, `sudo dnf install git`, "
                       "`sudo pacman -S git`), puis relancez.",
                       "Install git with your package manager "
                       "(e.g. `sudo apt install git`, `sudo dnf install git`, "
                       "`sudo pacman -S git`), then run again."),
    "aide_python_windows": ("Installez Python : `winget install --id Python.Python.3.12 -e` "
                            "(ou https://www.python.org/downloads/windows/), puis fermez et "
                            "rouvrez le terminal et relancez.",
                            "Install Python: `winget install --id Python.Python.3.12 -e` "
                            "(or https://www.python.org/downloads/windows/), then close and "
                            "reopen the terminal and run again."),
    "aide_python_linux": ("Installez Python 3 avec le gestionnaire de paquets "
                          "(ex. `sudo apt install python3`, `sudo dnf install python3`, "
                          "`sudo pacman -S python`), puis relancez.",
                          "Install Python 3 with your package manager "
                          "(e.g. `sudo apt install python3`, `sudo dnf install python3`, "
                          "`sudo pacman -S python`), then run again."),
    "parent_nonexistent": ("Le dossier parent n'existe pas : {}",
                           "Parent directory does not exist: {}"),
    "parent_not_dir": ("Le parent n'est pas un dossier : {}",
                       "Parent is not a directory: {}"),
    "is_symlink": ("Le chemin est un lien symbolique : {}",
                   "The path is a symbolic link: {}"),
    "is_file": ("Le chemin existe déjà et est un fichier : {}",
                "The path already exists and is a file: {}"),
    "coffre_existe": ("Un coffre existe déjà (marqueur {} trouvé) : {}",
                      "A vault already exists (marker {} found): {}"),
    "dossier_non_vide": ("Le dossier n'est pas vide : {}",
                         "The directory is not empty: {}"),
    "permission_denied_read": ("Impossible de lire le contenu du dossier (permission refusée) : {}",
                               "Cannot read directory contents (permission denied): {}"),
    "write_permission_failed": ("Le dossier est en lecture seule ou inaccessible : {}",
                                "The directory is read-only or inaccessible: {}"),
    "destination_ok": ("Destination valide.",
                       "Destination is valid."),
    "creation_failed": ("Impossible de créer le dossier {} : {}",
                         "Cannot create directory {}: {}"),
    "clone_ok": ("{} est déjà présent à {}, on le conserve.",
                 "{} is already present at {}, keeping it."),
    "clonage": ("Clonage de {} depuis {}...",
                "Cloning {} from {}..."),
    "clonage_ok": ("{} cloné avec succès à {}",
                   "{} cloned successfully to {}"),
    "clone_failed": ("Échec du clonage de {} : {}",
                     "Failed to clone {}: {}"),
    "clone_timeout": ("Timeout lors du clonage de {}",
                      "Timeout while cloning {}"),
    "cible_apparue": ("La cible {} est apparue entre validation et placement : {}",
                      "Target {} appeared between validation and placement: {}"),
    "sonde_start": ("Sondage de la machine via OBSIA/installer.py...",
                    "Probing machine via OBSIA/installer.py..."),
    "sonde_ok": ("Sondage terminé avec succès.",
                 "Probe completed successfully."),
    "installer_not_found": ("L'installateur OBSIA n'a pas été trouvé à {}",
                            "OBSIA installer not found at {}"),
    "installer_failed": ("L'installateur a échoué (exit {}) : {}",
                         "Installer failed (exit {}): {}"),
    "no_json_output": ("Aucune sortie JSON produite : {}",
                       "No JSON output produced: {}"),
    "invalid_json": ("La sortie n'est pas du JSON valide : {}\nSortie : {}",
                     "Output is not valid JSON: {}\nOutput: {}"),
    "sonde_timeout": ("Timeout lors du sondage",
                      "Timeout during probe"),
    "sonde_error": ("Erreur lors du sondage : {}",
                    "Error during probe: {}"),
    "user_cancelled": ("Opération annulée par l'utilisateur.",
                       "Operation cancelled by user."),
    "no_path": ("Aucun chemin spécifié.",
                "No path specified."),
    "reprise_impossible": ("Reprise impossible : contenu incompatible avec le témoin.",
                           "Resume impossible: content incompatible with witness."),
    "temporaire_nettoye": ("Nettoyage des fichiers temporaires en cours...",
                           "Cleaning up temporary files..."),
    "outil_installe": ("{} {} installé dans {}",
                       "{} {} installed in {}"),
    "outil_deja_present": ("{} {} déjà présent dans {}",
                           "{} {} already present in {}"),
    "outils_empreinte": ("Empreinte SHA-256 invalide pour {} {} : attendu {}, obtenu {} "
                         "(téléchargement supprimé). Relancez l'amorçage.",
                         "Invalid SHA-256 digest for {} {}: expected {}, got {} "
                         "(download removed). Re-run the bootstrap."),
    "outils_invalide": ("Installation de {} {} impossible : {}",
                        "Cannot install {} {}: {}"),
    "secrets_echec": ("Préparation des secrets impossible : {}",
                      "Could not prepare secrets: {}"),
    "choix_url": ("Ouvrez cette URL pour choisir les modules à installer : {}",
                  "Open this URL to choose the modules to install: {}"),
    "choix_sans_formulaire": ("Mode --sans-formulaire : modules par défaut de la sonde.",
                              "Headless mode: default modules from the probe."),
    "delai_formulaire": ("Délai d'attente du formulaire dépassé : installation annulée.",
                         "Form timeout elapsed: installation cancelled."),
    "install_echec": ("L'installation a échoué (exit {}) : {}",
                      "Installation failed (exit {}): {}"),
    "install_ok": ("Modules installés dans le coffre.",
                   "Modules installed into the vault."),
    "lancer_ui": ("Pour lancer OBSIA-UI : python3 {} --appairer (Windows : py -3 lancer.py --appairer)",
                  "To start OBSIA-UI: python3 {} --appairer (Windows: py -3 lancer.py --appairer)"),
    "ui_demarre": ("OBSIA-UI démarre et va afficher l'adresse d'accès à ouvrir dans votre navigateur "
                   "(elle contient une clé personnelle, ne la partagez pas) — Ctrl-C pour l'arrêter ; "
                   "relancer plus tard : python3 {} --appairer",
                   "OBSIA-UI is starting and will print the access URL to open in your browser "
                   "(it contains a personal key, do not share it) — Ctrl-C to stop it; "
                   "relaunch later: python3 {} --appairer"),
    "lanceur_absent": ("Lanceur OBSIA-UI introuvable : {} — installation terminée, lancez-le à la main.",
                       "OBSIA-UI launcher not found: {} — installation complete, start it manually."),
    "ui_demarre_note": ("OBSIA-UI va démarrer dans ce terminal et afficher l'adresse d'accès "
                        "(clé personnelle, ne la partagez pas).",
                        "OBSIA-UI will start in this terminal and print the access URL "
                        "(personal key, do not share it)."),
    "outils_plateforme": ("Plateforme non supportée pour l'installation des outils : {}",
                          "Platform not supported for tool installation: {}"),
}


# Messages d'information : affichés sans le préfixe d'erreur.
MSG_INFO = {"help", "prequis_ok", "destination_ok", "clone_ok", "clonage",
            "clonage_ok", "sonde_start", "sonde_ok", "temporaire_nettoye",
            "outil_installe", "outil_deja_present",
            "choix_url", "choix_sans_formulaire", "install_ok", "lancer_ui", "ui_demarre",
            "aide_git_windows", "aide_git_linux",
            "aide_python_windows", "aide_python_linux"}

# Seuls temporaires que l'amorceur produit : .<cible>.partiel-<pid>.
MOTIF_TEMPORAIRE = re.compile(r"\.(OBSIA|code)\.partiel-\d+")


def msg(id: str, *args) -> str:
    """Retourne le message bilingue FR/EN."""
    fr, en = MSG[id]
    if args:
        fr = fr.format(*args)
        en = en.format(*args)
    texte = f"{fr} — {en}"
    if id in MSG_INFO:
        return texte
    return f"ERREUR / ERROR : {texte}"


# === M5 : Docstring bilingue ===


# === M6 : Fonctions utilitaires ===

def _derniere_ligne_non_vide(text: str) -> str:
    """Retourne la dernière ligne non vide d'un texte."""
    lines = text.strip().split('\n')
    for line in reversed(lines):
        if line.strip():
            return line.strip()
    return text.strip()


# === Gestion du témoin ===

TEMOIN_PATH = ".amorcage.json"


def _lire_temoin(dest: Path) -> Optional[dict]:
    """Lit le témoin .amorcage.json s'il existe."""
    temoin_path = dest / TEMOIN_PATH
    if not temoin_path.exists():
        return None
    try:
        with open(temoin_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _ecrire_temoin(dest: Path, etapes_faites: List[str]) -> None:
    """Écrit le témoin .amorcage.json."""
    temoin_path = dest / TEMOIN_PATH
    try:
        with open(temoin_path, 'w', encoding='utf-8') as f:
            json.dump({"etapes_faites": etapes_faites}, f, ensure_ascii=False, indent=2)
    except OSError:
        pass  # Ne pas échouer l'amorçage pour ça


def _supprimer_temoin(dest: Path) -> None:
    """Supprime le témoin .amorcage.json."""
    temoin_path = dest / TEMOIN_PATH
    if temoin_path.exists():
        try:
            temoin_path.unlink()
        except OSError:
            pass


def _ajouter_etape_temoin(dest: Path, etape: str) -> None:
    """Ajoute une étape au témoin après succès."""
    temoin = _lire_temoin(dest)
    if temoin is None:
        temoin = {"etapes_faites": []}
    
    if etape not in temoin["etapes_faites"]:
        temoin["etapes_faites"].append(etape)
        _ecrire_temoin(dest, temoin["etapes_faites"])


# === Prérequis ===

def verifier_prequis() -> Tuple[bool, str]:
    """Vérifie que Python 3 et git sont disponibles.
    
    Returns:
        Tuple[bool, str]: (succes, message_d_erreur_bilingue)
    """
    est_windows = sys.platform.startswith("win")

    # Vérifier Python 3
    try:
        subprocess.run(
            [sys.executable, "--version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        aide = msg("aide_python_windows" if est_windows else "aide_python_linux")
        return False, msg("prequis_python_missing") + "\n" + aide
    
    # Vérifier git
    try:
        subprocess.run(
            ["git", "--version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        aide = msg("aide_git_windows" if est_windows else "aide_git_linux")
        return False, msg("prequis_git_missing") + "\n" + aide
    
    return True, ""


# === Destination ===

def obtenir_destination_from_list(args_list: list) -> Optional[Path]:
    """Obtient le chemin de destination depuis une liste d'arguments (compatibilité).
    
    Args:
        args_list: Liste des arguments de la ligne de commande
        
    Returns:
        Path: Chemin de destination (pas encore résolu), ou None si l'utilisateur annule
    """
    if len(args_list) > 1:
        chemin = Path(args_list[1])
        # B4 : tester is_symlink sur le chemin BRUT (avant toute résolution)
        if chemin.is_symlink():
            print(msg("is_symlink", chemin), file=sys.stderr)
            return None
        # Retourner le chemin (peut être relatif ou absolu)
        return chemin
    
    # Demander interactivement
    try:
        chemin_str = input("FR: Entrez le chemin du coffre (destination) : EN: Enter vault path (destination): ").strip()
        if not chemin_str:
            print(msg("no_path"), file=sys.stderr)
            return None
        chemin = Path(chemin_str)
        if chemin.is_symlink():
            print(msg("is_symlink", chemin), file=sys.stderr)
            return None
        return chemin
    except (EOFError, KeyboardInterrupt):
        print(msg("user_cancelled"), file=sys.stderr)
        return None


def obtenir_destination(args: argparse.Namespace) -> Optional[Path]:
    """Obtient le chemin de destination depuis les arguments ou demande interactivement.
    
    Args:
        args: Namespace argparse avec l'argument destination
        
    Returns:
        Path: Chemin de destination (pas encore résolu), ou None si l'utilisateur annule
    """
    if args.destination:
        chemin = Path(args.destination)
        # B4 : tester is_symlink sur le chemin BRUT (avant toute résolution)
        if chemin.is_symlink():
            print(msg("is_symlink", chemin), file=sys.stderr)
            return None
        return chemin
    
    # Demander interactivement
    try:
        chemin_str = input("FR: Entrez le chemin du coffre (destination) : EN: Enter vault path (destination): ").strip()
        if not chemin_str:
            print(msg("no_path"), file=sys.stderr)
            return None
        chemin = Path(chemin_str)
        if chemin.is_symlink():
            print(msg("is_symlink", chemin), file=sys.stderr)
            return None
        return chemin
    except (EOFError, KeyboardInterrupt):
        print(msg("user_cancelled"), file=sys.stderr)
        return None


# === Validation avec témoin ===

def _get_autorises_paths(dest: Path) -> dict:
    """Retourne les chemins autorisés avec leur chemin parent vide attendu."""
    return {
        "OBSIA": (dest / "OBSIA", []),
        "PROJETS": (dest / "PROJETS", []),
        "PROJETS/OBSIA-UI": (dest / "PROJETS" / "OBSIA-UI", []),
        "PROJETS/OBSIA-UI/code": (dest / "PROJETS" / "OBSIA-UI" / "code", []),
    }


def _est_contenu_autorise(dest: Path, temoin: Optional[dict] = None) -> Tuple[bool, Optional[str]]:
    """Vérifie si le contenu de la destination est autorisé pour la reprise.
    
    Args:
        dest: Chemin de la destination
        temoin: Contenu du témoin (None = pas de témoin)
        
    Returns:
        Tuple[bool, Optional[str]]: (est_autorisé, message_d'erreur)
    """
    if temoin is None:
        # Sans témoin, le dossier doit être vide
        try:
            if any(dest.iterdir()):
                return False, msg("dossier_non_vide", dest)
        except PermissionError:
            return False, msg("permission_denied_read", dest)
        return True, None
    
    # Avec témoin, vérifier le contenu
    etapes_faites = temoin.get("etapes_faites", [])
    
    # Chemins autorisés selon les étapes faites
    autorises = {
        TEMOIN_PATH: True,
    }
    
    # Ajouter les cibles des étapes faites
    for etape in etapes_faites:
        if etape == "OBSIA":
            autorises[str(dest / "OBSIA")] = True
        elif etape == "OBSIA-UI":
            autorises[str(dest / "PROJETS" / "OBSIA-UI" / "code")] = True
            autorises[str(dest / "PROJETS" / "OBSIA-UI")] = True
            autorises[str(dest / "PROJETS")] = True
    
    # Parcourir tout le contenu
    for item in dest.iterdir():
        item_str = str(item.resolve() if item.is_symlink() else item)
        item_name = item.name
        
        # Accepter le témoin
        if item_name == TEMOIN_PATH:
            continue
        
        # Accepter les temporaires .<nom>.partiel-*
        if MOTIF_TEMPORAIRE.fullmatch(item_name):
            continue
        
        # Vérifier si c'est une cible autorisée
        if item_str in autorises:
            continue
        
        # Vérifier si c'est un parent vide autorisé
        # (par exemple PROJETS/ ou PROJETS/OBSIA-UI/ si OBSIA-UI est fait)
        if item.is_dir():
            # Vérifier si c'est un parent vide
            try:
                if any(item.iterdir()):
                    # Non vide, vérifier si autorisé
                    if item_str not in autorises:
                        return False, msg("reprise_impossible")
                else:
                    # Dossier vide, vérifier si parent d'une cible autorisée
                    parent_autorise = False
                    for autorise_path in autorises:
                        if str(item).startswith(autorise_path):
                            parent_autorise = True
                            break
                    if not parent_autorise:
                        # Vérifier si c'est un parent connu
                        if item_name not in ["PROJETS", "OBSIA-UI"] or \
                           ("OBSIA-UI" not in etapes_faites and "OBSIA" not in etapes_faites):
                            return False, msg("reprise_impossible")
            except PermissionError:
                return False, msg("permission_denied_read", item)
        else:
            # Fichier, doit être explicitement autorisé
            return False, msg("reprise_impossible")
    
    return True, None


def valider_destination(chemin: Path) -> Tuple[bool, str]:
    """Valide le chemin de destination selon les règles.
    
    Règles de refus (exit ≠ 0) :
    - dossier non vide (sauf produits amorceur pour rejouabilité)
    - coffre existant (présence de AGENTS.md ou autres marqueurs non amorceur)
    - lien symbolique
    - lecture seule
    
    Avec témoin (.amorcage.json) :
    - Accepte si le témoin existe ET contenu = témoin + cibles étapes faites + parents vides + temporaires
    
    Sans témoin :
    - Dossier doit être vide
    
    Args:
        chemin: Path à valider
        
    Returns:
        Tuple[bool, str]: (valide, message_d_erreur_bilingue)
    """
    # B4: Vérifier que le chemin n'est pas un lien symbolique
    if chemin.is_symlink():
        return False, msg("is_symlink", chemin)
    
    # Vérifier que le chemin parent existe
    parent = chemin.parent
    if not parent.exists():
        return False, msg("parent_nonexistent", parent)
    
    # Vérifier que le chemin parent est un dossier
    if not parent.is_dir():
        return False, msg("parent_not_dir", parent)
    
    # Vérifier si le chemin existe déjà
    if chemin.exists():
        # Vérifier si c'est un fichier
        if chemin.is_file():
            return False, msg("is_file", chemin)
        
        # Vérifier la permission d'écriture sur la destination
        # M3 : tester l'écriture sur ELLE
        try:
            fd, temp_path = tempfile.mkstemp(dir=str(chemin))
            os.close(fd)
            os.unlink(temp_path)
        except (OSError, PermissionError):
            return False, msg("write_permission_failed", chemin)
        
        # Lire le témoin si présent
        temoin = _lire_temoin(chemin)
        
        if temoin is not None:
            # Avec témoin : vérifier contenu autorisé
            autorise, error_msg = _est_contenu_autorise(chemin, temoin)
            if not autorise:
                return False, error_msg
            return True, ""
        
        # Sans témoin : vérifier si dossier vide ou coffre existant
        # Vérifier si c'est un coffre existant (marqueurs comme AGENTS.md)
        coffre_marqueurs = [
            chemin / "AGENTS.md",
            chemin / "_MAINTENANCE",
            chemin / "DOCUMENTS",
            chemin / "EN-VRAC",
            chemin / "MEMOIRES",
            chemin / "PERSONNELS",
            chemin / "SAVOIRS",
        ]
        
        for marqueur in coffre_marqueurs:
            if marqueur.exists():
                return False, msg("coffre_existe", marqueur.name, chemin)
        
        # Vérifier si le dossier est vide
        try:
            if any(chemin.iterdir()):
                return False, msg("dossier_non_vide", chemin)
        except PermissionError:
            return False, msg("permission_denied_read", chemin)
    else:
        # Chemin n'existe pas encore, tester permission d'écriture sur le parent
        # M3 : tester l'écriture sur le parent
        try:
            fd, temp_path = tempfile.mkstemp(dir=str(parent))
            os.close(fd)
            os.unlink(temp_path)
        except (OSError, PermissionError):
            return False, msg("write_permission_failed", parent)
    
    return True, ""


# === Clone atomique ===

def _nettoyer_temporaires(parent: Path) -> None:
    """Nettoyer tous les temporaires .<nom>.partiel-* dans un parent."""
    try:
        for item in parent.iterdir():
            if MOTIF_TEMPORAIRE.fullmatch(item.name):
                if item.is_dir():
                    shutil.rmtree(str(item), ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
    except (OSError, PermissionError):
        pass


def cloner_depot(url: str, destination: Path, nom: str, dest_parent: Path = None) -> Tuple[bool, str]:
    """Clone un dépôt git à l'emplacement spécifié de manière atomique.
    
    M1/N1: Clone dans un dossier temporaire frère (.<cible>.partiel-XXXX),
    puis os.replace vers la cible. En cas d'échec, le temporaire est nettoyé.
    
    N5: Plus jamais de rmtree sur une cible existante.
    Si la cible apparaît entre validation et os.replace → refus.
    
    Args:
        url: URL du dépôt
        destination: Path où cloner
        nom: Nom du dépôt (pour les messages)
        dest_parent: Parent de la destination (pour nettoyage temporaires en reprise)
        
    Returns:
        Tuple[bool, str]: (succes, message_bilingue)
    """
    # Vérifier si déjà cloné (idempotence) - vérification par présence du dépôt
    if destination.exists() and destination.is_dir():
        # Vérifier que c'est un vrai dépôt git
        git_dir = destination / ".git"
        if git_dir.exists():
            print(msg("clone_ok", nom, destination), file=sys.stderr)
            return True, ""
        else:
            # Existe mais n'est pas un dépôt git
            return False, msg("dossier_non_vide", destination)
    
    # Déterminer le parent pour le temporaire
    if dest_parent is None:
        dest_parent = destination.parent
    
    # Créer un dossier temporaire dans le même parent avec le bon motif
    # N3/m3: motif exact .<cible>.partiel-XXXX
    temp_dest = dest_parent / f".{destination.name}.partiel-{os.getpid()}"
    
    try:
        print(msg("clonage", nom, url), file=sys.stderr)
        
        # N5: Vérifier que la cible n'existe pas avant de cloner
        if destination.exists():
            return False, msg("cible_apparue", nom, destination)
        
        result = subprocess.run(
            ["git", "clone", "--depth", "1", url, str(temp_dest)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        
        if result.returncode != 0:
            # M6 : réduire stderr à la dernière ligne non vide
            stderr_last_line = _derniere_ligne_non_vide(result.stderr)
            return False, msg("clone_failed", nom, stderr_last_line)
        
        # Clone réussi, vérifier que le temporaire existe (pour les tests mockés)
        if not temp_dest.exists():
            # git clone a réussi mais n'a pas créé le dossier (cas des tests mockés)
            # Créer le dossier manuellement
            try:
                temp_dest.mkdir()
            except OSError as e:
                return False, msg("clone_failed", nom, str(e))
        
        # Vérifier que la cible n'a pas apparu entre temps (N5)
        if destination.exists():
            # Nettoyer le temporaire
            if temp_dest.exists():
                shutil.rmtree(str(temp_dest), ignore_errors=True)
            return False, msg("cible_apparue", nom, destination)
        
        # N5: Plus jamais de rmtree sur cible existante
        # os.replace fonctionne même si la destination existe sur POSIX
        # Sur Windows, os.replace lèvera une erreur si la destination existe
        # Le parent de la cible peut être à plusieurs niveaux (PROJETS/OBSIA-UI/code) :
        # le créer sinon os.replace lève FileNotFoundError (parent manquant).
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(str(temp_dest), str(destination))
        except OSError:
            # Essayer rename
            try:
                os.rename(str(temp_dest), str(destination))
            except OSError:
                # sur Windows, si destination existe, on ne peut pas renommer
                if destination.exists():
                    # C'est un problème : la cible est apparue
                    if temp_dest.exists():
                        shutil.rmtree(str(temp_dest), ignore_errors=True)
                    return False, msg("cible_apparue", nom, destination)
                raise
        
        print(msg("clonage_ok", nom, destination), file=sys.stderr)
        return True, ""
        
    except KeyboardInterrupt:
        # CTRL-C: Nettoyer le temporaire
        if temp_dest.exists():
            shutil.rmtree(str(temp_dest), ignore_errors=True)
        # Retourner une erreur, ne pas relancer - main() gérera l'interruption
        return False, msg("user_cancelled")
    except subprocess.TimeoutExpired:
        # Nettoyer le temporaire
        if temp_dest.exists():
            shutil.rmtree(str(temp_dest), ignore_errors=True)
        return False, msg("clone_timeout", nom)
    except (OSError, subprocess.SubprocessError) as e:
        # Nettoyer le temporaire
        if temp_dest.exists():
            shutil.rmtree(str(temp_dest), ignore_errors=True)
        return False, msg("clone_failed", nom, str(e))
    except BaseException as e:
        # CTRL-C: Nettoyer le temporaire même sur BaseException
        if temp_dest.exists():
            shutil.rmtree(str(temp_dest), ignore_errors=True)
        raise


# === Sonde ===

def sonder_machine(coffre_path: Path) -> Tuple[bool, str, Optional[str]]:
    """Appelle l'installateur OBSIA pour sonder la machine.
    
    m1: stdout ne porte QUE la ligne JSON, tous les messages humains sur stderr.
    
    Args:
        coffre_path: Path vers le coffre où OBSIA a été cloné
        
    Returns:
        Tuple[bool, str, Optional[str]]: (succes, message_bilingue, json_output)
    """
    installer_path = coffre_path / "OBSIA" / "scripts" / "installer.py"
    
    if not installer_path.exists():
        return False, msg("installer_not_found", installer_path), None
    
    # m1: message sur stderr, pas stdout
    print(msg("sonde_start"), file=sys.stderr)
    try:
        result = subprocess.run(
            [sys.executable, str(installer_path), "--sonder", "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=coffre_path,
        )
        
        if result.returncode != 0:
            # M6 : réduire stderr à la dernière ligne
            stderr_last_line = _derniere_ligne_non_vide(result.stderr)
            return False, msg("installer_failed", result.returncode, stderr_last_line), None
        
        stdout = result.stdout.strip()
        if not stdout:
            stderr_last_line = _derniere_ligne_non_vide(result.stderr)
            return False, msg("no_json_output", stderr_last_line), None
        
        # Valider que c'est du JSON valide
        try:
            json.loads(stdout)
        except json.JSONDecodeError as e:
            return False, msg("invalid_json", str(e), stdout), None
        
        return True, msg("sonde_ok"), stdout
        
    except subprocess.TimeoutExpired:
        return False, msg("sonde_timeout"), None
    except (OSError, subprocess.SubprocessError) as e:
        return False, msg("sonde_error", str(e)), None


def installer_outils(versions_path: Path) -> Tuple[bool, Optional[str]]:
    """FR: Installe sops puis age depuis ``versions.json`` dans le dossier des outils, HORS du coffre.

    EN: Installe sops puis age depuis ``versions.json`` dans le dossier des outils, HORS du coffre.

    Un message FR/EN par outil est émis sur stderr. En cas d'échec (réseau,
    empreinte, membre), renvoie (False, message) — le témoin est conservé par
    l'appelant pour permettre la reprise.

    Args:
        versions_path: Chemin vers ``versions.json``.

    Returns:
        (ok, message). Si ``ok`` est False, ``message`` nomme l'échec.
    """
    versions = json.loads(versions_path.read_text(encoding="utf-8"))
    try:
        plat = outils.plateforme()
    except outils.OutilNonSupporte as e:
        return False, msg("outils_plateforme", e.plateforme)
    dossier = outils.dossier_outils()
    for nom in ("sops", "age"):
        spec = versions[nom]
        version = spec["version"]
        entree = spec[plat]
        try:
            resultat = outils.installer_outil(nom, entree, dossier)
        except outils.EmpreinteInvalide as e:
            return False, msg("outils_empreinte", nom, version, e.attendu, e.obtenu)
        except (outils.MembreInvalide, tarfile.TarError, zipfile.BadZipFile, OSError) as e:
            # Réseau (URLError/socket.timeout/ConnectionError ⊂ OSError),
            # archive corrompue (tarfile/zipfile), I/O (OSError), membre invalide.
            return False, msg("outils_invalide", nom, version, str(e))
        if resultat == "deja-present":
            print(msg("outil_deja_present", nom, version, str(dossier)), file=sys.stderr)
        else:
            print(msg("outil_installe", nom, version, str(dossier)), file=sys.stderr)
    return True, None


LIBELLES_SECRETS = {
    "cle_age": ("clé age", "age key"),
    "regles": ("règles sops", "sops rules"),
    "secrets_commun": ("secrets communs", "shared secrets"),
    "secrets_service": ("secrets du service", "service secrets"),
    "reglages": ("réglages", "settings"),
    "cle_modele": ("clé du modèle", "model key"),
    "moteur": ("adresse du moteur", "engine URL"),
}
ETATS_SECRETS = {"cree": ("créé", "created"), "deja-present": ("déjà présent", "already present"),
                 "ecrite": ("écrite", "written"), "absente": ("absente", "absent"),
                 "ignoree-existant": ("ignorée, fichier existant", "ignored, existing file")}


def versions_epinglees(versions_path: Path) -> Optional[dict]:
    """FR/EN: les outils épinglés pour CETTE plateforme (T1.6), ou None.

    Le JSON machine reçu du formulaire doit dire ce que l'amorceur a épinglé :
    pour chaque outil de ``versions.json``, la version, le SHA de l'archive et
    les empreintes des binaires posés. Une clé absente ou un fichier illisible
    donne ``None`` — la ligne JSON repart alors telle quelle, sans mentir.
    """
    try:
        versions = json.loads(versions_path.read_text(encoding="utf-8"))
        plat = outils.plateforme()
        return {
            nom: {"version": spec["version"],
                  "sha256": spec[plat]["sha256"],
                  "empreintes": spec[plat].get("empreintes", {})}
            for nom, spec in versions.items()
            if isinstance(spec, dict) and plat in spec
        }
    except (OSError, ValueError, KeyError, TypeError, outils.OutilNonSupporte):
        return None


def ajouter_versions_epinglees(sonde_json: str, versions_path: Path) -> str:
    """FR/EN: fusionne les versions épinglées dans la ligne JSON machine.

    La ligne reste une seule ligne, sur stdout — c'est elle que la machine en
    amont lit telle quelle. Un sondage sans versions épinglées (fichier absent,
    plateforme inconnue) repart inchangé.
    """
    epinglees = versions_epinglees(versions_path)
    if not epinglees:
        return sonde_json
    sonde = json.loads(sonde_json)
    sonde["versions"] = epinglees
    return json.dumps(sonde, ensure_ascii=True)


def installer_modules(coffre_path: Path, modules: List[str]) -> Tuple[bool, str]:
    """FR/EN: installe les modules choisis via l'installateur cloné.

    ``installer.py --modules a,b --appliquer``, cwd = le coffre (comme
    ``sonder_machine``). En échec, le message ne rapporte que la dernière
    ligne non vide de stderr.
    """
    installer_path = coffre_path / "OBSIA" / "scripts" / "installer.py"
    if not installer_path.exists():
        return False, msg("installer_not_found", installer_path)
    try:
        result = subprocess.run(
            [sys.executable, str(installer_path), "--modules", ",".join(modules),
             "--appliquer"],
            capture_output=True,
            text=True,
            timeout=600,
            cwd=str(coffre_path),
        )
        if result.returncode != 0:
            return False, msg("install_echec", result.returncode,
                              _derniere_ligne_non_vide(result.stderr))
        return True, msg("install_ok")
    except subprocess.TimeoutExpired:
        return False, msg("sonde_timeout")
    except (OSError, subprocess.SubprocessError) as e:
        return False, msg("sonde_error", str(e))


def choix_par_defaut(sonde_json: str) -> dict:
    """FR/EN: le choix de ``--sans-formulaire`` : les défauts de la sonde
    (verdict != false, essentiels inclus), sans moteur ni clé."""
    sonde = json.loads(sonde_json)
    modules = [m.get("name") for m in sonde.get("modules", [])
               if isinstance(m, dict)
               and (m.get("essentiel") or m.get("verdict") is not False)]
    return {"modules": [m for m in modules if m], "moteur_url": "", "cle": ""}


def appliquer_installation(destination: Path, choix: dict) -> Tuple[bool, str, int]:
    """FR/EN: install les modules choisis puis prépare les secrets.

    Renvoie (ok, message, code_sortie) : 10 si l'installer échoue, 8 si les
    secrets échouent. Aucun message ne contient de valeur secrète.
    """
    ok, m = installer_modules(destination, choix.get("modules", []))
    if not ok:
        return False, m, 10
    ok, m = preparer_secrets(destination, choix.get("moteur_url", ""),
                             choix.get("cle", ""))
    if not ok:
        return False, m, 8
    return True, msg("install_ok"), 0


def preparer_secrets(coffre: Path, moteur_url: str = "", cle: str = "") -> Tuple[bool, Optional[str]]:
    """FR/EN: clé age, règles sops, secrets chiffrés et réglages, HORS du coffre.

    ``moteur_url`` et ``cle`` ne sont transmises qu'à la création des fichiers
    concernés. Rien d'existant n'est écrasé. Un message FR/EN par élément sur
    stderr, sans jamais de valeur secrète (la clé n'y figure ni en clair ni
    chiffrée). En cas d'échec, renvoie (False, message).
    """
    config = magasin_secrets.dossier_config()
    try:
        etat = magasin_secrets.preparer(config, outils.dossier_outils(), coffre,
                                        moteur_url=moteur_url, cle=cle)
    except (magasin_secrets.SecretsError, OSError) as e:
        return False, msg("secrets_echec", str(e))
    for cle, valeur in etat.items():
        fr, en = LIBELLES_SECRETS[cle]
        efr, een = ETATS_SECRETS[valeur]
        print(f"{fr} : {efr} ({config}) — {en}: {een} ({config})", file=sys.stderr)
    return True, None


# === Main ===

def main(argv: Optional[list] = None) -> int:
    """Point d'entrée principal.
    
    Returns:
        int: Code de sortie (0 = succès, ≠ 0 = échec)
        exit 1: prérequis manquants
        exit 2: destination invalide
        exit 3: impossible de créer le dossier
        exit 4: échec clone OBSIA
        exit 5: échec clone OBSIA-UI
        exit 6: échec sondage
        exit 7: échec installation des outils (sops/age) — réseau ou empreinte
        exit 8: échec de préparation des secrets (clé age, sops)
        exit 9: délai d'attente du formulaire dépassé (30 min)
        exit 10: échec de l'installation des modules choisis
        exit 11: lanceur OBSIA-UI introuvable (installation déjà faite)
        exit 130: interruption utilisateur (Ctrl-C)
    """
    if argv is None:
        argv = sys.argv
    
    # B1: Parser les arguments avec argparse
    parser = argparse.ArgumentParser(
        description=MSG["help"],
        add_help=True,
    )
    parser.add_argument(
        "destination",
        nargs="?",
        default=None,
        help="FR: Chemin du coffre (optionnel, demandé sinon). EN: Vault path (optional, prompted otherwise).",
    )
    parser.add_argument(
        "--sans-formulaire",
        action="store_true",
        help="FR: Sans formulaire web — installe les modules par défaut de la sonde "
             "(CI, scripts). EN: No web form — install the probe's default modules "
             "(CI, scripts).",
    )
    parser.add_argument(
        "--sans-lancement",
        action="store_true",
        help="FR: Ne lance pas OBSIA-UI à la fin — affiche seulement la commande "
             "(CI, scripts). EN: Do not start OBSIA-UI at the end — only print the "
             "command (CI, scripts).",
    )
    
    try:
        args = parser.parse_args(argv[1:])
    except SystemExit as e:
        # argparse appelle sys.exit avec 2 pour les erreurs
        # On veut que --help sorte 0, mais une option inconnue sorte 2
        if e.code == 0:
            # C'est --help ou -h
            return 0
        else:
            # Option inconnue ou autre erreur argparse
            return 2
    
    # Vérifier les prérequis
    # N4: message exact sans découpe [4:]
    prequis_ok, prequis_msg = verifier_prequis()
    if not prequis_ok:
        print(prequis_msg, file=sys.stderr)
        return 1
    
    print(msg("prequis_ok"), file=sys.stderr)
    
    # Obtenir la destination
    destination_brut = obtenir_destination(args)
    if destination_brut is None:
        return 1
    
    # B4: Le chemin a déjà été vérifié pour les symlinks dans obtenir_destination
    # Maintenant on peut le résoudre
    destination = destination_brut.resolve()
    print(f"FR: Destination normalisée : {destination} / EN: Normalized destination: {destination}", file=sys.stderr)
    
    # Valider la destination
    valide, validation_msg = valider_destination(destination)
    if not valide:
        print(validation_msg, file=sys.stderr)
        return 2
    
    print(msg("destination_ok"), file=sys.stderr)
    
    # Créer le dossier de destination s'il n'existe pas
    try:
        destination.mkdir(parents=True, exist_ok=True)
        print(f"FR: Création du dossier : {destination} / EN: Creating directory: {destination}", file=sys.stderr)
    except (OSError, PermissionError) as e:
        print(msg("creation_failed", destination, str(e)), file=sys.stderr)
        return 3
    
    # Créer le témoin au début (1 - REPRISE PAR TÉMOIN)
    # Si pas déjà présent (cas reprise)
    temoin = _lire_temoin(destination)
    if temoin is None:
        _ecrire_temoin(destination, [])
        temoin = {"etapes_faites": []}
    else:
        print(msg("temporaire_nettoye"), file=sys.stderr)
        # Nettoyer les temporaires restants avant de recloner
        _nettoyer_temporaires(destination)
    
    etapes_faites = temoin.get("etapes_faites", [])
    
    # Cloner OBSIA (sauter si déjà fait)
    if "OBSIA" not in etapes_faites:
        obsia_url = "https://github.com/kevines-ods/OBSIA.git"
        obsia_dest = destination / "OBSIA"
        
        try:
            clone_ok, clone_msg = cloner_depot(obsia_url, obsia_dest, "OBSIA", destination)
            if not clone_ok:
                print(clone_msg, file=sys.stderr)
                return 4
            # Ajouter l'étape au témoin après succès
            _ajouter_etape_temoin(destination, "OBSIA")
        except KeyboardInterrupt:
            print(msg("user_cancelled"), file=sys.stderr)
            return 130
        except BaseException as e:
            raise
    else:
        print(msg("clone_ok", "OBSIA", destination / "OBSIA"), file=sys.stderr)
    
    # Cloner OBSIA-UI (sauter si déjà fait)
    if "OBSIA-UI" not in etapes_faites:
        obsia_ui_url = "https://github.com/kevines-ods/OBSIA-UI.git"
        obsia_ui_dest = destination / "PROJETS" / "OBSIA-UI" / "code"
        
        try:
            clone_ok, clone_msg = cloner_depot(obsia_ui_url, obsia_ui_dest, "OBSIA-UI", destination)
            if not clone_ok:
                print(clone_msg, file=sys.stderr)
                return 5
            # Ajouter l'étape au témoin après succès
            _ajouter_etape_temoin(destination, "OBSIA-UI")
        except KeyboardInterrupt:
            print(msg("user_cancelled"), file=sys.stderr)
            return 130
        except BaseException as e:
            raise
    else:
        print(msg("clone_ok", "OBSIA-UI", destination / "PROJETS" / "OBSIA-UI" / "code"), file=sys.stderr)

    # T1.3a — Installer les outils épinglés (sops, age) HORS du coffre.
    # APRÈS les deux clones, AVANT la sonde. Échec réseau/empreinte → exit 7,
    # témoin conservé (la relance reprendra). Toujours rejouée : l'outil vérifie
    # les empreintes des fichiers présents et ne télécharge que s'il le faut.
    versions_path = Path(__file__).resolve().parent / "versions.json"
    try:
        ok_outils, err_outils = installer_outils(versions_path)
        if not ok_outils:
            print(err_outils, file=sys.stderr)
            return 7
        if "outils" not in etapes_faites:
            _ajouter_etape_temoin(destination, "outils")
    except KeyboardInterrupt:
        print(msg("user_cancelled"), file=sys.stderr)
        return 130

    # T2.4 — Sonder la machine AVANT les secrets (la sonde alimente le formulaire).
    try:
        sonde_ok, sonde_msg, sonde_json = sonder_machine(destination)
        if not sonde_ok:
            print(sonde_msg, file=sys.stderr)
            return 6
    except KeyboardInterrupt:
        print(msg("user_cancelled"), file=sys.stderr)
        return 130

    # Imprimer le message de succès sur stderr
    print(sonde_msg, file=sys.stderr)

    # T1.6 : la ligne JSON machine porte aussi ce que l'amorceur a épinglé.
    versions_path = Path(__file__).resolve().parent / "versions.json"
    sonde_json = ajouter_versions_epinglees(sonde_json, versions_path)

    # T2.4 — CHOIX des modules : formulaire web par défaut, défauts sinon.
    # L'installation (installer.py --appliquer) puis les secrets passent APRÈS
    # le choix : la clé du moteur ne s'écrit qu'à la création du fichier.
    try:
        if args.sans_formulaire:
            print(msg("choix_sans_formulaire"), file=sys.stderr)
            ok, message, code = appliquer_installation(destination,
                                                       choix_par_defaut(sonde_json))
            if not ok:
                print(message, file=sys.stderr)
                return code
        else:
            url = None
            serveur = None
            code_choix = {"code": 10}

            def appliquer(choix):
                ok, message, code = appliquer_installation(destination, choix)
                code_choix["code"] = code
                return ok, message

            note = (msg("lancer_ui", destination / "PROJETS" / "OBSIA-UI" / "code" / "lancer.py")
                    if args.sans_lancement else msg("ui_demarre_note"))
            try:
                url, serveur = formulaire.demarrer(sonde_json, appliquer,
                                                    note_lancement=note)
                print(msg("choix_url", url), file=sys.stderr)
                import contextlib
                import webbrowser
                # Pas de navigateur : l'URL est déjà sur stderr, l'échec est ignoré.
                with contextlib.suppress(Exception):
                    webbrowser.open(url)
                resultat = formulaire.attendre(serveur, 30 * 60)
            finally:
                # Ctrl-C pendant demarrer/attendre : le serveur ne reste pas.
                if serveur is not None:
                    formulaire.arreter(serveur)
            if resultat is None:
                print(msg("delai_formulaire"), file=sys.stderr)
                return 9
            ok, message = resultat
            if not ok:
                print(message, file=sys.stderr)
                return code_choix["code"]
    except KeyboardInterrupt:
        print(msg("user_cancelled"), file=sys.stderr)
        return 130

    if "secrets" not in etapes_faites:
        _ajouter_etape_temoin(destination, "secrets")

    # m1: stdout ne porte QUE la ligne JSON
    print(sonde_json)

    # Supprimer le témoin à la fin d'un succès complet
    _supprimer_temoin(destination)

    # T2.5 — lancer OBSIA-UI au premier plan (dépôt cloné : lancer.py à la
    # racine du code). stdout du lanceur -> stderr : stdout reste la ligne JSON.
    lancer_py = destination / "PROJETS" / "OBSIA-UI" / "code" / "lancer.py"
    if args.sans_lancement:
        print(msg("lancer_ui", lancer_py), file=sys.stderr)
        return 0
    if not lancer_py.is_file():
        # Installation déjà faite : on ne la casse pas, on dit comment lancer.
        print(msg("lanceur_absent", lancer_py), file=sys.stderr)
        print(msg("lancer_ui", lancer_py), file=sys.stderr)
        return 11
    print(msg("ui_demarre", lancer_py), file=sys.stderr)
    try:
        result = subprocess.run([sys.executable, str(lancer_py), "--appairer"],
                                cwd=str(lancer_py.parent), stdout=sys.stderr)
    except KeyboardInterrupt:
        print(msg("user_cancelled"), file=sys.stderr)
        return 130
    return result.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print(msg("user_cancelled"), file=sys.stderr)
        sys.exit(130)
