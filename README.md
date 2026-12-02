# OBSIA All In One

**Status: T1.2 — starter: creates vault, clones OBSIA + OBSIA-UI, probes machine.**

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

A one-off form, for a single user, on localhost. You fill it in, you install,
and it is done — the form is meant to be thrown away after use.

On Windows, the subagents are refused: the installation completes without
them.

## How to trust this

This repository is published on GitHub, over TLS. Before running anything,
check the commit you cloned against the public history, and read the code:
it is short on purpose. The CI really installs on Linux and Windows (path
with spaces and accents).

## License

AGPL-3.0 — see [LICENSE](LICENSE).
