# OBSIA All In One

**Status: T2.5 — guided install: vault, clones, machine probe, web form to choose modules, install, secrets, then OBSIA-UI starts automatically.**

[Français](README.fr.md) | **English**

Clone, then one command. Nothing else is required to install: Python 3 and
git are all you need — no package manager, no service, nothing to keep
running.

## Install

**Linux** (macOS: not yet tested)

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

**No git?**

Download the ZIP (Code → Download ZIP on the GitHub page), extract it, and
double-click `amorcer.cmd`. The starter then tells you how to install git (git
is still required to clone OBSIA).

## What you get

After the probe, `amorcer.py` opens a one-off form on localhost (URL printed
on stderr, browser opened when possible): you tick the modules — and can give
an OpenAI-compatible engine address and an optional API key, stored encrypted
only — then the install runs and the server stops by itself. The form is meant
to be thrown away after use.

For CI and scripts, `python3 amorcer.py DEST --sans-formulaire` skips the form
and installs the probe's default modules (detected ones plus the essential
ones). Exit codes: 9 = form timeout (30 min), 10 = module install failed,
11 = OBSIA-UI launcher not found (the install itself is complete).

At the end of a successful install, OBSIA-UI starts in the foreground with
`--appairer`: the launcher prints the access URL (it carries a personal key —
never share it) to open in your browser. The amorçeur never reads, copies or
logs that URL. Its output goes to stderr; the amorçeur's exit code becomes the
launcher's. `--sans-lancement` skips that and only prints the command
(`lancer.py --appairer`).

On Windows, the subagents are refused: the installation completes without
them.

## Updating, uninstalling

Running `amorcer.cmd` again on an existing installation **updates it without
undoing anything**: what is already there is kept — the cloned repositories,
the tools (sops, age), and above all the age key and the interface token,
which are **never regenerated** (a lost key makes the secrets unreadable, a
lost token breaks the phone pairing). Only the code is replayed.

Uninstalling is **deleting the folder** you chose at install time: the vault
stays as it is, nothing else is touched. The tools (sops, age) live in your
account's tools folder, the age key and encrypted secrets in your
configuration folder — deleting those too is up to you, once you are sure
you never want to decrypt those secrets again.

## How to trust this

This repository is published on GitHub, over TLS. Before running anything,
check the commit you cloned against the public history, and read the code:
it is short on purpose. The CI really installs on Linux and Windows (path
with spaces and accents).

## License

AGPL-3.0 — see [LICENSE](LICENSE).
