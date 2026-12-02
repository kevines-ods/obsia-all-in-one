"""T1.2 — mineurs de la 3e relecture (N6, N7, N9)."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import amorcer


def _git(dossier: Path, *args) -> None:
    """Lancer une commande git dans un dépôt local (lève sur échec)."""
    result = subprocess.run(
        ["git", *args], cwd=str(dossier), capture_output=True, text=True,
        check=True,
    )
    return result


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


class TestClonerDepotParentCibleManquant(unittest.TestCase):
    """T1.2bis — cloner_depot : le parent de la cible (multi-niveaux) est créé avant os.replace.

    Le temporaire est cloné dans le coffre (dest_parent, qui existe) mais la cible finale
    <coffre>/PROJETS/OBSIA-UI/code a un parent PROJETS/OBSIA-UI qui n'existe pas.
    Sans le mkdir(parents=True) de cloner_depot, os.replace lève FileNotFoundError
    (rename(2) → ENOENT : parent manquant) et la fonction s'échoue.
    Avec le fix, cloner_depot crée le parent avant os.replace et réussit.
    """

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        # Un dépôt git local minimal (1 commit) pour servir d'URL au clonage
        self.depot_src = self.dossier / "src"
        self.depot_src.mkdir()
        (self.depot_src / "README.md").write_text("test", encoding="utf-8")
        _git(self.depot_src, "init", "-q")
        _git(self.depot_src, "-c", "user.name=test", "-c", "user.email=t@x",
             "add", "-A")
        _git(self.depot_src, "-c", "user.name=test", "-c", "user.email=t@x",
             "commit", "-q", "-m", "init")

    def tearDown(self):
        shutil.rmtree(self.dossier, ignore_errors=True)

    def test_parent_cible_manquant_est_cree(self):
        coffre = self.dossier / "coffre"
        coffre.mkdir()  # dest_parent (le coffre) existe déjà
        dest = coffre / "PROJETS" / "OBSIA-UI" / "code"
        # Le parent intermédiaire PROJETS/OBSIA-UI n'existe pas encore
        self.assertFalse((coffre / "PROJETS" / "OBSIA-UI").exists())
        ok, msg = amorcer.cloner_depot(str(self.depot_src), dest, "OBSIA-UI", coffre)
        self.assertTrue(ok, f"le clonage vers une cible multi-niveaux devrait réussir, msg={msg}")
        self.assertTrue((dest / ".git").exists())
        self.assertTrue((dest / "README.md").exists())


if __name__ == "__main__":
    unittest.main()
