# Tests de l'amorceur.
#
# Garde-fou : aucun test ne doit toucher la configuration ni les données de la
# machine (clé age, secrets sops, outils). Tous les dossiers de l'utilisateur
# sont redirigés vers un dossier temporaire avant l'import des modules testés.
import atexit
import os
import shutil
import tempfile

_BAC = tempfile.mkdtemp(prefix="amorceur-tests-")
for _var, _sous in (("XDG_CONFIG_HOME", "config"), ("XDG_DATA_HOME", "data"),
                    ("APPDATA", "config"), ("LOCALAPPDATA", "data")):
    os.environ[_var] = os.path.join(_BAC, _sous)
atexit.register(shutil.rmtree, _BAC, ignore_errors=True)
