# OBSIA All In One

**État : T1.2 — amorceur : crée le coffre, clone OBSIA + OBSIA-UI, sonde la machine.**

[English](README.md) | **Français**

Un clone, puis une commande. Rien d'autre n'est requis pour installer :
Python 3 et git suffisent — pas de gestionnaire de paquets, pas de service,
rien à laisser tourner.

## Installation

**Linux** (macOS : pas encore testé)

```bash
git clone https://github.com/kevines-ods/obsia-all-in-one.git
cd obsia-all-in-one
python3 amorcer.py
```

**Windows**

```powershell
git clone https://github.com/kevines-ods/obsia-all-in-one.git
cd obsia-all-in-one
py -3 amorcer.py
```

**Sans git ?**

Téléchargez le ZIP (bouton Code → Download ZIP sur la page GitHub),
extrayez-le, et double-cliquez sur `amorcer.cmd`. L'amorceur vous dit alors
comment installer git (git reste requis pour cloner OBSIA).

## Ce que vous obtenez

Un formulaire jetable, pour un utilisateur, sur localhost. Vous le remplissez,
vous installez, c'est fini — le formulaire est fait pour être jeté après
usage.

Sous Windows, les sous-agents sont refusés : l'installation se complète sans
eux.

## En quoi faire confiance

Ce dépôt est publié sur GitHub, en TLS. Avant d'exécuter quoi que ce soit,
vérifiez le commit cloné dans l'historique public, et lisez le code : il est
court à dessein. La CI installe réellement sur Linux et Windows (chemin avec
espaces et accents).

## Licence

AGPL-3.0 — voir [LICENSE](LICENSE).
