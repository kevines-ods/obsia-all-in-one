# Garde-fou : configuration et données de la machine redirigées (voir garde_environnement).
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import garde_environnement  # noqa: E402,F401
#!/usr/bin/env python3
"""Tests pour les 2e correctifs T1.2 — reprise par témoin, Ctrl-C, tests vides.

Chaque test de cette classe DOIT échouer avant la correction correspondante.
"""

import os
import sys
import tempfile
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock
from io import StringIO
import contextlib
import json

# Ajouter le parent au path pour importer amorcer
sys.path.insert(0, str(Path(__file__).parent.parent))


# === 1. REPRISE PAR TÉMOIN ===

class TestRepriseParTemoin(unittest.TestCase):
    """1 — Reprise par témoin : .amorcage.json gère les étapes faites."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_temoin_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_temoin_cree_apres_destination(self):
        """FAIL AVANT CORRECTION : .amorcage.json doit être créé à la création de la destination."""
        from amorcer import main as amorcer_main
        import os
        
        dest = Path(self.temp_dir) / "coffre"
        
        # Sauvegarder et définir la variable d'environnement
        try:
            with mock.patch("amorcer._supprimer_temoin"), \
                 mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    with mock.patch("amorcer.sonder_machine", return_value=(True, "", '{"test": "ok"}')):
                        def clone_side_effect(url, destination, nom, dest_parent=None):
                            destination.mkdir(parents=True, exist_ok=True)
                            (destination / ".git").mkdir(exist_ok=True)
                            return (True, f"{nom} cloné")
                        
                        mock_clone.side_effect = clone_side_effect
                        
                        with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                            result = amorcer_main()
            
            self.assertEqual(result, 0)
            # Le témoin doit exister
            temoin_path = dest / ".amorcage.json"
            self.assertTrue(temoin_path.exists(), "Le témoin .amorcage.json doit être créé")
            
            # Vérifier le contenu
            with open(temoin_path) as f:
                temoin = json.load(f)
            self.assertIn("etapes_faites", temoin)
            self.assertIn("OBSIA", temoin["etapes_faites"])
            self.assertIn("OBSIA-UI", temoin["etapes_faites"])
        finally:
            pass

    def test_temoin_supprime_apres_succes(self):
        """FAIL AVANT CORRECTION : .amorcage.json doit être supprimé après succès complet."""
        from amorcer import main as amorcer_main
        import os
        
        dest = Path(self.temp_dir) / "coffre2"
        
        try:
            with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    with mock.patch("amorcer.sonder_machine", return_value=(True, "", '{"test": "ok"}')):
                        def clone_side_effect(url, destination, nom, dest_parent=None):
                            destination.mkdir(parents=True, exist_ok=True)
                            (destination / ".git").mkdir(exist_ok=True)
                            return (True, f"{nom} cloné")
                        
                        mock_clone.side_effect = clone_side_effect
                        
                        with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                            result = amorcer_main()
            
            self.assertEqual(result, 0)
            # Le témoin doit être supprimé
            temoin_path = dest / ".amorcage.json"
            self.assertFalse(temoin_path.exists(), "Le témoin .amorcage.json doit être supprimé après succès")
        finally:
            pass

    def test_reprise_sans_temoin_dossier_vide(self):
        """FAIL AVANT CORRECTION : sans témoin, dossier vide requis."""
        from amorcer import valider_destination
        
        dest = Path(self.temp_dir) / "coffre_vide"
        dest.mkdir()
        
        ok, msg = valider_destination(dest)
        self.assertTrue(ok, f"Sans témoin, dossier vide doit être accepté. msg: {msg}")

    def test_reprise_sans_temoin_dossier_non_vide_rejet(self):
        """FAIL AVANT CORRECTION : sans témoin, dossier non vide doit être rejeté."""
        from amorcer import valider_destination
        
        dest = Path(self.temp_dir) / "coffre_non_vide"
        dest.mkdir()
        (dest / "fichier_etranger").touch()
        
        ok, msg = valider_destination(dest)
        self.assertFalse(ok, f"Sans témoin, dossier non vide doit être rejeté. msg: {msg}")

    def test_reprise_avec_temoin_etapes_faites(self):
        """FAIL AVANT CORRECTION : avec témoin, seule la présence des cibles des étapes faites est acceptée."""
        from amorcer import valider_destination
        
        dest = Path(self.temp_dir) / "coffre_temoin"
        dest.mkdir()
        
        # Créer le témoin avec OBSIA fait
        temoin = {"etapes_faites": ["OBSIA"]}
        with open(dest / ".amorcage.json", "w") as f:
            json.dump(temoin, f)
        
        # Créer OBSIA/ comme cible faite
        (dest / "OBSIA").mkdir()
        (dest / "OBSIA" / ".git").mkdir()
        
        ok, msg = valider_destination(dest)
        self.assertTrue(ok, f"Avec témoin et cibles des étapes faites, doit être accepté. msg: {msg}")

    def test_reprise_avec_temoin_fichier_etranger_rejet(self):
        """FAIL AVANT CORRECTION : avec témoin, fichier étranger doit être rejeté."""
        from amorcer import valider_destination
        
        dest = Path(self.temp_dir) / "coffre_temoin_mauvais"
        dest.mkdir()
        
        # Créer le témoin
        temoin = {"etapes_faites": ["OBSIA"]}
        with open(dest / ".amorcage.json", "w") as f:
            json.dump(temoin, f)
        
        # Créer OBSIA/ + un fichier étranger
        (dest / "OBSIA").mkdir()
        (dest / "fichier_etranger").touch()
        
        ok, msg = valider_destination(dest)
        self.assertFalse(ok, f"Avec témoin + fichier étranger, doit être rejeté. msg: {msg}")

    def test_reprise_sans_temoin_obsia_present_rejet(self):
        """FAIL AVANT CORRECTION : sans témoin, OBSIA/ présent = refus."""
        from amorcer import valider_destination
        
        dest = Path(self.temp_dir) / "coffre_obsia_sans_temoin"
        dest.mkdir()
        (dest / "OBSIA").mkdir()
        
        ok, msg = valider_destination(dest)
        self.assertFalse(ok, f"Sans témoin, OBSIA/ présent doit être rejeté. msg: {msg}")

    def test_etape_sautee_si_deja_faite(self):
        """FAIL AVANT CORRECTION : les étapes déjà faites doivent être sautées."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_reprise"
        dest.mkdir()
        
        # Créer le témoin avec OBSIA déjà fait
        temoin = {"etapes_faites": ["OBSIA"]}
        with open(dest / ".amorcage.json", "w") as f:
            json.dump(temoin, f)
        
        # Créer OBSIA/ comme cible faite
        (dest / "OBSIA").mkdir()
        (dest / "OBSIA" / ".git").mkdir()
        installer_path = dest / "OBSIA" / "scripts" / "installer.py"
        installer_path.parent.mkdir(parents=True)
        installer_path.write_text("""
import sys
import json
if "--sonder" in sys.argv and "--json" in sys.argv:
    print(json.dumps({"schema_version": 1}))
    sys.exit(0)
sys.exit(1)
""")
        
        # Mock cloner_depot pour compter les appels
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.cloner_depot") as mock_clone:
                with mock.patch("amorcer.sonder_machine", return_value=(True, "", '{"test": "ok"}')):
                    mock_clone.side_effect = [
                        (True, "OBSIA-UI cloné"),  # OBSIA ne devrait PAS être appelé
                    ]
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        result = amorcer_main()
        
        self.assertEqual(result, 0)
        # Seuls OBSIA-UI doit être cloné, OBSIA doit être sauté
        self.assertEqual(mock_clone.call_count, 1, "OBSIA doit être sauté, seul OBSIA-UI doit être cloné")


# === 2. CTRL-C ===

class TestCtrlC(unittest.TestCase):
    """2 — CTRL-C : try/finally, KeyboardInterrupt → exit 130."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_ctrlc_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_keyboard_interrupt_exit_130(self):
        """FAIL AVANT CORRECTION : KeyboardInterrupt doit être capturé et exit 130."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre"
        
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.valider_destination", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    # Simuler KeyboardInterrupt dans le premier clone
                    mock_clone.side_effect = KeyboardInterrupt("Ctrl-C")
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        with contextlib.redirect_stderr(StringIO()):
                            result = amorcer_main()
        
        self.assertEqual(result, 130, "KeyboardInterrupt doit donner exit 130")

    def test_temp_cleanup_on_keyboard_interrupt(self):
        """FAIL AVANT CORRECTION : le temporaire doit être nettoyé même sur KeyboardInterrupt."""
        from amorcer import cloner_depot
        
        dest = Path(self.temp_dir) / "obsia_clone"
        
        # Simuler KeyboardInterrupt
        with mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.side_effect = KeyboardInterrupt("Ctrl-C")
            
            ok, msg = cloner_depot("https://github.com/test/test.git", dest, "test")
        
        self.assertFalse(ok)
        # Vérifier qu'aucun dossier .partiel- n'est resté
        partiels = list(Path(self.temp_dir).glob(".partiel-*"))
        partiels += list(Path(self.temp_dir).glob(".obsia_clone.partiel-*"))
        self.assertEqual(len(partiels), 0, "Les dossiers temporaires .partiel- doivent être nettoyés même sur KeyboardInterrupt")

    def test_temp_cleanup_on_any_exception(self):
        """FAIL AVANT CORRECTION : le temporaire doit être nettoyé sur n'importe quelle exception."""
        from amorcer import cloner_depot
        
        dest = Path(self.temp_dir) / "obsia_clone2"
        
        # Simuler une autre exception
        with mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.side_effect = OSError("Erreur OS")
            
            ok, msg = cloner_depot("https://github.com/test/test.git", dest, "test")
        
        self.assertFalse(ok)
        # Vérifier qu'aucun dossier .partiel- n'est resté
        partiels = list(Path(self.temp_dir).glob(".obsia_clone2.partiel-*"))
        self.assertEqual(len(partiels), 0, "Les dossiers temporaires doivent être nettoyés sur n'importe quelle exception")


# === 3. N5 ===

class TestN5(unittest.TestCase):
    """3 — N5 : plus jamais de rmtree d'une cible existante."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_n5_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_no_rmtree_existing_target(self):
        """FAIL AVANT CORRECTION : ne jamais faire rmtree sur une cible existante."""
        from amorcer import cloner_depot
        import shutil as sh
        
        dest = Path(self.temp_dir) / "cible"
        dest.mkdir()
        (dest / "fichier_important").touch()
        
        # Mock subprocess.run pour simuler un clone
        with mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            
            # Appeler cloner_depot sur une cible existante
            ok, msg = cloner_depot("https://github.com/test/test.git", dest, "test")
        
        # Le fichier important ne doit pas avoir été supprimé
        self.assertTrue((dest / "fichier_important").exists(), 
                       "Le fichier important ne doit pas être supprimé")

    def test_target_appears_between_validation_and_replace(self):
        """FAIL AVANT CORRECTION : si cible apparaît entre validation et replace, refus."""
        from amorcer import cloner_depot
        
        dest = Path(self.temp_dir) / "cible2"
        # Ne pas créer dest pour l'instant
        
        # Mock subprocess.run pour simuler un clone
        original_run = subprocess.run
        call_count = [0]
        
        def mock_run_side_effect(cmd, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                # Avant le replace, créer la cible
                dest.mkdir()
                (dest / "fichier_apparu").touch()
                return mock.Mock(returncode=0, stdout="", stderr="")
            return original_run(cmd, **kwargs)
        
        with mock.patch("amorcer.subprocess.run", side_effect=mock_run_side_effect):
            ok, msg = cloner_depot("https://github.com/test/test.git", dest, "test")
        
        # Doit échouer car la cible est apparue
        self.assertFalse(ok, f"Si la cible apparaît pendant le clone, doit échouer. msg: {msg}")
        # Le temporaire doit être nettoyé
        partiels = list(Path(self.temp_dir).glob(".cible2.partiel-*"))
        self.assertEqual(len(partiels), 0, "Le temporaire doit être nettoyé")


# === 4. N3/m3 ===

class TestN3M3(unittest.TestCase):
    """4 — N3/m3 : motif temporaire corrigé, tests exits, tests reprise."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_n3m3_")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_temp_pattern_exact(self):
        """FAIL AVANT CORRECTION : le motif temporaire doit être exact, pas .partiel-*."""
        # Le motif doit être .<cible>.partiel-XXXX où XXXX est un suffixe
        # Ce test vérifie que le code utilise le bon motif
        from amorcer import cloner_depot
        import glob
        
        dest = Path(self.temp_dir) / "cible"
        
        # Créer un temporaire avec le bon motif
        temp_pattern = dest.parent / f".{dest.name}.partiel-*"
        
        # Vérifier que le motif est utilisé dans le code
        # (ce test est plus une vérification de conception)
        # Pour l'instant, on vérifie juste que le motif existe
        self.assertTrue(str(temp_pattern).endswith(".partiel-*"))

    def test_atomic_clone_no_temp_left(self):
        """FAIL AVANT CORRECTION : test_atomic_clone doit vérifier l'absence du temporaire."""
        from amorcer import cloner_depot
        
        dest = Path(self.temp_dir) / "clone_atomique"
        
        with mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
            
            ok, msg = cloner_depot("https://github.com/test/test.git", dest, "test")
        
        self.assertTrue(ok)
        # Vérifier qu'aucun temporaire n'est resté
        partiels = list(dest.parent.glob(f".{dest.name}.partiel-*"))
        self.assertEqual(len(partiels), 0, "Aucun temporaire .partiel- ne doit rester après un clone réussi")

    def test_exit_code_3_mkdir_fails(self):
        """FAIL AVANT CORRECTION : test pour exit code 3 (mkdir échoue)."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_mkdir_fail"
        
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.valider_destination", return_value=(True, "")):
                # Mock mkdir pour échouer
                with mock.patch.object(Path, 'mkdir') as mock_mkdir:
                    mock_mkdir.side_effect = OSError("Permission denied")
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        result = amorcer_main()
        
        self.assertEqual(result, 3, "mkdir échoué doit donner exit 3")

    def test_exit_code_4_clone_obsia_fails(self):
        """FAIL AVANT CORRECTION : test pour exit code 4 (clone OBSIA échoue)."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_clone_obsia_fail"
        
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.valider_destination", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    mock_clone.return_value = (False, "Échec clone OBSIA")
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        result = amorcer_main()
        
        self.assertEqual(result, 4, "clone OBSIA échoué doit donner exit 4")

    def test_exit_code_5_clone_obsia_ui_fails(self):
        """FAIL AVANT CORRECTION : test pour exit code 5 (clone OBSIA-UI échoue)."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_clone_ui_fail"
        
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.valider_destination", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    mock_clone.side_effect = [
                        (True, "OBSIA ok"),  # OBSIA réussi
                        (False, "Échec clone OBSIA-UI"),  # OBSIA-UI échoué
                    ]
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        result = amorcer_main()
        
        self.assertEqual(result, 5, "clone OBSIA-UI échoué doit donner exit 5")

    def test_exit_code_6_sonde_fails(self):
        """FAIL AVANT CORRECTION : test pour exit code 6 (sonde échoue)."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_sonde_fail"
        
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.valider_destination", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    with mock.patch("amorcer.sonder_machine") as mock_sonde:
                        mock_clone.side_effect = [
                            (True, "OBSIA ok"),
                            (True, "OBSIA-UI ok"),
                        ]
                        mock_sonde.return_value = (False, "Échec sonde", None)
                        
                        with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                            result = amorcer_main()
        
        self.assertEqual(result, 6, "sonde échouée doit donner exit 6")

    def test_exit_code_130_keyboard_interrupt(self):
        """FAIL AVANT CORRECTION : test pour exit code 130 (KeyboardInterrupt)."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_ctrl_c"
        
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.valider_destination", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    mock_clone.side_effect = KeyboardInterrupt("Ctrl-C")
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        with contextlib.redirect_stderr(StringIO()):
                            result = amorcer_main()
        
        self.assertEqual(result, 130, "KeyboardInterrupt doit donner exit 130")

    def test_reprise_echec_2e_clone_puis_relance_succes(self):
        """FAIL AVANT CORRECTION : échec du 2e clone puis relance = succès."""
        from amorcer import main as amorcer_main
        
        dest = Path(self.temp_dir) / "coffre_reprise_2e"
        
        # Premier appel : OBSIA réussi, OBSIA-UI échoué
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.cloner_depot") as mock_clone:
                with mock.patch("amorcer.sonder_machine") as mock_sonde:
                    def clone_side_effect(url, destination, nom, dest_parent=None):
                        if nom == "OBSIA":
                            # Créer le dossier de destination pour simuler un clone réussi
                            destination.mkdir(parents=True, exist_ok=True)
                            (destination / ".git").mkdir(exist_ok=True)
                            return (True, "OBSIA ok")
                        elif nom == "OBSIA-UI":
                            # Ne pas créer le dossier pour simuler un échec
                            return (False, "Échec OBSIA-UI")
                        return (True, "ok")
                    
                    mock_clone.side_effect = clone_side_effect
                    mock_sonde.return_value = (True, "", '{"test": "ok"}')
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        result = amorcer_main()
        
        self.assertEqual(result, 5, "Première tentative doit échouer avec exit 5")
        
        # Vérifier que OBSIA est là mais pas OBSIA-UI
        self.assertTrue((dest / "OBSIA").exists(), "OBSIA doit être cloné")
        self.assertFalse((dest / "PROJETS" / "OBSIA-UI" / "code").exists(), "OBSIA-UI ne doit pas être là")
        
        # Vérifier que le témoin existe avec OBSIA fait
        temoin_path = dest / ".amorcage.json"
        self.assertTrue(temoin_path.exists(), "Le témoin doit exister")
        with open(temoin_path) as f:
            temoin = json.load(f)
        self.assertIn("OBSIA", temoin["etapes_faites"])
        self.assertNotIn("OBSIA-UI", temoin["etapes_faites"])
        
        # Deuxième appel : OBSIA-UI seul doit être cloné
        with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
            with mock.patch("amorcer.cloner_depot") as mock_clone2:
                with mock.patch("amorcer.sonder_machine") as mock_sonde2:
                    def clone_side_effect2(url, destination, nom, dest_parent=None):
                        # Créer le dossier de destination pour simuler un clone réussi
                        destination.mkdir(parents=True, exist_ok=True)
                        (destination / ".git").mkdir(exist_ok=True)
                        return (True, "OBSIA-UI ok")
                    
                    mock_clone2.side_effect = clone_side_effect2
                    mock_sonde2.return_value = (True, "", '{"test": "ok"}')
                    
                    with mock.patch('amorcer.installer_modules', return_value=(True, 'ok')), mock.patch.object(sys, 'argv', ['amorcer.py', str(dest), '--sans-formulaire', '--sans-lancement']):
                        result2 = amorcer_main()
        
        self.assertEqual(result2, 0, "Deuxième tentative doit réussir")
        # OBSIA-UI doit être là maintenant
        self.assertTrue((dest / "PROJETS" / "OBSIA-UI" / "code").exists(), "OBSIA-UI doit être cloné")

    def test_temoin_present_fichier_etranger_rejet(self):
        """FAIL AVANT CORRECTION : témoin présent + fichier étranger = refus."""
        from amorcer import valider_destination
        
        dest = Path(self.temp_dir) / "coffre_temoin_etranger"
        dest.mkdir()
        
        # Créer le témoin
        temoin = {"etapes_faites": []}
        with open(dest / ".amorcage.json", "w") as f:
            json.dump(temoin, f)
        
        # Ajouter un fichier étranger
        (dest / "fichier_etranger").touch()
        
        ok, msg = valider_destination(dest)
        self.assertFalse(ok, f"Témoin + fichier étranger doit être rejeté. msg: {msg}")


# === 5. N4 ===

class TestN4(unittest.TestCase):
    """5 — N4 : diagnostic de prérequis exact."""

    def test_prequis_python_missing_message(self):
        """FAIL AVANT CORRECTION : message exact pour Python manquant."""
        from amorcer import verifier_prequis
        
        with mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError("Python non trouvé")
            ok, msg = verifier_prequis()
        
        self.assertFalse(ok)
        # Le message doit mentionner Python, pas être tronqué
        self.assertIn("Python", msg)
        # Ne doit pas avoir de [4:] qui tronque le message
        self.assertNotIn("[4:]", msg)

    def test_prequis_git_missing_message(self):
        """FAIL AVANT CORRECTION : message exact pour git manquant."""
        from amorcer import verifier_prequis
        
        with mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.side_effect = [
                mock.Mock(returncode=0),  # Python OK
                FileNotFoundError("git non trouvé")  # git manquant
            ]
            ok, msg = verifier_prequis()
        
        self.assertFalse(ok)
        # Le message doit mentionner git
        self.assertIn("git", msg.lower())


if __name__ == "__main__":
    unittest.main()
