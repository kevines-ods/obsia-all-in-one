# Garde-fou : configuration et données de la machine redirigées (voir garde_environnement).
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import garde_environnement  # noqa: E402,F401
#!/usr/bin/env python3
"""Tests unitaires pour amorcer.py — T1.2.

Tests avec unittest (stdlib), sans dépendances externes.
Les clones sont simulés par des dépôts git locaux (pas de réseau).
"""

import os
import sys
import json
import subprocess
import tempfile
import shutil
import unittest
from pathlib import Path
from unittest import mock

# Ajouter le parent au path pour importer amorcer
sys.path.insert(0, str(Path(__file__).parent.parent))

from amorcer import (
    verifier_prequis,
    obtenir_destination_from_list,
    valider_destination,
    cloner_depot,
    sonder_machine,
    versions_epinglees,
    ajouter_versions_epinglees,
)


class TestPrerequis(unittest.TestCase):
    """Tests pour la vérification des prérequis."""

    @mock.patch("amorcer.subprocess.run")
    def test_prequis_ok(self, mock_run):
        """Test : Python et git sont disponibles."""
        mock_run.side_effect = [
            mock.Mock(returncode=0, stdout=b"Python 3.11", stderr=b""),
            mock.Mock(returncode=0, stdout=b"git 2.40", stderr=b""),
        ]
        ok, msg = verifier_prequis()
        self.assertTrue(ok)
        self.assertEqual(msg, "")

    @mock.patch("amorcer.subprocess.run")
    def test_prequis_python_manquant(self, mock_run):
        """Test : Python est absent."""
        mock_run.side_effect = FileNotFoundError("Python non trouvé")
        ok, msg = verifier_prequis()
        self.assertFalse(ok)
        self.assertIn("Python 3", msg)

    @mock.patch("amorcer.subprocess.run")
    def test_prequis_git_manquant(self, mock_run):
        """Test : Python OK, git absent."""
        mock_run.side_effect = [
            mock.Mock(returncode=0, stdout=b"Python 3.11", stderr=b""),
            FileNotFoundError("git non trouvé"),
        ]
        ok, msg = verifier_prequis()
        self.assertFalse(ok)
        self.assertIn("git", msg)


class TestDestination(unittest.TestCase):
    """Tests pour la validation de la destination."""

    def setUp(self):
        """Créer un temporaire pour les tests."""
        self.temp_dir = tempfile.mkdtemp(prefix="test_amorcer_")

    def tearDown(self):
        """Nettoyer le temporaire."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_destination_non_existante(self):
        """Test : le parent existe, destination n'existe pas encore."""
        chemin = Path(self.temp_dir) / "nouveau_coffre"
        ok, msg = valider_destination(chemin)
        self.assertTrue(ok)
        self.assertEqual(msg, "")

    def test_destination_dossier_non_vide(self):
        """Test : refus d'un dossier non vide."""
        chemin = Path(self.temp_dir) / "non_vide"
        chemin.mkdir()
        (chemin / "fichier").touch()
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        self.assertIn("n'est pas vide", msg)

    def test_destination_coffre_existant_obsia(self):
        """Test : refus d'un coffre existant (OBSIA/ présent) - sans témoin, dossier non vide."""
        chemin = Path(self.temp_dir) / "coffre_existant"
        chemin.mkdir()
        (chemin / "OBSIA").mkdir()
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        # Sans témoin, OBSIA/ seul = dossier non vide
        self.assertIn("n'est pas vide", msg)

    def test_destination_coffre_existant_agents_md(self):
        """Test : refus d'un coffre existant (AGENTS.md présent)."""
        chemin = Path(self.temp_dir) / "coffre_existant2"
        chemin.mkdir()
        (chemin / "AGENTS.md").touch()
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        self.assertIn("coffre existe déjà", msg)

    def test_destination_lien_symbolique(self):
        """Test : refus d'un lien symbolique."""
        chemin = Path(self.temp_dir) / "lien_symb"
        cible = Path(self.temp_dir) / "cible"
        cible.mkdir()
        try:
            chemin.symlink_to(cible)
        except OSError:
            # Windows ne supporte pas toujours les liens symboliques
            self.skipTest("Les liens symboliques ne sont pas supportés sur ce système")
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        self.assertIn("lien symbolique", msg)

    def test_destination_est_fichier(self):
        """Test : refus si le chemin existe et est un fichier."""
        chemin = Path(self.temp_dir) / "fichier"
        chemin.touch()
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        self.assertIn("est un fichier", msg)

    def test_destination_parent_inexistant(self):
        """Test : refus si le parent n'existe pas."""
        chemin = Path(self.temp_dir) / "inexistant" / "coffre"
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        self.assertIn("parent n'existe pas", msg)

    def test_destination_parent_non_dossier(self):
        """Test : refus si le parent n'est pas un dossier."""
        parent_file = Path(self.temp_dir) / "parent_fichier"
        parent_file.touch()
        chemin = parent_file / "coffre"
        ok, msg = valider_destination(chemin)
        self.assertFalse(ok)
        self.assertIn("parent n'est pas un dossier", msg)

    def test_destination_dossier_vide_ok(self):
        """Test : un dossier vide est accepté."""
        chemin = Path(self.temp_dir) / "dossier_vide"
        chemin.mkdir()
        ok, msg = valider_destination(chemin)
        self.assertTrue(ok)

    def test_destination_avec_espaces(self):
        """Test : les chemins avec espaces sont gérés."""
        chemin = Path(self.temp_dir) / "dossier avec espaces" / "coffre"
        ok, msg = valider_destination(chemin)
        # Le parent n'existe pas, donc ça doit échouer
        self.assertFalse(ok)
        # Mais créons le parent
        (Path(self.temp_dir) / "dossier avec espaces").mkdir()
        ok, msg = valider_destination(chemin)
        self.assertTrue(ok)

    def test_destination_avec_accents(self):
        """Test : les chemins avec accents sont gérés (UTF-8)."""
        chemin = Path(self.temp_dir) / "dossier_éàè" / "coffre"
        (Path(self.temp_dir) / "dossier_éàè").mkdir()
        ok, msg = valider_destination(chemin)
        self.assertTrue(ok)


class TestObtenirDestination(unittest.TestCase):
    """Tests pour l'obtention de la destination."""

    def setUp(self):
        """Créer un temporaire."""
        self.temp_dir = tempfile.mkdtemp(prefix="test_amorcer_")

    def tearDown(self):
        """Nettoyer."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_destination_depuis_argument(self):
        """Test : destination depuis argument."""
        args = ["amorcer.py", str(Path(self.temp_dir) / "coffre")]
        dest = obtenir_destination_from_list(args)
        self.assertIsNotNone(dest)
        self.assertEqual(dest, Path(self.temp_dir) / "coffre")

    def test_destination_relative_preserve(self):
        """Test : un chemin relatif est préservé (B4: chemin brut avant résolution)."""
        args = ["amorcer.py", "coffre_relatif"]
        dest = obtenir_destination_from_list(args)
        self.assertIsNotNone(dest)
        # B4: le chemin est préservé tel quel (relatif)
        self.assertEqual(dest, Path("coffre_relatif"))


class TestClonerDepot(unittest.TestCase):
    """Tests pour le clonage des dépôts (simulé avec des dépôts locaux)."""

    def setUp(self):
        """Créer des dépôts git locaux de test."""
        self.temp_dir = tempfile.mkdtemp(prefix="test_amorcer_")
        
        # Créer un dépôt OBSIA local
        self.obsia_src = Path(self.temp_dir) / "obsia_src"
        self.obsia_src.mkdir()
        subprocess = __import__('subprocess')
        subprocess.run(["git", "init"], cwd=str(self.obsia_src), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=str(self.obsia_src), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(self.obsia_src), check=True, capture_output=True)
        (self.obsia_src / "README.md").write_text("# OBSIA")
        subprocess.run(["git", "add", "."], cwd=str(self.obsia_src), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "Initial"], cwd=str(self.obsia_src), check=True, capture_output=True)
        
        # Créer un dépôt OBSIA-UI local
        self.obsia_ui_src = Path(self.temp_dir) / "obsia_ui_src"
        self.obsia_ui_src.mkdir()
        subprocess.run(["git", "init"], cwd=str(self.obsia_ui_src), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=str(self.obsia_ui_src), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(self.obsia_ui_src), check=True, capture_output=True)
        (self.obsia_ui_src / "README.md").write_text("# OBSIA-UI")
        subprocess.run(["git", "add", "."], cwd=str(self.obsia_ui_src), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "Initial"], cwd=str(self.obsia_ui_src), check=True, capture_output=True)

    def tearDown(self):
        """Nettoyer."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_cloner_depot_nouveau(self):
        """Test : clonage d'un nouveau dépôt."""
        dest = Path(self.temp_dir) / "obsia_clone"
        ok, msg = cloner_depot(str(self.obsia_src), dest, "OBSIA")
        self.assertTrue(ok)
        self.assertTrue(dest.exists())
        self.assertTrue((dest / "README.md").exists())

    def test_cloner_depot_idempotent(self):
        """Test : clonage idempotent (déjà présent)."""
        dest = Path(self.temp_dir) / "obsia_clone2"
        # Premier clone
        ok, msg = cloner_depot(str(self.obsia_src), dest, "OBSIA")
        self.assertTrue(ok)
        
        # Configurer la remote pour pointer vers GitHub (simuler un vrai clone)
        subprocess.run(
            ["git", "remote", "set-url", "origin", "https://github.com/kevines-ods/OBSIA.git"],
            cwd=str(dest), check=True, capture_output=True
        )
        
        # Deuxième appel (doit être idempotent)
        ok, msg = cloner_depot(str(self.obsia_src), dest, "OBSIA")
        self.assertTrue(ok)
        # msg est vide mais ok est True, ce qui indique succès sans action

    def test_cloner_depot_parent_cible_manquant(self):
        """Test : cible à plusieurs niveaux (PROJETS/OBSIA-UI/code), parent intermédiaire absent.

        Le temporaire est cloné dans le coffre (dest_parent, qui existe) mais la cible
        finale PROJETS/OBSIA-UI/code a un parent PROJETS/OBSIA-UI qui n'existe pas.
        Sans le mkdir(parents=True) de cloner_depot, os.replace lève FileNotFoundError
        (rename(2) → ENOENT : parent manquant) et la fonction s'échoue.
        Avec le fix, cloner_depot crée le parent avant os.replace et réussit.
        """
        coffre = Path(self.temp_dir) / "coffre"
        coffre.mkdir()  # dest_parent (le coffre) existe déjà
        # Cible à 3 niveaux ; le parent PROJETS/OBSIA-UI n'existe pas encore
        dest = coffre / "PROJETS" / "OBSIA-UI" / "code"
        ok, msg = cloner_depot(str(self.obsia_ui_src), dest, "OBSIA-UI", coffre)
        self.assertTrue(ok, f"le clonage vers une cible multi-niveaux devrait réussir, msg={msg}")
        self.assertTrue((dest / "README.md").exists())
        self.assertTrue((dest / ".git").exists())


class TestSonderMachine(unittest.TestCase):
    """Tests pour le sondage machine."""

    def setUp(self):
        """Créer un temporaire."""
        self.temp_dir = tempfile.mkdtemp(prefix="test_amorcer_")

    def tearDown(self):
        """Nettoyer."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @mock.patch("amorcer.subprocess.run")
    def test_sonder_installateur_manquant(self, mock_run):
        """Test : l'installateur n'existe pas."""
        coffre_path = Path(self.temp_dir) / "coffre"
        ok, msg, json_out = sonder_machine(coffre_path)
        self.assertFalse(ok)
        self.assertIn("n'a pas été trouvé", msg)
        self.assertIsNone(json_out)

    @mock.patch("amorcer.subprocess.run")
    def test_sonder_echec_installateur(self, mock_run):
        """Test : l'installateur échoue."""
        coffre_path = Path(self.temp_dir) / "coffre"
        installer_path = coffre_path / "OBSIA" / "scripts" / "installer.py"
        installer_path.parent.mkdir(parents=True)
        installer_path.touch()
        
        mock_run.return_value = mock.Mock(
            returncode=1,
            stdout="",
            stderr="Erreur de sondage",
        )
        ok, msg, json_out = sonder_machine(coffre_path)
        self.assertFalse(ok)
        self.assertIn("a échoué", msg)
        self.assertIsNone(json_out)

    @mock.patch("amorcer.subprocess.run")
    def test_sonder_json_valide(self, mock_run):
        """Test : sondage retourne JSON valide."""
        coffre_path = Path(self.temp_dir) / "coffre"
        installer_path = coffre_path / "OBSIA" / "scripts" / "installer.py"
        installer_path.parent.mkdir(parents=True)
        installer_path.touch()
        
        json_output = '{"schema_version": 1, "systeme": {}, "modules": []}'
        mock_run.return_value = mock.Mock(
            returncode=0,
            stdout=json_output,
            stderr="",
        )
        ok, msg, json_out = sonder_machine(coffre_path)
        self.assertTrue(ok)
        self.assertEqual(json_out, json_output)

    @mock.patch("amorcer.subprocess.run")
    def test_sonder_json_invalide(self, mock_run):
        """Test : sondage retourne JSON invalide."""
        coffre_path = Path(self.temp_dir) / "coffre"
        installer_path = coffre_path / "OBSIA" / "scripts" / "installer.py"
        installer_path.parent.mkdir(parents=True)
        installer_path.touch()
        
        mock_run.return_value = mock.Mock(
            returncode=0,
            stdout="pas du json",
            stderr="",
        )
        ok, msg, json_out = sonder_machine(coffre_path)
        self.assertFalse(ok)
        self.assertIn("n'est pas du JSON valide", msg)
        self.assertIsNone(json_out)


class TestIntegration(unittest.TestCase):
    """Tests d'intégration."""

    def setUp(self):
        """Créer un temporaire."""
        self.temp_dir = tempfile.mkdtemp(prefix="test_amorcer_int_")

    def tearDown(self):
        """Nettoyer."""
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_main_creation_coffre(self):
        """Test : main crée un coffre valide."""
        from amorcer import main as main_func
        from io import StringIO
        import contextlib
        
        coffre_path = Path(self.temp_dir) / "test_coffre"
        
        # Simuler l'entrée utilisateur
        with mock.patch("builtins.input", return_value=str(coffre_path)):
            with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot") as mock_clone:
                    with mock.patch("amorcer.sonder_machine", return_value=(True, "FR: Sondage terminé avec succès. / EN: Probe completed successfully.", '{"test": "ok"}')):
                        mock_clone.side_effect = [
                            (True, "OBSIA cloné"),
                            (True, "OBSIA-UI cloné"),
                        ]
                        
                        # Capturer stdout et stderr
                        f_out = StringIO()
                        f_err = StringIO()
                        # Passer des arguments explicites pour éviter sys.argv
                        with contextlib.redirect_stdout(f_out):
                            with contextlib.redirect_stderr(f_err):
                                with mock.patch("amorcer.installer_outils", return_value=(True, None)), mock.patch("amorcer.preparer_secrets", return_value=(True, None)), mock.patch("amorcer.installer_modules", return_value=(True, "ok")):
                                    result = main_func(['amorcer.py', '--sans-formulaire', '--sans-lancement'])
                        
                        self.assertEqual(result, 0)
                        output = f_out.getvalue() + f_err.getvalue()
                        # Les messages sont maintenant sur stderr
                        self.assertIn("Destination valide", f_err.getvalue())
                        self.assertIn("Sondage terminé", f_err.getvalue())
                        # Le JSON est sur stdout, enrichi des versions épinglées
                        # (T1.6) : le vrai versions.json du dépôt est lu.
                        ligne = json.loads(f_out.getvalue())
                        self.assertEqual(ligne["test"], "ok")
                        self.assertIn("sops", ligne["versions"])
                        self.assertIn("sha256", ligne["versions"]["sops"])


    def test_main_outils_succes(self):
        """Test : main installe les outils (mockés) puis réussit.

        Le témoin enregistre l'étape « outils » comme les clones (OBSIA, OBSIA-UI),
        dans le même ordre ; installer_outils est appelé une fois (il parcourt
        sops puis age en interne).
        """
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        dest = Path(self.temp_dir) / "coffre_outils_ok"

        with mock.patch("builtins.input", return_value=str(dest)):
            with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")):
                    with mock.patch("amorcer.installer_outils", return_value=(True, None)) as mock_outils, mock.patch("amorcer.preparer_secrets", return_value=(True, None)), mock.patch("amorcer.installer_modules", return_value=(True, "ok")):
                        with mock.patch("amorcer._ajouter_etape_temoin") as mock_add:
                            with mock.patch("amorcer.sonder_machine", return_value=(True, "ok", '{"t": 1}')):
                                f_err = StringIO()
                                with contextlib.redirect_stdout(StringIO()):
                                    with contextlib.redirect_stderr(f_err):
                                        result = main_func(['amorcer.py', '--sans-formulaire', '--sans-lancement'])

        self.assertEqual(result, 0)
        self.assertEqual(mock_outils.call_count, 1)
        # Étapes enregistrées dans le témoin, dans l'ordre (clones, outils, secrets).
        etapes = [c.args[1] for c in mock_add.call_args_list if len(c.args) >= 2]
        self.assertEqual(etapes, ["OBSIA", "OBSIA-UI", "outils", "secrets"])

    def test_main_secrets_echec_exit_8(self):
        """Échec de préparation des secrets → exit 8, sans l'étape « secrets »."""
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        dest = Path(self.temp_dir) / "coffre_secrets_ko"
        with mock.patch("builtins.input", return_value=str(dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.installer_modules", return_value=(True, "ok")), \
             mock.patch("amorcer.preparer_secrets", return_value=(False, "ERREUR / ERROR : test")), \
             mock.patch("amorcer._ajouter_etape_temoin") as mock_add, \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", '{"t": 1}')):
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(StringIO()):
                result = main_func(['amorcer.py', '--sans-formulaire', '--sans-lancement'])
        self.assertEqual(result, 8)
        etapes = [c.args[1] for c in mock_add.call_args_list if len(c.args) >= 2]
        self.assertNotIn("secrets", etapes)

    def test_preparer_secrets_n_affiche_aucune_valeur(self):
        """preparer_secrets ne rapporte que des états, jamais de valeur."""
        import amorcer
        from io import StringIO
        import contextlib

        etat = {"cle_age": "cree", "regles": "cree", "secrets_commun": "cree",
                "secrets_service": "deja-present", "reglages": "cree"}
        err = StringIO()
        with mock.patch("amorcer.magasin_secrets.preparer", return_value=etat), \
             contextlib.redirect_stderr(err):
            ok, message = amorcer.preparer_secrets(Path("coffre"))
        self.assertTrue(ok)
        self.assertIsNone(message)
        self.assertIn("secrets communs : créé", err.getvalue())
        self.assertIn("déjà présent", err.getvalue())

    def test_main_outils_empreinte_invalide(self):
        """Test : échec d'empreinte → exit 7, témoin conservé pour la reprise.

        Le témoin existe toujours (non supprimé) et ne marque PAS l'étape « outils »
        (la relance reprendra au bon endroit) ; les clones réussis y sont présents.
        """
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        dest = Path(self.temp_dir) / "coffre_outils_ko"

        with mock.patch("builtins.input", return_value=str(dest)):
            with mock.patch("amorcer.verifier_prequis", return_value=(True, "")):
                with mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")):
                    with mock.patch("amorcer.installer_outils",
                                    return_value=(False, "FR/EN: Empreinte SHA-256 invalide pour sops.")):
                        with mock.patch("amorcer.sonder_machine", return_value=(True, "ok", '{}')):
                            f_err = StringIO()
                            with contextlib.redirect_stdout(StringIO()):
                                with contextlib.redirect_stderr(f_err):
                                    result = main_func(['amorcer.py', '--sans-formulaire', '--sans-lancement'])

        self.assertEqual(result, 7)
        # Le témoin est conservé (non supprimé) et ne marque pas « outils ».
        self.assertTrue((dest / ".amorcage.json").is_file())
        temoin = json.loads((dest / ".amorcage.json").read_text(encoding="utf-8"))
        self.assertEqual(temoin["etapes_faites"], ["OBSIA", "OBSIA-UI"])
        self.assertNotIn("outils", temoin["etapes_faites"])


if __name__ == "__main__":
    unittest.main()


class TestVersionsEpinglees(unittest.TestCase):
    """T1.6 : la ligne JSON machine porte les outils épinglés de cette plateforme."""

    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix="test_versions_")
        self.versions_path = Path(self.temp) / "versions.json"
        self.versions_path.write_text(json.dumps({
            "sops": {"version": "3.13.3",
                     "linux-x64": {"sha256": "aa", "empreintes": {"sops": "aa"}},
                     "windows-x64": {"sha256": "bb", "empreintes": {"sops.exe": "bb"}}},
            "age": {"version": "1.1.1",
                    "linux-x64": {"sha256": "cc", "empreintes": {"age": "cc", "age-keygen": "cc"}},
                    "windows-x64": {"sha256": "dd", "empreintes": {"age.exe": "dd"}}},
        }), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.temp, ignore_errors=True)

    @mock.patch("amorcer.outils.plateforme", return_value="linux-x64")
    def test_les_versions_de_la_plateforme_sont_lues(self, _):
        e = versions_epinglees(self.versions_path)
        self.assertEqual(e["sops"]["version"], "3.13.3")
        self.assertEqual(e["sops"]["sha256"], "aa")
        self.assertEqual(e["sops"]["empreintes"], {"sops": "aa"})
        self.assertEqual(e["age"]["version"], "1.1.1")
        self.assertEqual(e["age"]["empreintes"], {"age": "cc", "age-keygen": "cc"})

    @mock.patch("amorcer.outils.plateforme", return_value="linux-x64")
    def test_la_ligne_json_machine_porte_les_versions(self, _):
        ligne = '{"schema_version": 1, "systeme": {}, "modules": []}'
        fusion = json.loads(ajouter_versions_epinglees(ligne, self.versions_path))
        self.assertEqual(fusion["schema_version"], 1)
        self.assertEqual(fusion["versions"]["sops"]["sha256"], "aa")
        # une seule ligne, aucun ajout de bruit autour
        self.assertEqual(ajouter_versions_epinglees(ligne, self.versions_path).count("\n"), 0)

    def test_fichier_absent_la_ligne_repart_telle_quelle(self):
        ligne = '{"schema_version": 1}'
        self.assertEqual(ajouter_versions_epinglees(ligne, Path(self.temp) / "absent.json"), ligne)

    @mock.patch("amorcer.outils.plateforme", return_value="linux-x64")
    def test_plateforme_absente_la_ligne_repart_telle_quelle(self, _):
        path = Path(self.temp) / "autre.json"
        path.write_text(json.dumps({"sops": {"version": "1", "windows-x64": {"sha256": "x"}}}),
                        encoding="utf-8")
        ligne = '{"schema_version": 1}'
        self.assertEqual(ajouter_versions_epinglees(ligne, path), ligne)


SONDE_T24 = json.dumps({"schema_version": 1, "systeme": {}, "modules": [
    {"name": "noyau", "essentiel": True, "requiert": [], "verdict": True},
    {"name": "construction", "essentiel": False, "requiert": ["noyau"], "verdict": False},
    {"name": "diagrammes", "essentiel": False, "requiert": [], "verdict": None},
]})


class TestChoixParDefaut(unittest.TestCase):
    """T2.4 — --sans-formulaire : les défauts de la sonde (verdict != false)."""

    def test_defauts_sonde(self):
        import amorcer
        choix = amorcer.choix_par_defaut(SONDE_T24)
        self.assertEqual(choix, {"modules": ["noyau", "diagrammes"],
                                 "moteur_url": "", "cle": ""})


class TestAppliquerInstallation(unittest.TestCase):
    """T2.4 — appliquer_installation : installer.py d'abord, secrets ensuite."""

    def test_ordre_et_valeurs(self):
        import amorcer
        appels = []
        with mock.patch("amorcer.installer_modules",
                        side_effect=lambda c, m: appels.append(("install", list(m))) or (True, "ok")), \
             mock.patch("amorcer.preparer_secrets",
                        side_effect=lambda c, moteur_url="", cle="": appels.append(("secrets", moteur_url, cle)) or (True, None)):
            ok, message, code = amorcer.appliquer_installation(
                Path("/coffre"), {"modules": ["noyau"], "moteur_url": "http://127.0.0.1:8090/v1",
                                  "cle": "sk-zzz-ne-fuit-pas"})
        self.assertTrue(ok)
        self.assertEqual(code, 0)
        self.assertEqual(appels, [("install", ["noyau"]),
                                  ("secrets", "http://127.0.0.1:8090/v1", "sk-zzz-ne-fuit-pas")])

    def test_echec_installer_exit_10_secrets_non_appele(self):
        import amorcer
        with mock.patch("amorcer.installer_modules", return_value=(False, "ko install")), \
             mock.patch("amorcer.preparer_secrets") as mock_sec:
            ok, message, code = amorcer.appliquer_installation(
                Path("/coffre"), {"modules": ["noyau"], "moteur_url": "", "cle": ""})
        self.assertFalse(ok)
        self.assertEqual(code, 10)
        mock_sec.assert_not_called()

    def test_echec_secrets_exit_8(self):
        import amorcer
        with mock.patch("amorcer.installer_modules", return_value=(True, "ok")), \
             mock.patch("amorcer.preparer_secrets", return_value=(False, "ko secrets")):
            ok, message, code = amorcer.appliquer_installation(
                Path("/coffre"), {"modules": ["noyau"], "moteur_url": "", "cle": ""})
        self.assertFalse(ok)
        self.assertEqual(code, 8)


class TestMainT24(unittest.TestCase):
    """T2.4 — nouvel ordre dans main() : sonde → choix → install → secrets."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_t24_")
        self.dest = Path(self.temp_dir) / "coffre"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_main(self, argv, sonde_json=SONDE_T24, recorder=None):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        def record(nom):
            def _f(*a, **k):
                if recorder is not None:
                    recorder.append(nom)
                if nom == "sonde":
                    return (True, "ok", sonde_json)
                if nom == "install":
                    return (True, "ok")
                if nom == "secrets":
                    return (True, None)
                return (True, "")
            return _f

        f_out, f_err = StringIO(), StringIO()
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")), \
             mock.patch("amorcer.installer_outils", side_effect=record("outils")), \
             mock.patch("amorcer.sonder_machine", side_effect=record("sonde")), \
             mock.patch("amorcer.installer_modules", side_effect=record("install")), \
             mock.patch("amorcer.preparer_secrets", side_effect=record("secrets")):
            with contextlib.redirect_stdout(f_out), contextlib.redirect_stderr(f_err):
                result = main_func(argv)
        return result, f_out.getvalue(), f_err.getvalue()

    def test_sans_formulaire_ordre_sonde_puis_install_puis_secrets(self):
        recorder = []
        code, out, err = self._run_main(['amorcer.py', '--sans-formulaire', '--sans-lancement'], recorder=recorder)
        self.assertEqual(code, 0, err)
        self.assertEqual(recorder, ["outils", "sonde", "install", "secrets"])
        json.loads(out)  # stdout = la ligne JSON
        self.assertNotIn("lancer.py", out)
        self.assertIn("lancer.py", err)

    def test_echec_installer_exit_10(self):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.installer_modules", return_value=(False, "ERREUR install")), \
             mock.patch("amorcer.preparer_secrets") as mock_sec:
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(StringIO()):
                code = main_func(['amorcer.py', '--sans-formulaire', '--sans-lancement'])
        self.assertEqual(code, 10)
        mock_sec.assert_not_called()
        self.assertTrue((self.dest / ".amorcage.json").is_file())  # témoin conservé

    def test_delai_formulaire_exit_9(self):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib
        serveur = object()
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.formulaire.demarrer", return_value=("http://127.0.0.1:1/?t=x", serveur)) as mock_dem, \
             mock.patch("amorcer.formulaire.attendre", return_value=None), \
             mock.patch("amorcer.formulaire.arreter") as mock_arret, \
             mock.patch("webbrowser.open", side_effect=Exception("pas de navigateur")):
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(StringIO()):
                code = main_func(['amorcer.py'])
        self.assertEqual(code, 9)
        mock_dem.assert_called_once()
        mock_arret.assert_called_once_with(serveur)
        self.assertTrue((self.dest / ".amorcage.json").is_file())

    def test_mode_formulaire_cle_absente_du_stderr(self):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib
        la_cle = "sk-ne-doit-pas-fuir-987"
        capture = {}

        def appliquer_capture(choix):
            capture["choix"] = choix
            return (True, "ok")

        serveur = object()
        f_err = StringIO()
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.formulaire.demarrer",
                        side_effect=lambda s, a, **k: (capture.setdefault("appliquer", a), ("http://127.0.0.1:1/?t=x", serveur))[1]), \
             mock.patch("amorcer.formulaire.attendre", return_value=(True, "ok")), \
             mock.patch("amorcer.formulaire.arreter"), \
             mock.patch("webbrowser.open", side_effect=Exception("non")):
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(f_err):
                code = main_func(['amorcer.py', '--sans-lancement'])
        self.assertEqual(code, 0, f_err.getvalue())
        # L'appeler avec une clé : elle atteint appliquer_installation mais ne fuit pas.
        with mock.patch("amorcer.installer_modules", return_value=(True, "ok")) as mi, \
             mock.patch("amorcer.preparer_secrets", return_value=(True, None)) as mp:
            ok, m, c = amorcer.appliquer_installation(self.dest, capture["appliquer"]({"modules": ["noyau"], "moteur_url": "", "cle": la_cle}) and {"modules": ["noyau"], "moteur_url": "", "cle": la_cle})
        self.assertEqual(mp.call_args.kwargs.get("cle") or mp.call_args.args[2] if len(mp.call_args.args) > 2 else mp.call_args.kwargs.get("cle"), la_cle)
        self.assertNotIn(la_cle, f_err.getvalue())


class TestMainT24Correctifs(unittest.TestCase):
    """Correctifs de relecture T2.4 : Ctrl-C, codes de sortie réels, arrêt du serveur."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_t24c_")
        self.dest = Path(self.temp_dir) / "coffre"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_form_mode(self, attendre_result=None, attendre_side_effect=None,
                       install_ret=(True, "ok"), secrets_ret=(True, None)):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib
        serveur = object()
        f_err = StringIO()
        patches = [
            mock.patch("builtins.input", return_value=str(self.dest)),
            mock.patch("amorcer.verifier_prequis", return_value=(True, "")),
            mock.patch("amorcer.cloner_depot", return_value=(True, "cloné")),
            mock.patch("amorcer.installer_outils", return_value=(True, None)),
            mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)),
            mock.patch("amorcer.installer_modules", return_value=install_ret),
            mock.patch("amorcer.preparer_secrets", return_value=secrets_ret),
            mock.patch("amorcer.formulaire.demarrer",
                       side_effect=lambda s, a, **k: (setattr(self, "_appliquer_capture", a),
                                                 ("http://127.0.0.1:1/?t=x", serveur))[1]),
            mock.patch("amorcer.formulaire.attendre",
                       side_effect=attendre_side_effect, return_value=attendre_result),
            mock.patch("amorcer.formulaire.arreter"),
            mock.patch("webbrowser.open", side_effect=Exception("non")),
        ]
        mocks = [p.start() for p in patches]
        self._mock_arret = mocks[-2]
        try:
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(f_err):
                code = main_func(['amorcer.py'])
        finally:
            for p in patches:
                p.stop()
        return code, f_err.getvalue(), serveur

    def test_ctrl_c_pendant_attendre_exit_130_serveur_arrete(self):
        code, err, serveur = self._run_form_mode(
            attendre_side_effect=KeyboardInterrupt())
        self.assertEqual(code, 130)
        self._mock_arret.assert_called_once_with(serveur)

    def test_form_mode_echec_secrets_exit_8(self):
        # attendre rejoue l'appeler réellement : le code 8 vient d'appinqer_installation.
        code, err, _ = self._run_form_mode(
            attendre_side_effect=lambda *a: self._appliquer_capture(
                {"modules": ["noyau"], "moteur_url": "", "cle": ""}),
            secrets_ret=(False, "ko secrets"))
        self.assertEqual(code, 8, err)

    def test_form_mode_echec_installer_exit_10(self):
        code, err, _ = self._run_form_mode(
            attendre_side_effect=lambda *a: self._appliquer_capture(
                {"modules": ["noyau"], "moteur_url": "", "cle": ""}),
            install_ret=(False, "ko install"))
        self.assertEqual(code, 10, err)


class TestLancementAutoT25(unittest.TestCase):
    """T2.5 — lancement automatique d'OBSIA-UI après un succès complet."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_t25_")
        self.dest = Path(self.temp_dir) / "coffre"
        self.ui_code = self.dest / "PROJETS" / "OBSIA-UI" / "code"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _faux_lanceur(self, code_sortie=0):
        """Écrit le contenu d'un faux lancer.py (posé par le mock de clonage)."""
        self._lanceur_code = code_sortie
        return Path(self.temp_dir) / "lance"

    def _clone_avec_lanceur(self, url, destination, nom, dest_parent=None):
        destination.mkdir(parents=True, exist_ok=True)
        (destination / ".git").mkdir(exist_ok=True)
        if nom == "OBSIA-UI":
            marqueur = Path(self.temp_dir) / "lance"
            (destination / "lancer.py").write_text(
                "import sys\n"
                "print('LANCEUR stdout')\n"
                "open(%r, 'w').write('ok')\n"
                "sys.exit(%d)\n" % (str(marqueur), self._lanceur_code), encoding="utf-8")
        return (True, "cloné")

    def _run_main(self, argv_extra=(), lanceur=True, run_side_effect=None):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        if not hasattr(self, "_lanceur_code"):
            self._lanceur_code = 0
        if not lanceur:
            self._lanceur_code = None

        def clone_side(url, destination, nom, dest_parent=None):
            if not lanceur:
                destination.mkdir(parents=True, exist_ok=True)
                (destination / ".git").mkdir(exist_ok=True)
                return (True, "cloné")
            return self._clone_avec_lanceur(url, destination, nom, dest_parent)

        f_out = StringIO()
        err_path = Path(self.temp_dir) / "stderr.txt"
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", side_effect=clone_side), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.installer_modules", return_value=(True, "ok")), \
             mock.patch("amorcer.preparer_secrets", return_value=(True, None)):
            # stderr vers un vrai fichier : le lancement du lanceur y redirige
            # stdout via un descripteur (stdout=sys.stderr exige un fileno).
            with open(err_path, "w", encoding="utf-8") as f_err, \
                 contextlib.redirect_stdout(f_out), contextlib.redirect_stderr(f_err):
                code = main_func(['amorcer.py', str(self.dest), '--sans-formulaire'] + list(argv_extra))
        return code, f_out.getvalue(), err_path.read_text(encoding="utf-8")

    def test_lancement_apres_succes_code_propage(self):
        marqueur = self._faux_lanceur(code_sortie=3)
        code, out, err = self._run_main()
        self.assertEqual(code, 3)
        self.assertTrue(marqueur.exists(), "le lanceur n'a pas tourné")
        self.assertIn("LANCEUR stdout", err)          # stdout du lanceur -> stderr
        self.assertNotIn("LANCEUR stdout", out)        # stdout amorceur = JSON seul
        json.loads(out)

    def test_sans_lancement_ne_lance_rien(self):
        marqueur = self._faux_lanceur(code_sortie=3)
        code, out, err = self._run_main(argv_extra=('--sans-lancement',))
        self.assertEqual(code, 0)
        self.assertFalse(marqueur.exists())
        self.assertIn("lancer.py", err)

    def test_lanceur_absent_exit_11(self):
        code, out, err = self._run_main(lanceur=False)
        self.assertEqual(code, 11)
        self.assertIn("lancer.py", err)

    def test_ctrl_c_pendant_lanceur_exit_130(self):
        self._faux_lanceur()
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        self._lanceur_code = 0
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", side_effect=self._clone_avec_lanceur), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.installer_modules", return_value=(True, "ok")), \
             mock.patch("amorcer.preparer_secrets", return_value=(True, None)), \
             mock.patch("amorcer.subprocess.run", side_effect=KeyboardInterrupt()):
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(StringIO()):
                code = main_func(['amorcer.py', str(self.dest), '--sans-formulaire'])
        self.assertEqual(code, 130)

    def test_echec_install_ne_lance_pas(self):
        marqueur = self._faux_lanceur()
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib

        self._lanceur_code = 0
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", side_effect=self._clone_avec_lanceur), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.installer_modules", return_value=(False, "ko")), \
             mock.patch("amorcer.subprocess.run") as mock_run:
            with contextlib.redirect_stdout(StringIO()), contextlib.redirect_stderr(StringIO()):
                code = main_func(['amorcer.py', str(self.dest), '--sans-formulaire'])
        self.assertEqual(code, 10)
        mock_run.assert_not_called()
        self.assertFalse(marqueur.exists())


class TestAppairerT25(unittest.TestCase):
    """T2.5 — le lancement automatique passe --appairer ; jamais de token=. """

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="test_app_")
        self.dest = Path(self.temp_dir) / "coffre"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _clone(self, url, destination, nom, dest_parent=None):
        destination.mkdir(parents=True, exist_ok=True)
        (destination / ".git").mkdir(exist_ok=True)
        if nom == "OBSIA-UI":
            (destination / "lancer.py").write_text("import sys\nsys.exit(0)\n",
                                                   encoding="utf-8")
        return (True, "cloné")

    def _run(self, argv_extra=()):
        import amorcer
        from amorcer import main as main_func
        from io import StringIO
        import contextlib
        err_path = Path(self.temp_dir) / "stderr.txt"
        f_out = StringIO()
        with mock.patch("builtins.input", return_value=str(self.dest)), \
             mock.patch("amorcer.verifier_prequis", return_value=(True, "")), \
             mock.patch("amorcer.cloner_depot", side_effect=self._clone), \
             mock.patch("amorcer.installer_outils", return_value=(True, None)), \
             mock.patch("amorcer.sonder_machine", return_value=(True, "ok", SONDE_T24)), \
             mock.patch("amorcer.installer_modules", return_value=(True, "ok")), \
             mock.patch("amorcer.preparer_secrets", return_value=(True, None)), \
             mock.patch("amorcer.subprocess.run") as mock_run:
            mock_run.return_value = mock.Mock(returncode=0)
            with open(err_path, "w", encoding="utf-8") as f_err, \
                 contextlib.redirect_stdout(f_out), contextlib.redirect_stderr(f_err):
                code = main_func(['amorcer.py', str(self.dest), '--sans-formulaire'] + list(argv_extra))
        return code, f_out.getvalue(), err_path.read_text(encoding="utf-8"), mock_run

    def test_argv_du_lanceur_contient_appairer(self):
        code, out, err, mock_run = self._run()
        self.assertEqual(code, 0)
        args, kwargs = mock_run.call_args
        self.assertIn("--appairer", args[0])
        self.assertIn("lancer.py", args[0][1])

    def test_commande_affichee_avec_appairer_et_pas_de_token(self):
        code, out, err, _ = self._run(argv_extra=('--sans-lancement',))
        self.assertEqual(code, 0)
        self.assertIn("lancer.py --appairer", err)
        self.assertNotIn("token=", err)
        self.assertNotIn("token=", out)

    def test_message_avant_lancement_appairer(self):
        code, out, err, _ = self._run()
        self.assertIn("--appairer", err)
        self.assertNotIn("token=", err)
