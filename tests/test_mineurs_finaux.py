"""T1.2 — mineurs de la 3e relecture (N6, N7, N9) + T1.2ter messages qui guident."""

# Garde-fou : configuration et données de la machine redirigées (voir garde_environnement).
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import garde_environnement  # noqa: E402,F401
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import amorcer


class TestN6PrefixeErreur(unittest.TestCase):
    def test_succes_sans_prefixe(self):
        self.assertNotIn("ERREUR", amorcer.msg("prequis_ok"))
        self.assertNotIn("ERREUR", amorcer.msg("destination_ok"))

    def test_erreur_avec_prefixe(self):
        self.assertTrue(amorcer.msg("no_path").startswith("ERREUR / ERROR : "))


class TestN7MotifTemporaire(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dossier, ignore_errors=True)

    def test_motif_exact(self):
        self.assertTrue(amorcer.MOTIF_TEMPORAIRE.fullmatch(".OBSIA.partiel-1234"))
        self.assertTrue(amorcer.MOTIF_TEMPORAIRE.fullmatch(".code.partiel-42"))
        self.assertIsNone(amorcer.MOTIF_TEMPORAIRE.fullmatch(".partiel-ancien"))
        self.assertIsNone(amorcer.MOTIF_TEMPORAIRE.fullmatch(".notes.partiel-1"))

    def test_nettoyage_epargne_un_fichier_etranger(self):
        etranger = self.dossier / ".partiel-ancien"
        etranger.mkdir()
        temporaire = self.dossier / ".OBSIA.partiel-99"
        temporaire.mkdir()
        amorcer._nettoyer_temporaires(self.dossier)
        self.assertTrue(etranger.exists())
        self.assertFalse(temporaire.exists())


class TestN9PasDeCrochetDeTest(unittest.TestCase):
    def test_code_sans_variable_de_test(self):
        source = Path(amorcer.__file__).read_text(encoding="utf-8")
        self.assertNotIn("TEST_KEEP_WITNESS", source)


class TestT12terMessagesGuidage(unittest.TestCase):
    """T1.2ter — prérequis manquants : l'erreur est suivie, à la ligne, d'une aide."""

    @staticmethod
    def _run_manquant(cible):
        """Mock de subprocess.run : lève FileNotFoundError pour `cible`, sinon ok."""
        def run(args, *a, **kw):
            if args[0] == cible:
                raise FileNotFoundError(f"{args[0]}: command not found")
            return subprocess.CompletedProcess(args=args, returncode=0)
        return run

    def test_git_manquant_windows(self):
        with mock.patch("sys.platform", "win32"), \
                mock.patch("amorcer.subprocess.run",
                           side_effect=self._run_manquant("git")):
            ok, message = amorcer.verifier_prequis()
        self.assertFalse(ok)
        self.assertIn("winget install --id Git.Git", message)

    def test_git_manquant_linux(self):
        with mock.patch("sys.platform", "linux"), \
                mock.patch("amorcer.subprocess.run",
                           side_effect=self._run_manquant("git")):
            ok, message = amorcer.verifier_prequis()
        self.assertFalse(ok)
        self.assertIn("apt install git", message)
        self.assertNotIn("winget", message)

    def test_python_manquant_windows(self):
        with mock.patch("sys.platform", "win32"), \
                mock.patch("amorcer.subprocess.run",
                           side_effect=self._run_manquant(sys.executable)):
            ok, message = amorcer.verifier_prequis()
        self.assertFalse(ok)
        self.assertIn("winget install --id Python.Python.3.12", message)

    def test_python_manquant_linux(self):
        with mock.patch("sys.platform", "linux"), \
                mock.patch("amorcer.subprocess.run",
                           side_effect=self._run_manquant(sys.executable)):
            ok, message = amorcer.verifier_prequis()
        self.assertFalse(ok)
        self.assertIn("apt install python3", message)
        self.assertNotIn("winget", message)


if __name__ == "__main__":
    unittest.main()
