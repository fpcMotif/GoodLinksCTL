# Installation

## Requirements

- macOS
- GoodLinks 3.2 or later in `/Applications/GoodLinks.app`
- API Server enabled in GoodLinks Settings > API
- Python 3.11 or later available as `python3`

GoodLinksCTL has no third-party runtime packages.

## Default install

From the repository root:

```sh
./install.sh
```

The default prefix is `~/.local`:

```text
~/.local/bin/goodlinksctl
~/.local/share/goodlinksctl/
~/.local/share/zsh/site-functions/_goodlinksctl
~/.local/share/bash-completion/completions/goodlinksctl
~/.local/share/fish/vendor_completions.d/goodlinksctl.fish
```

The installer verifies Python, stages a fresh package, refuses to overwrite an unmanaged library directory, installs all completion snapshots, and runs the installed binary's `version` command. It does not read or change Keychain.

If `~/.local/bin` is not already on `PATH`, add this to the appropriate shell startup file:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

Then open a new shell or source the file.

## First setup

In GoodLinks Settings > API:

1. enable API Server;
2. copy the token;
3. return to Terminal and run:

```sh
pbpaste | goodlinksctl setup --stdin
goodlinksctl doctor
```

Setup validates the token before storing it in macOS Keychain. Doctor checks the installed launcher and all local dependencies without changing library data.

See [Authentication](authentication.md) for one-shot and automation credentials.

## Shell completions

All three snapshots are installed by default.

The zsh, bash, and fish completions are context-aware. They complete the command
hierarchy, global and command-specific options, boolean values, sort orders,
content and output formats, main-list names, schema names, and shell names.
Once an action is selected, sibling actions are no longer offered. File
completion is enabled only for options such as `--save` that accept a path.

### zsh

The default path is `~/.local/share/zsh/site-functions`. Add it to `fpath` before `compinit` if the shell does not already discover it:

```zsh
fpath=("$HOME/.local/share/zsh/site-functions" $fpath)
autoload -Uz compinit && compinit
```

### bash

Load the snapshot directly if the local bash-completion installation does not scan `~/.local/share`:

```bash
source "$HOME/.local/share/bash-completion/completions/goodlinksctl"
```

### fish

Fish normally discovers `~/.local/share/fish/vendor_completions.d/goodlinksctl.fish`. To load it in the current shell:

```fish
source ~/.local/share/fish/vendor_completions.d/goodlinksctl.fish
```

Skip completion installation when needed:

```sh
./install.sh --no-completions
```

## Custom prefix

Use an explicit prefix:

```sh
./install.sh --prefix "$HOME/tools/goodlinksctl"
```

This produces `PREFIX/bin/goodlinksctl` and `PREFIX/share/goodlinksctl`. The launcher marker records the corresponding library path, so the install is relocatable as a pair.

The environment form is equivalent:

```sh
GOODLINKSCTL_PREFIX="$HOME/tools/goodlinksctl" ./install.sh
```

Use the same prefix when uninstalling. Doctor's completion-path check is intentionally aimed at the default `~/.local` layout.

Select a specific Python interpreter during installation:

```sh
PYTHON=/opt/homebrew/bin/python3 ./install.sh
```

The launcher itself uses `/usr/bin/env python3`, so the runtime `PATH` must still resolve a compatible Python.

## Run from the checkout

The thin launcher discovers the adjacent `src` tree:

```sh
./bin/goodlinksctl version
./bin/goodlinksctl help links list
```

The package module also works during development:

```sh
PYTHONPATH=src python3 -m goodlinksctl version
```

No source-tree command should be used as proof that the installed CLI works. Verify the resolved installation explicitly:

```sh
command -v goodlinksctl
goodlinksctl version
goodlinksctl doctor --json
```

## Update

Pull or check out the intended release, run the complete release gate, then reinstall:

```sh
make check
./install.sh
goodlinksctl version
goodlinksctl doctor --json
```

The installer replaces only a library directory containing GoodLinksCTL's managed marker. Existing Keychain credentials survive updates.

## Uninstall

Preview the exact file plan:

```sh
./uninstall.sh --dry-run
```

Remove the installed launcher, package, and completion files:

```sh
./uninstall.sh
```

The Keychain credential is preserved and can be reused after reinstalling.

Delete it only with the explicit purge flag:

```sh
./uninstall.sh --purge-credentials
```

For a custom prefix:

```sh
./uninstall.sh --prefix "$HOME/tools/goodlinksctl"
```

The uninstaller removes only known paths. It leaves `PREFIX/share/goodlinksctl` intact if the managed marker is missing, and it removes completion parent directories only when they are empty.

You can delete only the credential while keeping the CLI with:

```sh
goodlinksctl auth delete --yes
```

## Troubleshooting

Run:

```sh
goodlinksctl doctor
```

Common fixes:

| Failure | Action |
| --- | --- |
| GoodLinks app missing | Install it in `/Applications`. |
| Python too old | Put Python 3.11 or later first on `PATH`. |
| API server unreachable | Open GoodLinks Settings > API and enable API Server. |
| Credential missing/rejected | Copy the current token and rerun `pbpaste \| goodlinksctl setup --stdin`. |
| CLI not found | Add `~/.local/bin` to `PATH` and open a new shell. |
| Completions warning | Rerun `./install.sh` and ensure the shell searches the documented path. |

Use `goodlinksctl doctor --json` when collecting diagnostics for an agent. It redacts the token.
