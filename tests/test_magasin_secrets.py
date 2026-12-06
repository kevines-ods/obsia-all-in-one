"""T1.4 — magasin de secrets : clé age, règles sops, secrets chiffrés, .env.

Les vrais sops et age-keygen (versions épinglées) sont installés une fois dans
un dossier temporaire ; tout se passe dans une configuration temporaire, jamais
dans celle de la machine. Les tests réseau sont sautés si le téléchargement
échoue (machine hors ligne).
"""

# Garde-fou : configuration et données de la machine redirigées (voir garde_environnement).
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import garde_environnement  # noqa: E402,F401
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import magasin_secrets
import outils

RACINE = Path(__file__).resolve().parent.parent


def _empreinte(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


class DossierConfigTests(unittest.TestCase):
    def test_linux_xdg(self):
        with mock.patch("magasin_secrets.sys.platform", "linux"), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/cfg"}):
            self.assertEqual(magasin_secrets.dossier_config(), Path("/tmp/cfg"))

    def test_linux_defaut(self):
        with mock.patch("magasin_secrets.sys.platform", "linux"), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": ""}), \
             mock.patch("pathlib.Path.home", return_value=Path("/home/u")):
            self.assertEqual(magasin_secrets.dossier_config(), Path("/home/u/.config"))

    def test_windows(self):
        with mock.patch("magasin_secrets.sys.platform", "win32"), \
             mock.patch.dict(os.environ, {"APPDATA": "C:/Users/u/AppData/Roaming"}):
            self.assertEqual(magasin_secrets.dossier_config(), Path("C:/Users/u/AppData/Roaming"))


class EnvTests(unittest.TestCase):
    def test_env_sans_secret_et_jamais_ecrase(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)
            self.assertEqual(magasin_secrets.ecrire_env(cfg, Path("/coffre d'essai é")), "cree")
            env = cfg / "obsia" / "obsia-ui.env"
            noms = [l.split("=", 1)[0] for l in env.read_text(encoding="utf-8").splitlines()
                    if l and not l.startswith("#")]
            self.assertTrue(noms)
            for nom in noms:
                for interdit in ("TOKEN", "KEY", "CLE", "SECRET"):
                    self.assertNotIn(interdit, nom.upper())
            import shlex
            valeurs = {}
            for ligne in env.read_text(encoding="utf-8").splitlines():
                if ligne and not ligne.startswith("#"):
                    nom, brut = ligne.split("=", 1)
                    valeurs[nom] = shlex.split(brut)[0]
            self.assertEqual(valeurs["OBSIA_VAULT_PATH"], str(Path("/coffre d'essai é")))
            self.assertEqual(valeurs["OBSIA_UI_HOST"], "127.0.0.1")
            self.assertEqual(valeurs["OBSIA_UI_PORT"], "8080")
            env.write_text("# réglage de la personne\n", encoding="utf-8")
            self.assertEqual(magasin_secrets.ecrire_env(cfg, Path("/coffre d'essai é")), "deja-present")
            self.assertEqual(env.read_text(encoding="utf-8"), "# réglage de la personne\n")


class PlacementTests(unittest.TestCase):
    def test_ne_remplace_jamais_une_cible_apparue(self):
        # Course : la cible apparaît entre la génération et le placement.
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "keys.txt").write_text("cle du premier amorcage", encoding="utf-8")
            (d / "nouvelle").write_text("cle du second", encoding="utf-8")
            with self.assertRaises(magasin_secrets.SecretsError):
                magasin_secrets._placer_sans_ecraser(d / "nouvelle", d / "keys.txt")
            self.assertEqual((d / "keys.txt").read_text(encoding="utf-8"), "cle du premier amorcage")

    def test_repli_sans_liens(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "t").write_bytes(b"chiffre")
            with mock.patch("magasin_secrets.os.link", side_effect=OSError("pas de liens")):
                magasin_secrets._placer_sans_ecraser(d / "t", d / "c")
            self.assertEqual((d / "c").read_bytes(), b"chiffre")
            self.assertFalse((d / "t").exists())
            (d / "t").write_bytes(b"autre")
            with mock.patch("magasin_secrets.os.link", side_effect=OSError("pas de liens")):
                with self.assertRaises(magasin_secrets.SecretsError):
                    magasin_secrets._placer_sans_ecraser(d / "t", d / "c")
            self.assertEqual((d / "c").read_bytes(), b"chiffre")


    def test_repli_ecriture_echouee_ne_laisse_pas_de_cible(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "t").write_bytes(b"chiffre")
            with mock.patch("magasin_secrets.os.link", side_effect=OSError("pas de liens")), \
                 mock.patch("magasin_secrets.Path.read_bytes", side_effect=OSError("disque plein")):
                with self.assertRaises(OSError):
                    magasin_secrets._placer_sans_ecraser(d / "t", d / "c")
            self.assertFalse((d / "c").exists())


class GardeFouTests(unittest.TestCase):
    def test_chaque_fichier_de_tests_importe_le_garde_fou(self):
        # Un test qui oublierait le garde-fou pourrait écrire dans la vraie configuration.
        dossier = Path(__file__).resolve().parent
        oublis = [f.name for f in dossier.glob("test_*.py")
                  if "import garde_environnement" not in f.read_text(encoding="utf-8")]
        self.assertEqual(oublis, [])


class ErreurSopsTests(unittest.TestCase):
    def test_erreur_ne_rapporte_que_la_derniere_ligne(self):
        stderr = "jeton=abcdef\nautre ligne\nerreur finale"
        self.assertEqual(magasin_secrets._derniere_ligne(stderr), "erreur finale")


class MagasinReelTests(unittest.TestCase):
    """Avec les vrais binaires épinglés, dans une configuration temporaire."""

    @classmethod
    def setUpClass(cls):
        cls._bin = Path(tempfile.mkdtemp())
        versions = json.loads((RACINE / "versions.json").read_text(encoding="utf-8"))
        try:
            plat = outils.plateforme()
            for nom in ("sops", "age"):
                outils.installer_outil(nom, versions[nom][plat], cls._bin)
        except (outils.OutilError, OSError) as e:
            shutil.rmtree(cls._bin, ignore_errors=True)
            raise unittest.SkipTest(f"outils indisponibles : {e}")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._bin, ignore_errors=True)

    def setUp(self):
        self.cfg = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def _preparer(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            resultat = magasin_secrets.preparer(self.cfg, self._bin, self.cfg / "coffre é")
        return resultat, out.getvalue() + err.getvalue()

    def _jeton(self) -> str:
        sops = self._bin / ("sops.exe" if sys.platform.startswith("win") else "sops")
        env = dict(os.environ, SOPS_AGE_KEY_FILE=str(self.cfg / "sops" / "age" / "keys.txt"))
        r = subprocess.run([str(sops), "decrypt", "--extract", '["OBSIA_UI_TOKEN"]',
                            str(self.cfg / "obsia" / "secrets.enc.yaml")],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, magasin_secrets._derniere_ligne(r.stderr))
        return r.stdout.strip()

    def test_creation_complete(self):
        resultat, sortie = self._preparer()
        for cle in ("cle_age", "regles", "secrets_commun", "secrets_service", "reglages"):
            self.assertEqual(resultat[cle], "cree", cle)
        self.assertEqual(resultat["cle_modele"], "absente")
        self.assertEqual(resultat["moteur"], "absente")
        cle = self.cfg / "sops" / "age" / "keys.txt"
        self.assertTrue(cle.is_file())
        if not sys.platform.startswith("win"):
            self.assertEqual(cle.stat().st_mode & 0o777, 0o600)
        self.assertTrue((self.cfg / "obsia" / ".sops.yaml").is_file())
        jeton = self._jeton()
        self.assertEqual(len(jeton), 43)
        self.assertNotIn(jeton, sortie)
        for nom in ("secrets.enc.yaml", "obsia-ui.secrets.enc.yaml"):
            self.assertNotIn(jeton, (self.cfg / "obsia" / nom).read_text(encoding="utf-8"))
        self.assertNotIn("AGE-SECRET-KEY", sortie)

    def test_service_porte_le_temoin(self):
        self._preparer()
        sops = self._bin / ("sops.exe" if sys.platform.startswith("win") else "sops")
        env = dict(os.environ, SOPS_AGE_KEY_FILE=str(self.cfg / "sops" / "age" / "keys.txt"))
        r = subprocess.run([str(sops), "decrypt", "--extract", '["OBSIA_FICHIER_DE_SERVICE"]',
                            str(self.cfg / "obsia" / "obsia-ui.secrets.enc.yaml")],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.stdout.strip(), "obsia-ui")

    def test_relance_ne_modifie_rien(self):
        self._preparer()
        fichiers = [self.cfg / "sops" / "age" / "keys.txt", self.cfg / "obsia" / ".sops.yaml",
                    self.cfg / "obsia" / "secrets.enc.yaml",
                    self.cfg / "obsia" / "obsia-ui.secrets.enc.yaml",
                    self.cfg / "obsia" / "obsia-ui.env"]
        avant = {f: (_empreinte(f), f.stat().st_mtime_ns) for f in fichiers}
        resultat, _ = self._preparer()
        for cle in ("cle_age", "regles", "secrets_commun", "secrets_service", "reglages"):
            self.assertEqual(resultat[cle], "deja-present", cle)
        self.assertEqual(resultat["cle_modele"], "ignoree-existant")
        self.assertEqual(resultat["moteur"], "ignoree-existant")
        self.assertEqual(avant, {f: (_empreinte(f), f.stat().st_mtime_ns) for f in fichiers})

    def test_cle_existante_gardee(self):
        cle = self.cfg / "sops" / "age" / "keys.txt"
        cle.parent.mkdir(parents=True)
        keygen = self._bin / ("age-keygen.exe" if sys.platform.startswith("win") else "age-keygen")
        subprocess.run([str(keygen), "-o", str(cle)], capture_output=True, check=True)
        avant = _empreinte(cle)
        resultat, _ = self._preparer()
        self.assertEqual(resultat["cle_age"], "deja-present")
        self.assertEqual(_empreinte(cle), avant)
        self.assertEqual(len(self._jeton()), 43)

    def test_aucun_temporaire_laisse(self):
        self._preparer()
        restes = [p.name for p in (self.cfg / "obsia").iterdir() if "partiel" in p.name]
        restes += [p.name for p in (self.cfg / "sops" / "age").iterdir() if "partiel" in p.name]
        self.assertEqual(restes, [])

    def _preparer_avec(self, moteur_url="", cle=""):
        return magasin_secrets.preparer(self.cfg, self._bin, self.cfg / "coffre",
                                        moteur_url=moteur_url, cle=cle)

    def _extraire(self, fichier, variable):
        sops = self._bin / ("sops.exe" if sys.platform.startswith("win") else "sops")
        env = dict(os.environ, SOPS_AGE_KEY_FILE=str(self.cfg / "sops" / "age" / "keys.txt"))
        r = subprocess.run([str(sops), "decrypt", "--extract",
                            json.dumps([variable]), str(self.cfg / "obsia" / fichier)],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, magasin_secrets._derniere_ligne(r.stderr))
        return r.stdout.strip()

    def test_cle_modele_et_moteur_ecrits_a_la_creation(self):
        la_cle = "sk-test-avec-\"guillemets\"-et-\\-backslash"
        resultat = self._preparer_avec("http://127.0.0.1:8090/v1", la_cle)
        self.assertEqual(resultat["cle_modele"], "ecrite")
        self.assertEqual(resultat["moteur"], "ecrite")
        # La valeur déchiffrée est exactement la clé (sérialisée par json.dumps
        # dans le YAML clair, lue telle quelle par sops).
        self.assertEqual(self._extraire("obsia-ui.secrets.enc.yaml",
                                        "OBSIA_UI_OPENAI_API_KEY"), la_cle)
        env = (self.cfg / "obsia" / "obsia-ui.env").read_text(encoding="utf-8")
        self.assertIn("OBSIA_UI_OPENAI_BASE_URL=http://127.0.0.1:8090/v1", env)
        self.assertNotIn(la_cle, env)
        self.assertNotIn(la_cle, (self.cfg / "obsia" / "obsia-ui.secrets.enc.yaml")
                         .read_text(encoding="utf-8"))

    def test_sans_cle_ni_moteur_absentes(self):
        resultat = self._preparer_avec()
        self.assertEqual(resultat["cle_modele"], "absente")
        self.assertEqual(resultat["moteur"], "absente")
        self.assertNotIn("OBSIA_UI_OPENAI_API_KEY",
                         (self.cfg / "obsia" / "obsia-ui.secrets.enc.yaml")
                         .read_text(encoding="utf-8"))
        env = (self.cfg / "obsia" / "obsia-ui.env").read_text(encoding="utf-8")
        self.assertNotIn("OBSIA_UI_OPENAI_BASE_URL", env)

    def test_fichiers_existants_non_modifies(self):
        self._preparer_avec("http://127.0.0.1:8090/v1", "sk-premiere-cle")
        service = self.cfg / "obsia" / "obsia-ui.secrets.enc.yaml"
        env = self.cfg / "obsia" / "obsia-ui.env"
        avant = (_empreinte(service), _empreinte(env))
        resultat = self._preparer_avec("http://autre:9999/v1", "sk-seconde-cle")
        self.assertEqual(resultat["cle_modele"], "ignoree-existant")
        self.assertEqual(resultat["moteur"], "ignoree-existant")
        self.assertEqual((_empreinte(service), _empreinte(env)), avant)
        # La première clé est toujours celle du fichier, pas la seconde.
        self.assertEqual(self._extraire("obsia-ui.secrets.enc.yaml",
                                        "OBSIA_UI_OPENAI_API_KEY"), "sk-premiere-cle")


if __name__ == "__main__":
    unittest.main()
