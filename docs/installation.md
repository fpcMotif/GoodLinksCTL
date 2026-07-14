# Installation

## Requirements

- macOS
- GoodLinks 3.2 or later in `/Applications/GoodLinks.app`
- API Server enabled in GoodLinks Settings > API
- Python 3.11 or later

GoodLinksCTL has no third-party runtime dependencies.

## Install from GitHub

The recommended installation uses [uv](https://docs.astral.sh/uv/):

```sh
uv tool install git+https://github.com/viticci/GoodLinksCTL.git
```

This installs `goodlinksctl` in uv's isolated tool environment. If the command
is not on `PATH`, run this once and open a new terminal:

```sh
uv tool update-shell
```

Confirm the installed command:

```sh
command -v goodlinksctl
goodlinksctl version
```

## First setup

In GoodLinks Settings > API:

1. Enable API Server.
2. Copy the token.
3. Return to Terminal and run:

```sh
pbpaste | goodlinksctl setup --stdin
goodlinksctl doctor
```

Setup validates the token before storing it in macOS Keychain. Doctor requires
GoodLinks 3.2 or later and checks the local dependencies without changing
library data.

See [Authentication](authentication.md) for one-shot and automation
credentials.

## Update or uninstall the GitHub installation

Update to the latest commit on the default branch:

```sh
uv tool upgrade goodlinksctl
goodlinksctl version
goodlinksctl doctor --json
```

Remove the CLI while preserving its macOS Keychain credential:

```sh
uv tool uninstall goodlinksctl
```

To remove the credential first:

```sh
goodlinksctl auth delete --yes
uv tool uninstall goodlinksctl
```

## Shell completions

The CLI generates zsh, bash, and fish completions from its current command
tree.

### zsh

```zsh
mkdir -p ~/.local/share/zsh/site-functions
goodlinksctl completions zsh > ~/.local/share/zsh/site-functions/_goodlinksctl
fpath=(~/.local/share/zsh/site-functions $fpath)
autoload -Uz compinit && compinit
```

Put the `fpath` line before `compinit` in `.zshrc` to keep it active in new
shells.

### bash

```bash
mkdir -p ~/.local/share/bash-completion/completions
goodlinksctl completions bash > ~/.local/share/bash-completion/completions/goodlinksctl
source ~/.local/share/bash-completion/completions/goodlinksctl
```

### fish

```fish
mkdir -p ~/.local/share/fish/vendor_completions.d
goodlinksctl completions fish > ~/.local/share/fish/vendor_completions.d/goodlinksctl.fish
```

Regenerate completions after an update so they match the installed CLI.

## Optional checkout installer

The repository also includes a standalone installer. Use it when you want an
inspectable `~/.local` layout, automatic installation of all three completion
snapshots, or a custom prefix:

```sh
git clone https://github.com/viticci/GoodLinksCTL.git
cd GoodLinksCTL
./install.sh
```

The default layout is:

```text
~/.local/bin/goodlinksctl
~/.local/share/goodlinksctl/
~/.local/share/zsh/site-functions/_goodlinksctl
~/.local/share/bash-completion/completions/goodlinksctl
~/.local/share/fish/vendor_completions.d/goodlinksctl.fish
```

The installer verifies Python, stages a fresh package, refuses to overwrite an
unmanaged library directory, installs the committed completion snapshots, and
runs the installed binary's version command. It never reads or changes the API
token.

If `~/.local/bin` is not on `PATH`, add this to the appropriate shell startup
file:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

Skip completion installation when needed:

```sh
./install.sh --no-completions
```

Use a custom prefix:

```sh
./install.sh --prefix "$HOME/tools/goodlinksctl"
```

The environment form is equivalent:

```sh
GOODLINKSCTL_PREFIX="$HOME/tools/goodlinksctl" ./install.sh
```

Select a specific Python interpreter during installation:

```sh
PYTHON=/opt/homebrew/bin/python3 ./install.sh
```

The launcher uses `/usr/bin/env python3`, so runtime `PATH` must still resolve a
compatible Python.

Update a checkout installation from the intended release or commit:

```sh
git pull --ff-only
make check
./install.sh
goodlinksctl version
goodlinksctl doctor --json
```

Preview and remove a checkout installation:

```sh
./uninstall.sh --dry-run
./uninstall.sh
```

The Keychain credential is preserved. Delete both installed files and that
credential only when intended:

```sh
./uninstall.sh --purge-credentials
```

Use the same `--prefix` value when uninstalling a custom-prefix installation.
The uninstaller removes only known managed paths.

## Run from a checkout

The thin launcher discovers the adjacent `src` tree:

```sh
./bin/goodlinksctl version
./bin/goodlinksctl help links list
```

The package module also works during development:

```sh
PYTHONPATH=src python3 -m goodlinksctl version
```

Verify the resolved installation separately before reporting that an install or
update succeeded:

```sh
command -v goodlinksctl
goodlinksctl version
goodlinksctl doctor --json
```

## Troubleshooting

Run:

```sh
goodlinksctl doctor
```

| Failure | Action |
| --- | --- |
| GoodLinks app missing or older than 3.2 | Install or update GoodLinks in `/Applications`. |
| Python too old | Put Python 3.11 or later first on `PATH`. |
| API server unreachable | Open GoodLinks Settings > API and enable API Server. |
| Credential missing or rejected | Copy the current token and rerun `pbpaste \| goodlinksctl setup --stdin`. |
| CLI not found after uv install | Run `uv tool update-shell` and open a new terminal. |
| Completions stale | Regenerate them with `goodlinksctl completions SHELL`. |

Use `goodlinksctl doctor --json` when collecting diagnostics. It redacts the
token.
