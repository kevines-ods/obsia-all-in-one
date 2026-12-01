#!/usr/bin/env python3
"""amorcer — point d'entrée de l'installation guidée OBSIA all-in-one.

T1.2 : crée la destination (coffre), clone OBSIA et OBSIA-UI,
puis sonde la machine via l'installateur cloné.

Commande figée : python3 amorcer.py [CHEMIN_COFFRE]
"""

import os
import sys
import subprocess
import json
from pathlib import Path
from typing import Optional, Tuple


def verifier_prequis() -> Tuple[bool, str]:
    """Vérifie que Python 3 et git sont disponibles.
    
    Returns:
        Tuple[bool, str]: (succes, message_d_erreur)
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
        return False, "Python 3 est requis mais n'est pas disponible."
    
    # Vérifier git
    try:
        subprocess.run(
            ["git", "--version"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False, "git est requis mais n'est pas disponible."
    
    return True, ""


def obtenir_destination(args: list) -> Optional[Path]:
    """Obtient le chemin de destination depuis les arguments ou demande interactivement.
    
    Args:
        args: Liste des arguments de la ligne de commande
        
    Returns:
        Path: Chemin de destination normalisé, ou None si l'utilisateur annule
    """
    if len(args) > 1:
        chemin = args[1]
        print(f"Destination spécifiée : {chemin}")
        return Path(chemin).resolve()
    
    # Demander interactivement
    try:
        chemin = input("Entrez le chemin du coffre (destination) : ").strip()
        if not chemin:
            print("Aucun chemin spécifié.")
            return None
        return Path(chemin).resolve()
    except (EOFError, KeyboardInterrupt):
        print("\nOpération annulée par l'utilisateur.")
        return None


def valider_destination(chemin: Path) -> Tuple[bool, str]:
    """Valide le chemin de destination selon les règles.
    
    Règles de refus (exit ≠ 0) :
    - dossier non vide
    - coffre existant (présence de OBSIA/ ou AGENTS.md)
    - lien symbolique
    - lecture seule
    
    Args:
        chemin: Path à valider
        
    Returns:
        Tuple[bool, str]: (valide, message_d_erreur)
    """
    # Vérifier que le chemin parent existe
    parent = chemin.parent
    if not parent.exists():
        return False, f"Le dossier parent n'existe pas : {parent}"
    
    # Vérifier que le chemin parent est un dossier
    if not parent.is_dir():
        return False, f"Le parent n'est pas un dossier : {parent}"
    
    # Vérifier que le chemin n'est pas un lien symbolique
    if chemin.is_symlink():
        return False, f"Le chemin est un lien symbolique : {chemin}"
    
    # Vérifier si le chemin existe déjà
    if chemin.exists():
        # Vérifier si c'est un fichier
        if chemin.is_file():
            return False, f"Le chemin existe déjà et est un fichier : {chemin}"
        
        # Vérifier que ce n'est pas déjà un coffre (AVANT de vérifier si vide)
        coffre_marqueurs = [
            chemin / "OBSIA",
            chemin / "AGENTS.md",
        ]
        for marqueur in coffre_marqueurs:
            if marqueur.exists():
                return False, f"Un coffre existe déjà (marqueur {marqueur.name} trouvé) : {chemin}"
        
        # Vérifier si le dossier est vide
        try:
            if any(chemin.iterdir()):
                return False, f"Le dossier n'est pas vide : {chemin}"
        except PermissionError:
            return False, f"Impossible de lire le contenu du dossier (permission refusée) : {chemin}"
    
    # Vérifier les permissions d'écriture sur le parent
    # Essayer de créer un fichier temporaire pour tester
    test_file = parent / ".test_write_permission"
    try:
        test_file.touch(exist_ok=False)
        test_file.unlink()
    except (OSError, PermissionError):
        return False, f"Le dossier parent est en lecture seule ou inaccessible : {parent}"
    
    return True, ""


def cloner_depot(url: str, destination: Path, nom: str) -> Tuple[bool, str]:
    """Clone un dépôt git à l'emplacement spécifié.
    
    Args:
        url: URL du dépôt
        destination: Path où cloner
        nom: Nom du dépôt (pour les messages)
        
    Returns:
        Tuple[bool, str]: (succes, message)
    """
    # Vérifier si déjà cloné (idempotence)
    if destination.exists():
        print(f"{nom} est déjà présent à {destination}, on le conserve.")
        return True, ""
    
    print(f"Clonage de {nom} depuis {url}...")
    try:
        result = subprocess.run(
            ["git", "clone", "--depth", "1", url, str(destination)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            return False, f"Échec du clonage de {nom} : {result.stderr}"
        print(f"{nom} cloné avec succès à {destination}")
        return True, ""
    except subprocess.TimeoutExpired:
        return False, f"Timeout lors du clonage de {nom}"
    except Exception as e:
        return False, f"Erreur lors du clonage de {nom} : {e}"


def sonder_machine(coffre_path: Path) -> Tuple[bool, str, Optional[str]]:
    """Appelle l'installateur OBSIA pour sonder la machine.
    
    Args:
        coffre_path: Path vers le coffre où OBSIA a été cloné
        
    Returns:
        Tuple[bool, str, Optional[str]]: (succes, message, json_output)
    """
    installer_path = coffre_path / "OBSIA" / "scripts" / "installer.py"
    
    if not installer_path.exists():
        return False, f"L'installateur OBSIA n'a pas été trouvé à {installer_path}", None
    
    print("Sondage de la machine via OBSIA/installer.py...")
    try:
        result = subprocess.run(
            [sys.executable, str(installer_path), "--sonder", "--json"],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=coffre_path,
        )
        
        if result.returncode != 0:
            return False, f"L'installateur a échoué (exit {result.returncode}) : {result.stderr}", None
        
        stdout = result.stdout.strip()
        if not stdout:
            return False, f"Aucune sortie JSON produite : {result.stderr}", None
        
        # Valider que c'est du JSON valide
        try:
            json.loads(stdout)
        except json.JSONDecodeError as e:
            return False, f"La sortie n'est pas du JSON valide : {e}\nSortie : {stdout}", None
        
        return True, "", stdout
        
    except subprocess.TimeoutExpired:
        return False, "Timeout lors du sondage", None
    except Exception as e:
        return False, f"Erreur lors du sondage : {e}", None


def main() -> int:
    """Point d'entrée principal.
    
    Returns:
        int: Code de sortie (0 = succès, ≠ 0 = échec)
    """
    # Vérifier les prérequis
    prequis_ok, prequis_msg = verifier_prequis()
    if not prequis_ok:
        print(f"ERREUR : {prequis_msg}", file=sys.stderr)
        print("Vérifiez que Python 3 et git sont installés et disponibles dans le PATH.", file=sys.stderr)
        return 1
    
    print("Prérequis vérifiés : Python 3 et git sont disponibles.")
    
    # Obtenir la destination
    destination = obtenir_destination(sys.argv)
    if destination is None:
        return 1
    
    print(f"Destination normalisée : {destination}")
    
    # Valider la destination
    valide, validation_msg = valider_destination(destination)
    if not valide:
        print(f"ERREUR : {validation_msg}", file=sys.stderr)
        return 2
    
    print("Destination valide.")
    
    # Créer le dossier de destination s'il n'existe pas
    try:
        destination.mkdir(parents=True, exist_ok=True)
        print(f"Création du dossier : {destination}")
    except (OSError, PermissionError) as e:
        print(f"ERREUR : Impossible de créer le dossier {destination} : {e}", file=sys.stderr)
        return 3
    
    # Cloner OBSIA
    obsia_url = "https://github.com/kevines-ods/OBSIA.git"
    obsia_dest = destination / "OBSIA"
    clone_ok, clone_msg = cloner_depot(obsia_url, obsia_dest, "OBSIA")
    if not clone_ok:
        print(f"ERREUR : {clone_msg}", file=sys.stderr)
        return 4
    
    # Cloner OBSIA-UI
    obsia_ui_url = "https://github.com/kevines-ods/OBSIA-UI.git"
    obsia_ui_dest = destination / "PROJETS" / "OBSIA-UI" / "code"
    clone_ok, clone_msg = cloner_depot(obsia_ui_url, obsia_ui_dest, "OBSIA-UI")
    if not clone_ok:
        print(f"ERREUR : {clone_msg}", file=sys.stderr)
        return 5
    
    # Sonder la machine
    sonde_ok, sonde_msg, sonde_json = sonder_machine(destination)
    if not sonde_ok:
        print(f"ERREUR : {sonde_msg}", file=sys.stderr)
        return 6
    
    print("Sondage terminé avec succès.")
    print(sonde_json)
    
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
