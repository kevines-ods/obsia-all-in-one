#!/usr/bin/env python3
"""amorcer — point d'entrée de l'installation guidée OBSIA all-in-one.

FR: T1.2 : crée la destination (coffre), clone OBSIA et OBSIA-UI,
puis sonde la machine via l'installateur cloné.
EN: T1.2: creates destination (vault), clones OBSIA and OBSIA-UI,
then probes the machine via the cloned installer.

FR: Commande figée : python3 amorcer.py [CHEMIN_COFFRE]
EN: Fixed command: python3 amorcer.py [VAULT_PATH]
"""

import argparse
import os
import sys
import subprocess
import json
import tempfile
import shutil
from pathlib import Path
from typing import Optional, Tuple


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
}


def msg(id: str, *args) -> str:
    """Retourne le message bilingue FR/EN."""
    fr, en = MSG[id]
    if args:
        fr = fr.format(*args)
        en = en.format(*args)
    return f"FR: {fr} / EN: {en}"


# === M5 : Docstring bilingue ===


# === M6 : Fonctions utilitaires ===

def _derniere_ligne_non_vide(text: str) -> str:
    """Retourne la dernière ligne non vide d'un texte."""
    lines = text.strip().split('\n')
    for line in reversed(lines):
        if line.strip():
            return line.strip()
    return text.strip()


# === Prérequis ===

def verifier_prequis() -> Tuple[bool, str]:
    """Vérifie que Python 3 et git sont disponibles.
    
    Returns:
        Tuple[bool, str]: (succes, message_d_erreur_bilingue)
    """
    # Vérifier Python 3
    try:
        subprocess.run(
            [sys.executable, "--version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False, msg("prequis_python_missing")
    
    # Vérifier git
    try:
        subprocess.run(
            ["git", "--version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False, msg("prequis_git_missing")
    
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
        # Retourner le chemin (peuvent être relatif ou absolu)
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


# === Validation ===

def _est_depot_amorceur(chemin: Path) -> bool:
    """Vérifie si un chemin est un dépôt git cloné par l'amorceur avec la bonne origin."""
    if not chemin.exists():
        return False
    
    # Vérifier que c'est un dépôt git
    git_dir = chemin / ".git"
    if not git_dir.exists():
        return False
    
    # Vérifier l'URL de la remote
    try:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=str(chemin),
            capture_output=True,
            text=True,
            check=True,
        )
        url = result.stdout.strip()
        # Accepter les deux URLs exactes
        expected_urls = [
            "https://github.com/kevines-ods/OBSIA.git",
            "https://github.com/kevines-ods/OBSIA-UI.git",
        ]
        return url in expected_urls
    except (subprocess.CalledProcessError, OSError):
        return False


def _est_coffre_existant(chemin: Path) -> bool:
    """Vérifie si la destination contient des marqueurs de coffre (hors produits amorceur).
    
    Les marqueurs de coffre sont : AGENTS.md, et tout autre fichier/dossier
    qui n'est pas un produit de l'amorceur.
    """
    if not chemin.exists():
        return False
    
    # Liste des marqueurs de coffre explicites
    coffre_marqueurs = [
        chemin / "AGENTS.md",
    ]
    
    for marqueur in coffre_marqueurs:
        if marqueur.exists():
            return True
    
    return False


def _est_rejouable(chemin: Path) -> Tuple[bool, Optional[str]]:
    """Vérifie si la destination contient uniquement des produits de l'amorceur.
    
    M2: Rejouabilité : accepte si la destination ne contient QUE OBSIA/ 
    et/ou PROJETS/OBSIA-UI/code/, chacun dépôt git avec la bonne origin.
    
    Returns:
        Tuple[bool, Optional[str]]: (est_rejouable, message_d_erreur)
    """
    if not chemin.exists() or not chemin.is_dir():
        return True, None
    
    # Items autorisés et leur chemin attendu
    autorises = {
        "OBSIA": (chemin / "OBSIA", "https://github.com/kevines-ods/OBSIA.git"),
        "PROJETS/OBSIA-UI/code": (chemin / "PROJETS" / "OBSIA-UI" / "code", "https://github.com/kevines-ods/OBSIA-UI.git"),
    }
    
    # Vérifier chaque item autorisé
    for key, (path, expected_url) in autorises.items():
        if path.exists():
            if not _est_depot_amorceur(path):
                # Vérifier spécifiquement l'URL
                try:
                    result = subprocess.run(
                        ["git", "remote", "get-url", "origin"],
                        cwd=str(path),
                        capture_output=True,
                        text=True,
                        check=True,
                    )
                    actual_url = result.stdout.strip()
                    if actual_url != expected_url:
                        return False, msg("coffre_existe", key.split("/")[-1], chemin)
                except (subprocess.CalledProcessError, OSError):
                    return False, msg("coffre_existe", key.split("/")[-1], chemin)
    
    # Vérifier qu'il n'y a pas d'autres items
    for item in chemin.iterdir():
        rel_path = item.relative_to(chemin)
        norm_rel = str(rel_path).replace("\\", "/")
        
        # Vérifier si cet item est autorisé
        est_autorise = False
        for key in autorises:
            key_parts = key.split("/")
            if len(key_parts) == 1:
                # OBSIA
                if norm_rel == key:
                    est_autorise = True
                    break
            else:
                # PROJETS/OBSIA-UI/code
                # Vérifier si norm_rel commence par le parent
                if norm_rel.startswith(key_parts[0]):
                    est_autorise = True
                    break
        
        if not est_autorise:
            # C'est un item non autorisé
            return False, None
    
    return True, None


def valider_destination(chemin: Path) -> Tuple[bool, str]:
    """Valide le chemin de destination selon les règles.
    
    Règles de refus (exit ≠ 0) :
    - dossier non vide (sauf produits amorceur pour rejouabilité)
    - coffre existant (présence de AGENTS.md ou autres marqueurs non amorceur)
    - lien symbolique
    - lecture seule
    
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
        
        # M2 : Vérifier la rejouabilité
        rejouable, rejouable_msg = _est_rejouable(chemin)
        if rejouable:
            # C'est rejouable, donc acceptable
            return True, ""
        
        # Ce n'est pas rejouable, vérifier si c'est un coffre existant
        if _est_coffre_existant(chemin):
            return False, msg("coffre_existe", "AGENTS.md", chemin)
        
        if rejouable_msg:
            return False, rejouable_msg
        
        # Vérifier si le dossier est vide (si on arrive ici, ce n'est pas rejouable et pas un coffre)
        try:
            if any(chemin.iterdir()):
                return False, msg("dossier_non_vide", chemin)
        except PermissionError:
            return False, msg("permission_denied_read", chemin)
    
    # M3 : Vérifier les permissions d'écriture sur la destination si elle existe, sinon sur le parent
    write_test_dir = chemin if chemin.exists() else parent
    try:
        fd, temp_path = tempfile.mkstemp(dir=str(write_test_dir))
        os.close(fd)
        os.unlink(temp_path)
    except (OSError, PermissionError):
        return False, msg("write_permission_failed", write_test_dir)
    
    return True, ""


# === Clone atomique ===

def cloner_depot(url: str, destination: Path, nom: str) -> Tuple[bool, str]:
    """Clone un dépôt git à l'emplacement spécifié de manière atomique.
    
    M1: Clone dans un dossier temporaire frère, puis os.replace vers la cible.
    En cas d'échec, le temporaire est nettoyé.
    
    Args:
        url: URL du dépôt
        destination: Path où cloner
        nom: Nom du dépôt (pour les messages)
        
    Returns:
        Tuple[bool, str]: (succes, message_bilingue)
    """
    # Vérifier si déjà cloné (idempotence)
    if destination.exists():
        if _est_depot_amorceur(destination):
            print(msg("clone_ok", nom, destination), file=sys.stderr)
            return True, ""
        else:
            # Existe mais n'est pas un dépôt amorceur valide
            return False, msg("dossier_non_vide", destination)
    
    # Créer un dossier temporaire dans le même parent
    temp_dest = destination.parent / f".{destination.name}.partiel-{os.getpid()}"
    
    try:
        print(msg("clonage", nom, url), file=sys.stderr)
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
        
        # Clone réussi, déplacer atomiquement
        # os.replace fonctionne même si la destination existe (sur POSIX)
        try:
            # Sur Windows, os.replace ne fonctionne pas si destination existe
            if destination.exists():
                shutil.rmtree(str(destination))
            os.rename(str(temp_dest), str(destination))
        except OSError:
            # Essayer shutil.move
            shutil.move(str(temp_dest), str(destination))
        
        print(msg("clonage_ok", nom, destination), file=sys.stderr)
        return True, ""
        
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
            return False, msg("no_json_output", _derniere_ligne_non_vide(result.stderr)), None
        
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
    prequis_ok, prequis_msg = verifier_prequis()
    if not prequis_ok:
        print(f"ERREUR / ERROR: {prequis_msg}", file=sys.stderr)
        print(msg("prequis_git_missing")[4:], file=sys.stderr)  # Enlever "FR: "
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
        print(f"ERREUR / ERROR: {validation_msg}", file=sys.stderr)
        return 2
    
    print(msg("destination_ok"), file=sys.stderr)
    
    # Créer le dossier de destination s'il n'existe pas
    try:
        destination.mkdir(parents=True, exist_ok=True)
        print(f"FR: Création du dossier : {destination} / EN: Creating directory: {destination}", file=sys.stderr)
    except (OSError, PermissionError) as e:
        print(f"ERREUR / ERROR: {msg('creation_failed', destination, str(e))}", file=sys.stderr)
        return 3
    
    # Cloner OBSIA
    obsia_url = "https://github.com/kevines-ods/OBSIA.git"
    obsia_dest = destination / "OBSIA"
    clone_ok, clone_msg = cloner_depot(obsia_url, obsia_dest, "OBSIA")
    if not clone_ok:
        print(f"ERREUR / ERROR: {clone_msg}", file=sys.stderr)
        return 4
    
    # Cloner OBSIA-UI
    obsia_ui_url = "https://github.com/kevines-ods/OBSIA-UI.git"
    obsia_ui_dest = destination / "PROJETS" / "OBSIA-UI" / "code"
    clone_ok, clone_msg = cloner_depot(obsia_ui_url, obsia_ui_dest, "OBSIA-UI")
    if not clone_ok:
        print(f"ERREUR / ERROR: {clone_msg}", file=sys.stderr)
        return 5
    
    # Sonder la machine
    sonde_ok, sonde_msg, sonde_json = sonder_machine(destination)
    if not sonde_ok:
        print(f"ERREUR / ERROR: {sonde_msg}", file=sys.stderr)
        return 6
    
    # Imprimer le message de succès sur stderr
    print(sonde_msg, file=sys.stderr)
    
    # m1: stdout ne porte QUE la ligne JSON
    print(sonde_json)
    
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
