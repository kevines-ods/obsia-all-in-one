"""T1.2 — mineurs de la 3e relecture (N6, N7, N9)."""

import shutil
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
