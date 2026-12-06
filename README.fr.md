# OBSIA All In One

**État : T2.5 — installation guidée : coffre, clones, sonde, formulaire web de choix des modules, installation, secrets, puis OBSIA-UI démarre automatiquement.**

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

Après la sonde, `amorcer.py` ouvre un formulaire jetable sur localhost (URL
affichée sur stderr, navigateur ouvert si possible) : vous cochez les modules
— et pouvez donner une adresse de moteur compatible OpenAI et une clé d'API
facultative, conservée chiffrée seulement — puis l'installation se lance et le
serveur s'arrête de lui-même. Le formulaire est fait pour être jeté après
usage.

Pour la CI et les scripts, `python3 amorcer.py DEST --sans-formulaire` saute
le formulaire et installe les modules par défaut de la sonde (détectés plus
essentiels). Codes de sortie : 9 = délai du formulaire dépassé (30 min),
10 = échec de l'installation des modules, 11 = lanceur OBSIA-UI introuvable
(l'installation elle-même est terminée).

À la fin d'une installation réussie, OBSIA-UI démarre au premier plan avec
`--appairer` : le lanceur affiche l'adresse d'accès à ouvrir dans votre
navigateur (elle contient une clé personnelle — ne la partagez pas).
L'amorceur ne lit, ne recopie, ne journalise jamais cette adresse. Sa sortie
va sur stderr ; le code de sortie de l'amorceur devient celui du lanceur.
`--sans-lancement` saute ce lancement et n'affiche que la commande
(`lancer.py --appairer`).

Sous Windows, les sous-agents sont refusés : l'installation se complète sans
eux.

## Mettre à jour, désinstaller

Relancer `amorcer.cmd` sur une installation existante **la met à jour sans
rien défaire** : ce qui est déjà présent est conservé — les dépôts clonés,
les outils (sops, age), et surtout la clé age et le jeton de l'interface,
qui ne sont **jamais régénérés** (une clé perdue rend les secrets illisibles,
un jeton perdu casse l'appairage du téléphone). Seul le code est rejoué.

Désinstaller, c'est **supprimer le dossier** que vous avez choisi à
l'installation : le coffre reste ce qu'il est, rien d'autre n'est touché.
Les outils (sops, age) vivent dans le dossier des outils de votre compte, la
clé age et les secrets chiffrés dans votre dossier de configuration — les
supprimer aussi est à votre main, une fois sûr de ne plus vouloir déchiffrer
ces secrets-là.

## En quoi faire confiance

Ce dépôt est publié sur GitHub, en TLS. Avant d'exécuter quoi que ce soit,
vérifiez le commit cloné dans l'historique public, et lisez le code : il est
court à dessein. La CI installe réellement sur Linux et Windows (chemin avec
espaces et accents).

## Licence

AGPL-3.0 — voir [LICENSE](LICENSE).
