"""Tests pour le module ``outils``.

AUCUN réseau : ``urllib.request.urlopen`` est mocké et renvoie des octets
d'archive fabriqués dans le test.
"""
# Garde-fou : configuration et données de la machine redirigées (voir garde_environnement).
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import garde_environnement  # noqa: E402,F401
import hashlib
import io
import os
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import outils


def _mock_urlopen(data: bytes):
    """Fabrique un objet mocké jouant le rôle du contexte ``urlopen``.

    ``read`` renvoie la charge utile une fois puis ``b""``, comme un flux
    réseau : ``shutil.copyfileobj`` lit en boucle jusqu'à l'octet vide.
    """
    resp = mock.MagicMock()
    resp.read.side_effect = [data, b""]
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _make_tar_gz(members: dict) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, content in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    buf.seek(0)
    return buf.read()


def _make_zip(members: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in members.items():
            zf.writestr(name, content)
    buf.seek(0)
    return buf.read()


class PlateformeTests(unittest.TestCase):
    def test_linux_x64(self):
        with mock.patch("outils.sys.platform", "linux"), \
             mock.patch("outils.os.uname", return_value=mock.Mock(machine="x86_64"), create=True):
            self.assertEqual(outils.plateforme(), "linux-x64")

    def test_windows_x64(self):
        with mock.patch("outils.sys.platform", "win32"), \
             mock.patch.dict(os.environ, {"PROCESSOR_ARCHITECTURE": "AMD64"}):
            self.assertEqual(outils.plateforme(), "windows-x64")

    def test_non_supporte(self):
        with mock.patch("outils.sys.platform", "darwin"):
            with self.assertRaises(outils.OutilNonSupporte):
                outils.plateforme()


class DossierOutilsTests(unittest.TestCase):
    def test_linux_xdg(self):
        with mock.patch("outils.sys.platform", "linux"), \
             mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/tmp/xdg"}):
            self.assertEqual(outils.dossier_outils(), Path("/tmp/xdg/obsia/bin"))

    def test_linux_defaut(self):
        with mock.patch("outils.sys.platform", "linux"), \
             mock.patch.dict(os.environ, {"XDG_DATA_HOME": ""}), \
             mock.patch("pathlib.Path.home", return_value=Path("/home/user")):
            self.assertEqual(outils.dossier_outils(), Path("/home/user/.local/share/obsia/bin"))

    def test_windows(self):
        # On patche sys.platform (et non os.name) : os.name="nt" changerait aussi
        # le « flavor » de pathlib, impossible à instancier hors de Windows.
        with mock.patch("outils.sys.platform", "win32"), \
             mock.patch.dict(os.environ, {"LOCALAPPDATA": "C:/Users/x/AppData/Local"}):
            self.assertEqual(outils.dossier_outils(), Path("C:/Users/x/AppData/Local/obsia/bin"))

    def test_windows_fallback(self):
        with mock.patch("outils.sys.platform", "win32"), \
             mock.patch.dict(os.environ, {"LOCALAPPDATA": ""}), \
             mock.patch("pathlib.Path.home", return_value=Path("/home/user")):
            self.assertEqual(outils.dossier_outils(), Path("/home/user/AppData/Local/obsia/bin"))


class InstallerOutilTests(unittest.TestCase):
    def test_deja_present_ne_fait_rien(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "sops").write_bytes(b"fake")
            empreinte = hashlib.sha256(b"fake").hexdigest()
            entree = {
                "url": "http://example.com/sops",
                "sha256": empreinte,
                "type": "binaire",
                "fichiers": {"sops-v3.13.3.linux.amd64": "sops"},
                "empreintes": {"sops": empreinte},
            }
            with mock.patch("outils.urllib.request.urlopen") as m:
                result = outils.installer_outil("sops", entree, tmp)
            self.assertEqual(result, "deja-present")
            m.assert_not_called()

    def test_present_mais_different_est_reinstalle(self):
        # Un sops substitué ou d'une autre version n'est jamais gardé en silence.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "sops").write_bytes(b"substitue")
            bon = b"vrai sops"
            empreinte = hashlib.sha256(bon).hexdigest()
            entree = {
                "url": "http://example.com/sops",
                "sha256": empreinte,
                "type": "binaire",
                "fichiers": {"sops-v3.13.3.linux.amd64": "sops"},
                "empreintes": {"sops": empreinte},
            }
            with mock.patch("outils.urllib.request.urlopen", return_value=_mock_urlopen(bon)) as m:
                result = outils.installer_outil("sops", entree, tmp)
            self.assertEqual(result, "installe")
            self.assertEqual((tmp / "sops").read_bytes(), bon)

    def test_present_sans_empreinte_est_reinstalle(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "sops").write_bytes(b"quelconque")
            bon = b"vrai sops"
            entree = {
                "url": "http://example.com/sops",
                "sha256": hashlib.sha256(bon).hexdigest(),
                "type": "binaire",
                "fichiers": {"sops-v3.13.3.linux.amd64": "sops"},
            }
            with mock.patch("outils.urllib.request.urlopen", return_value=_mock_urlopen(bon)):
                self.assertEqual(outils.installer_outil("sops", entree, tmp), "installe")

    def test_membre_extrait_empreinte_fausse_refuse(self):
        # L'archive a la bonne empreinte, mais un fichier extrait diffère de celle épinglée.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            archive = _make_tar_gz({"age/age": b"age", "age/age-keygen": b"keygen"})
            entree = {
                "url": "http://example.com/age.tar.gz",
                "sha256": hashlib.sha256(archive).hexdigest(),
                "type": "tar.gz",
                "fichiers": {"age/age": "age", "age/age-keygen": "age-keygen"},
                "empreintes": {"age": hashlib.sha256(b"age").hexdigest(), "age-keygen": "0" * 64},
            }
            with mock.patch("outils.urllib.request.urlopen", return_value=_mock_urlopen(archive)):
                with self.assertRaises(outils.EmpreinteInvalide):
                    outils.installer_outil("age", entree, tmp)
            self.assertFalse((tmp / "age-keygen").exists())

    def test_versions_json_empreintes_de_toutes_les_cibles(self):
        import json
        v = json.loads((Path(__file__).resolve().parent.parent / "versions.json").read_text(encoding="utf-8"))
        for nom, outil in v.items():
            for plat, entree in outil.items():
                if plat == "version":
                    continue
                self.assertEqual(set(entree["empreintes"]), set(entree["fichiers"].values()), f"{nom}/{plat}")

    def test_empreinte_invalide_aucun_fichier(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            data = b"binary content"
            entree = {
                "url": "http://example.com/sops",
                "sha256": "0" * 64,  # faux
                "type": "binaire",
                "fichiers": {"sops-v3.13.3.linux.amd64": "sops"},
            }
            with mock.patch("outils.urllib.request.urlopen",
                            return_value=_mock_urlopen(data)):
                with self.assertRaises(outils.EmpreinteInvalide) as ctx:
                    outils.installer_outil("sops", entree, tmp)
            self.assertEqual(list(tmp.iterdir()), [])
            self.assertEqual(ctx.exception.attendu, "0" * 64)
            self.assertEqual(ctx.exception.obtenu, hashlib.sha256(data).hexdigest())

    def test_binaire_installe(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            data = b"binaire-sops"
            entree = {
                "url": "http://example.com/sops",
                "sha256": hashlib.sha256(data).hexdigest(),
                "type": "binaire",
                "fichiers": {"sops-v3.13.3.linux.amd64": "sops"},
            }
            with mock.patch("outils.urllib.request.urlopen",
                            return_value=_mock_urlopen(data)):
                result = outils.installer_outil("sops", entree, tmp)
            self.assertEqual(result, "installe")
            self.assertEqual((tmp / "sops").read_bytes(), data)
            self.assertEqual(list(tmp.iterdir()), [tmp / "sops"])

    def test_tar_gz_seuls_membres_listes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            members = {
                "age/age": b"age-binary",
                "age/age-keygen": b"age-keygen-binary",
                "age/EXTRA": b"non-extrait",
            }
            data = _make_tar_gz(members)
            entree = {
                "url": "http://example.com/age.tar.gz",
                "sha256": hashlib.sha256(data).hexdigest(),
                "type": "tar.gz",
                "fichiers": {"age/age": "age", "age/age-keygen": "age-keygen"},
            }
            with mock.patch("outils.urllib.request.urlopen",
                            return_value=_mock_urlopen(data)):
                result = outils.installer_outil("age", entree, tmp)
            self.assertEqual(result, "installe")
            self.assertEqual((tmp / "age").read_bytes(), b"age-binary")
            self.assertEqual((tmp / "age-keygen").read_bytes(), b"age-keygen-binary")
            self.assertFalse((tmp / "age" / "EXTRA").exists())
            leftovers = [p for p in tmp.iterdir() if p.name.startswith(".~")]
            self.assertEqual(leftovers, [])

    def test_zip_seuls_membres_listes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            members = {
                "age/age.exe": b"age-exe",
                "age/age-keygen.exe": b"age-keygen-exe",
                "age/EXTRA.exe": b"non-extrait",
            }
            data = _make_zip(members)
            entree = {
                "url": "http://example.com/age.zip",
                "sha256": hashlib.sha256(data).hexdigest(),
                "type": "zip",
                "fichiers": {"age/age.exe": "age.exe",
                             "age/age-keygen.exe": "age-keygen.exe"},
            }
            with mock.patch("outils.urllib.request.urlopen",
                            return_value=_mock_urlopen(data)):
                result = outils.installer_outil("age", entree, tmp)
            self.assertEqual(result, "installe")
            self.assertEqual((tmp / "age.exe").read_bytes(), b"age-exe")
            self.assertEqual((tmp / "age-keygen.exe").read_bytes(), b"age-keygen-exe")
            self.assertFalse((tmp / "age" / "EXTRA.exe").exists())

    def test_membre_parent_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            entree = {
                "url": "http://example.com/age.tar.gz",
                "sha256": "0" * 64,
                "type": "tar.gz",
                "fichiers": {"../evil": "age"},
            }
            with mock.patch("outils.urllib.request.urlopen") as m:
                with self.assertRaises(outils.MembreInvalide):
                    outils.installer_outil("age", entree, tmp)
            m.assert_not_called()
            self.assertEqual(list(tmp.iterdir()), [])

    def test_cible_absolue_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            entree = {
                "url": "http://example.com/age.tar.gz",
                "sha256": "0" * 64,
                "type": "tar.gz",
                "fichiers": {"age/age": "/etc/age"},
            }
            with mock.patch("outils.urllib.request.urlopen") as m:
                with self.assertRaises(outils.MembreInvalide):
                    outils.installer_outil("age", entree, tmp)
            m.assert_not_called()

    def test_membre_absent_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            data = _make_tar_gz({"age/age": b"age-binary"})
            entree = {
                "url": "http://example.com/age.tar.gz",
                "sha256": hashlib.sha256(data).hexdigest(),
                "type": "tar.gz",
                "fichiers": {"age/inexistant": "age"},
            }
            with mock.patch("outils.urllib.request.urlopen",
                            return_value=_mock_urlopen(data)):
                with self.assertRaises(outils.MembreInvalide):
                    outils.installer_outil("age", entree, tmp)
            self.assertEqual(list(tmp.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
