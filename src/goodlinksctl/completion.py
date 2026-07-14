"""Dependency-free shell completions for the public GoodLinksCTL command tree.

The three generators share one option/value contract so their behavior cannot
quietly drift apart.  The snapshots under ``completions/`` are generated from
this module and checked byte-for-byte by the release gate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True, slots=True)
class CompletionOption:
    """A public option and the information shells need to complete it."""

    flags: tuple[str, ...]
    description: str
    value_name: str | None = None
    values: tuple[str, ...] = ()
    file_value: bool = False
    repeatable: bool = False


BOOLEAN_VALUES = ("true", "false", "1", "0", "yes", "no")
OUTPUT_FORMATS = ("table", "plain", "json")
LINK_SORTS = (
    "newestSaved",
    "oldestSaved",
    "newestRead",
    "oldestRead",
    "shortest",
    "longest",
    "titleA",
    "titleZ",
)
HIGHLIGHT_SORTS = ("newest", "oldest", "linkID", "content", "note")
CONTENT_FORMATS = ("html", "plaintext", "markdown")
LIST_NAMES = ("unread", "read", "starred", "untagged", "highlighted", "all")
SCHEMA_NAMES = ("batch-result", "error", "highlight", "link", "all")
SHELL_NAMES = ("zsh", "bash", "fish")


TOP_LEVEL = [
    "links",
    "lists",
    "tags",
    "highlights",
    "auth",
    "setup",
    "doctor",
    "completions",
    "schema",
    "help",
    "version",
]

SUBCOMMANDS = {
    "links": [
        "list",
        "search",
        "get",
        "current",
        "add",
        "upsert",
        "update",
        "delete",
        "content",
    ],
    "lists": ["list", "query"],
    "tags": ["list"],
    "highlights": ["list", "search", "update", "export"],
    "auth": ["status", "set", "delete"],
}

COMMAND_DESCRIPTIONS = {
    "links": "Read and mutate links",
    "lists": "List visible lists and query main lists",
    "tags": "List tags",
    "highlights": "Search, update, and export highlights",
    "auth": "Manage the Keychain credential",
    "setup": "Validate and store a token securely",
    "doctor": "Check the app, server, auth, and installation",
    "completions": "Generate shell completions",
    "schema": "Print JSON Schemas",
    "help": "Show command help",
    "version": "Print the CLI version",
}

ACTION_DESCRIPTIONS = {
    ("links", "list"): "List and search links",
    ("links", "search"): "Alias for links list",
    ("links", "get"): "Get links by ID or URL",
    ("links", "current"): "Get the selected GoodLinks link",
    ("links", "add"): "Add or upsert links",
    ("links", "upsert"): "Alias for links add",
    ("links", "update"): "Update links",
    ("links", "delete"): "Safely bulk-delete links",
    ("links", "content"): "Export article content",
    ("lists", "list"): "List visible GoodLinks lists",
    ("lists", "query"): "Query an official main list",
    ("tags", "list"): "List attached tags",
    ("highlights", "list"): "List and search highlights",
    ("highlights", "search"): "Alias for highlights list",
    ("highlights", "update"): "Update highlight notes",
    ("highlights", "export"): "Export highlights as Markdown",
    ("auth", "status"): "Inspect credential status",
    ("auth", "set"): "Validate and store a token",
    ("auth", "delete"): "Delete the Keychain token",
}


def option(
    *flags: str,
    description: str,
    value_name: str | None = None,
    values: tuple[str, ...] = (),
    file_value: bool = False,
    repeatable: bool = False,
) -> CompletionOption:
    return CompletionOption(
        flags,
        description,
        value_name=value_name,
        values=values,
        file_value=file_value,
        repeatable=repeatable,
    )


GLOBAL_OPTIONS = (
    option("--api-url", description="GoodLinks API base URL", value_name="URL"),
    option("--timeout", description="HTTP timeout", value_name="SECONDS"),
    option(
        "--output-format",
        description="Select human or JSON output",
        value_name="FORMAT",
        values=OUTPUT_FORMATS,
    ),
    option("--json", description="Emit canonical JSON"),
    option("--no-color", description="Disable ANSI color"),
    option("--token-stdin", description="Read a one-shot token from stdin"),
    option("-h", "--help", description="Show command help"),
)

ROOT_ONLY_OPTIONS = (option("--version", description="Print the GoodLinksCTL version"),)

PAGINATION_OPTIONS = (
    option("--limit", description="Items per API page", value_name="COUNT"),
    option("--offset", description="Items to skip", value_name="COUNT"),
    option("--all-pages", description="Fetch every API page"),
    option(
        "--max-items",
        description="Cap an all-pages result (default 100000)",
        value_name="COUNT",
    ),
)

LINK_FILTER_OPTIONS = (
    option("--search", description="Search link text", value_name="TEXT"),
    option(
        "--tag",
        description="Filter by tag using OR semantics",
        value_name="TAG",
        repeatable=True,
    ),
    option(
        "--starred",
        description="Filter starred state",
        value_name="BOOL",
        values=BOOLEAN_VALUES,
    ),
    option(
        "--read",
        description="Filter read state",
        value_name="BOOL",
        values=BOOLEAN_VALUES,
    ),
    option(
        "--tagged",
        description="Filter whether links have tags",
        value_name="BOOL",
        values=BOOLEAN_VALUES,
    ),
    option(
        "--highlighted",
        description="Filter whether links have highlights",
        value_name="BOOL",
        values=BOOLEAN_VALUES,
    ),
    option("--word-count-min", description="Minimum word count", value_name="COUNT"),
    option("--word-count-max", description="Maximum word count", value_name="COUNT"),
    option("--added-after", description="Added after timestamp", value_name="TIME"),
    option("--added-before", description="Added before timestamp", value_name="TIME"),
    option("--read-after", description="Read after timestamp", value_name="TIME"),
    option("--read-before", description="Read before timestamp", value_name="TIME"),
    option(
        "--sort",
        description="Official link sort order",
        value_name="ORDER",
        values=LINK_SORTS,
    ),
) + PAGINATION_OPTIONS

ADD_FIELD_OPTIONS = (
    option("--title", description="Set the title", value_name="TEXT"),
    option("--summary", description="Set the summary", value_name="TEXT"),
    option(
        "--tag",
        description="Set a tag",
        value_name="TAG",
        repeatable=True,
    ),
    option("--read", description="Mark the link read"),
    option("--unread", description="Mark the link unread"),
    option("--starred", description="Star the link"),
    option("--unstarred", description="Do not star the link"),
    option("--added-at", description="Set the added timestamp", value_name="TIME"),
)

UPDATE_FIELD_OPTIONS = (
    option("--title", description="Replace the title", value_name="TEXT"),
    option("--summary", description="Replace the summary", value_name="TEXT"),
    option("--read", description="Mark links read"),
    option("--unread", description="Mark links unread"),
    option("--starred", description="Star links"),
    option("--unstarred", description="Unstar links"),
    option(
        "--add-tag",
        description="Add a tag",
        value_name="TAG",
        repeatable=True,
    ),
    option(
        "--remove-tag",
        description="Remove a tag",
        value_name="TAG",
        repeatable=True,
    ),
    option(
        "--tag",
        description="Replace the full tag array",
        value_name="TAG",
        repeatable=True,
    ),
    option("--clear-tags", description="Replace tags with an empty array"),
)

SAVE_OPTIONS = (
    option(
        "--save",
        description="Write output to a file",
        value_name="PATH",
        file_value=True,
    ),
    option("--force", description="Overwrite the save path"),
)

HIGHLIGHT_FILTER_OPTIONS = (
    option("-q", "--query", description="Search content and notes", value_name="TEXT"),
    option("--link-id", description="Filter by parent link ID", value_name="ID"),
    option("--content", description="Filter highlight content", value_name="TEXT"),
    option("--note", description="Filter highlight notes", value_name="TEXT"),
    option("--created-after", description="Created after timestamp", value_name="TIME"),
    option(
        "--created-before", description="Created before timestamp", value_name="TIME"
    ),
    option(
        "--sort",
        description="Official highlight sort order",
        value_name="ORDER",
        values=HIGHLIGHT_SORTS,
    ),
) + PAGINATION_OPTIONS

HIGHLIGHT_UPDATE_OPTIONS = (
    option("--stdin", description="Read highlight IDs from stdin"),
    option("--stdin-jsonl", description="Read highlight updates as JSONL"),
    option("--note", description="Replace the note", value_name="TEXT"),
    option("--clear-note", description="Clear the note"),
)

OPTIONS_BY_PATH: dict[tuple[str, ...], tuple[CompletionOption, ...]] = {
    ("links", "list"): LINK_FILTER_OPTIONS,
    ("links", "search"): LINK_FILTER_OPTIONS,
    ("links", "get"): (
        option(
            "--url",
            description="Get an exact saved URL",
            value_name="URL",
            repeatable=True,
        ),
        option("--stdin", description="Read link IDs from stdin"),
    ),
    ("links", "current"): (),
    ("links", "add"): (
        option("--stdin", description="Read URLs from stdin"),
        option("--stdin-jsonl", description="Read add objects as JSONL"),
    )
    + ADD_FIELD_OPTIONS,
    ("links", "upsert"): (
        option("--stdin", description="Read URLs from stdin"),
        option("--stdin-jsonl", description="Read add objects as JSONL"),
    )
    + ADD_FIELD_OPTIONS,
    ("links", "update"): (
        option("--stdin", description="Read link IDs from stdin"),
        option("--stdin-jsonl", description="Read updates as JSONL"),
    )
    + UPDATE_FIELD_OPTIONS,
    ("links", "delete"): (
        option("--stdin", description="Read link IDs from stdin"),
        option("--yes", description="Confirm moving links to trash"),
        option("--dry-run", description="Print the preflight plan only"),
        option(
            "--allow-partial", description="Delete IDs that pass a partial preflight"
        ),
    ),
    ("links", "content"): (
        option(
            "--format",
            description="Article content format",
            value_name="FORMAT",
            values=CONTENT_FORMATS,
        ),
        option("--auto-download", description="Allow downloading uncached content"),
        option("--no-auto-download", description="Do not download uncached content"),
    )
    + SAVE_OPTIONS,
    ("lists", "list"): (),
    ("lists", "query"): (
        option("--search", description="Search link text", value_name="TEXT"),
        option(
            "--tag",
            description="Filter by tag using OR semantics",
            value_name="TAG",
            repeatable=True,
        ),
        option("--include-read", description="Include read links"),
        option("--no-include-read", description="Do not include read links"),
    )
    + PAGINATION_OPTIONS,
    ("tags", "list"): (),
    ("highlights", "list"): HIGHLIGHT_FILTER_OPTIONS,
    ("highlights", "search"): HIGHLIGHT_FILTER_OPTIONS,
    ("highlights", "update"): HIGHLIGHT_UPDATE_OPTIONS,
    ("highlights", "export"): SAVE_OPTIONS,
    ("auth", "status"): (
        option("--verify", description="Verify authenticated API access"),
    ),
    ("auth", "set"): (option("--stdin", description="Read the token from stdin"),),
    ("auth", "delete"): (
        option("--yes", description="Confirm Keychain token deletion"),
    ),
    ("setup",): (option("--stdin", description="Read the token from stdin"),),
    ("doctor",): (),
    ("completions",): (),
    ("schema",): (),
    ("help",): (),
    ("version",): (),
}


POSITIONAL_VALUES: dict[tuple[str, ...], tuple[str, ...]] = {
    ("lists", "query"): LIST_NAMES,
    ("completions",): SHELL_NAMES,
    ("schema",): SCHEMA_NAMES,
}


def _shell_single_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


def _zsh_option_spec(item: CompletionOption) -> list[str]:
    specs: list[str] = []
    for flag in item.flags:
        prefix = "*" if item.repeatable else ""
        spec = f"{prefix}{flag}[{item.description}]"
        if item.value_name:
            if item.file_value:
                spec += f":{item.value_name}:_files"
            elif item.values:
                spec += f":{item.value_name}:({' '.join(item.values)})"
            else:
                spec += f":{item.value_name}:"
        specs.append(spec)
    return specs


def _zsh_arguments(options: Iterable[CompletionOption]) -> str:
    specs = [
        spec
        for item in (*GLOBAL_OPTIONS, *tuple(options))
        for spec in _zsh_option_spec(item)
    ]
    return " \\\n      ".join(_shell_single_quote(spec) for spec in specs)


def _zsh_path_case(path: tuple[str, ...], options: tuple[CompletionOption, ...]) -> str:
    patterns = [" ".join(path)]
    option_specs = _zsh_arguments(options)
    positional: list[str] = []
    if path == ("links", "get"):
        positional.append("*:link ID:")
    elif path in {("links", "add"), ("links", "upsert")}:
        positional.append("3:URL:_urls")
    elif path in {("links", "update"), ("links", "delete")}:
        positional.append("*:link ID:")
    elif path == ("links", "content"):
        positional.append("3:link ID:")
    elif path == ("lists", "query"):
        positional.append(f"3:list:({' '.join(LIST_NAMES)})")
    elif path == ("highlights", "update"):
        positional.append("*:highlight ID:")
    elif path == ("highlights", "export"):
        positional.append("3:link ID:")
    elif path == ("completions",):
        positional.append(f"2:shell:({' '.join(SHELL_NAMES)})")
    elif path == ("schema",):
        positional.append(f"2:schema:({' '.join(SCHEMA_NAMES)})")
    elif path == ("help",):
        positional.append("*:command path:")

    command_positions = ["1:command:"]
    if len(path) == 2:
        command_positions.append("2:action:")
    all_specs = [*command_positions, *positional]
    trailing = "".join(f" \\\n      {_shell_single_quote(spec)}" for spec in all_specs)
    pattern = "|".join(_shell_single_quote(value) for value in patterns)
    return (
        f"    {pattern})\n"
        f"      _arguments -C -s -S \\\n      {option_specs}{trailing}\n"
        "      ;;"
    )


def zsh_completion() -> str:
    root_specs = _zsh_arguments((*ROOT_ONLY_OPTIONS,))
    command_values = "\n".join(
        f"    {_shell_single_quote(f'{name}:{COMMAND_DESCRIPTIONS[name]}')}"
        for name in TOP_LEVEL
    )
    action_arrays = "\n".join(
        "\n".join(
            [f"  local -a {parent}_actions=("]
            + [
                f"    {_shell_single_quote(f'{child}:{ACTION_DESCRIPTIONS[(parent, child)]}')}"
                for child in children
            ]
            + [")"]
        )
        for parent, children in SUBCOMMANDS.items()
    )
    action_cases = "\n".join(
        f"      {parent}) _describe 'action' {parent}_actions ;;"
        for parent in SUBCOMMANDS
    )
    path_cases = "\n".join(
        _zsh_path_case(path, options) for path, options in OPTIONS_BY_PATH.items()
    )
    value_options = sorted(
        {
            flag
            for item in (*GLOBAL_OPTIONS, *ROOT_ONLY_OPTIONS)
            for flag in item.flags
            if item.value_name
        }
    )
    value_option_pattern = "|".join(value_options)
    grouped_commands = " ".join(SUBCOMMANDS)
    return f"""#compdef goodlinksctl

_goodlinksctl() {{
  local context state line
  typeset -A opt_args
  local command_name='' action_name='' path_key='' word
  local index=2 skip_value=0 after_separator=0
  local -a commands=(
{command_values}
  )
{action_arrays}

  while (( index < CURRENT )); do
    word=$words[index]
    if (( skip_value )); then
      skip_value=0
      (( index++ ))
      continue
    fi
    if (( ! after_separator )); then
      case $word in
        --) after_separator=1; (( index++ )); continue ;;
        {value_option_pattern}) skip_value=1; (( index++ )); continue ;;
        --api-url=*|--timeout=*|--output-format=*) (( index++ )); continue ;;
        --json|--no-color|--token-stdin|-h|--help|--version) (( index++ )); continue ;;
        -*) (( index++ )); continue ;;
      esac
    fi
    if [[ -z $command_name ]]; then
      command_name=$word
    elif [[ -z $action_name && ' {grouped_commands} ' == *" $command_name "* ]]; then
      action_name=$word
    fi
    (( index++ ))
  done

  if [[ -z $command_name ]]; then
    _arguments -C -s -S \\
      {root_specs} \\
      '1:command:->command'
    [[ $state == command ]] && _describe 'command' commands
    return
  fi

  if [[ -z $action_name && ' {grouped_commands} ' == *" $command_name "* ]]; then
    _arguments -C -s -S \\
      {_zsh_arguments(())} \\
      '1:command:' '2:action:->action'
    if [[ $state == action ]]; then
      case $command_name in
{action_cases}
      esac
    fi
    return
  fi

  path_key=$command_name
  [[ -n $action_name ]] && path_key+=" $action_name"
  case "$path_key" in
{path_cases}
  esac
}}

_goodlinksctl "$@"
"""


def _bash_flags(options: Iterable[CompletionOption]) -> str:
    return " ".join(flag for item in options for flag in item.flags)


def _bash_path_option_cases() -> str:
    return "\n".join(
        f"    {_shell_single_quote(' '.join(path))}) path_options={_shell_single_quote(_bash_flags(options))} ;;"
        for path, options in OPTIONS_BY_PATH.items()
    )


def _bash_value_cases() -> str:
    cases: list[str] = []
    for path, options in OPTIONS_BY_PATH.items():
        for item in options:
            if not item.values:
                continue
            for flag in item.flags:
                key = f"{' '.join(path)}:{flag}"
                cases.append(
                    f"      {_shell_single_quote(key)}) values={_shell_single_quote(' '.join(item.values))} ;;"
                )
    return "\n".join(cases)


def _bash_action_cases() -> str:
    return "\n".join(
        f"      {parent}) values={_shell_single_quote(' '.join(children))} ;;"
        for parent, children in SUBCOMMANDS.items()
    )


def _bash_help_cases() -> str:
    return "\n".join(
        f"      {parent}) values={_shell_single_quote(' '.join(children))} ;;"
        for parent, children in SUBCOMMANDS.items()
    )


def bash_completion() -> str:
    global_flags = _bash_flags(GLOBAL_OPTIONS)
    root_flags = _bash_flags(ROOT_ONLY_OPTIONS)
    ambiguous_value_flags = {"--read", "--starred"}
    value_flags = sorted(
        {
            flag
            for options in [GLOBAL_OPTIONS, *OPTIONS_BY_PATH.values()]
            for item in options
            if item.value_name
            for flag in item.flags
            if flag not in ambiguous_value_flags
        }
    )
    value_flag_pattern = "|".join(value_flags)
    grouped_pattern = "|".join(SUBCOMMANDS)
    top_values = " ".join(TOP_LEVEL)
    return f"""_goodlinksctl() {{
  local cur prev command_name='' action_name='' skip_next=0 after_separator=0
  local path_key='' path_options='' values='' prefix='' help_parent='' help_action=''
  local -a positionals=()
  local index word
  COMPREPLY=()
  cur="${{COMP_WORDS[COMP_CWORD]}}"
  prev=''
  (( COMP_CWORD > 0 )) && prev="${{COMP_WORDS[COMP_CWORD-1]}}"

  for (( index=1; index<COMP_CWORD; index++ )); do
    word="${{COMP_WORDS[index]}}"
    if (( skip_next )); then
      skip_next=0
      continue
    fi
    if (( ! after_separator )); then
      case "$word" in
        --) after_separator=1; continue ;;
        --read|--starred)
          case "$command_name $action_name" in
            'links list'|'links search') skip_next=1 ;;
          esac
          continue
          ;;
        {value_flag_pattern}) skip_next=1; continue ;;
        --*=*) continue ;;
        -*) continue ;;
      esac
    fi
    if [[ -z $command_name ]]; then
      command_name=$word
      continue
    fi
    case "$command_name" in
      {grouped_pattern})
        if [[ -z $action_name ]]; then
          action_name=$word
          continue
        fi
        ;;
      help)
        if [[ -z $help_parent ]]; then
          help_parent=$word
        elif [[ -z $help_action ]]; then
          help_action=$word
        fi
        continue
        ;;
    esac
    positionals+=("$word")
  done

  path_key=$command_name
  [[ -n $action_name ]] && path_key+=" $action_name"
  case "$path_key" in
{_bash_path_option_cases()}
  esac

  case "$prev" in
    --output-format) values={_shell_single_quote(" ".join(OUTPUT_FORMATS))} ;;
    --sort)
      case "$path_key" in
        'links list'|'links search') values={_shell_single_quote(" ".join(LINK_SORTS))} ;;
        'highlights list'|'highlights search') values={_shell_single_quote(" ".join(HIGHLIGHT_SORTS))} ;;
      esac
      ;;
    --format) values={_shell_single_quote(" ".join(CONTENT_FORMATS))} ;;
    --starred|--read)
      case "$path_key" in
        'links list'|'links search') values={_shell_single_quote(" ".join(BOOLEAN_VALUES))} ;;
      esac
      ;;
    --tagged|--highlighted) values={_shell_single_quote(" ".join(BOOLEAN_VALUES))} ;;
    --save)
      COMPREPLY=( $(compgen -f -- "$cur") )
      return
      ;;
    {value_flag_pattern}) return ;;
  esac
  if [[ -n $values ]]; then
    COMPREPLY=( $(compgen -W "$values" -- "$cur") )
    return
  fi

  if [[ $cur == --*=* ]]; then
    prefix=${{cur%%=*}}=
    case "${{path_key}}:${{cur%%=*}}" in
      ':--output-format'|*':--output-format') values={_shell_single_quote(" ".join(OUTPUT_FORMATS))} ;;
{_bash_value_cases()}
    esac
    if [[ -n $values ]]; then
      cur=${{cur#*=}}
      COMPREPLY=( $(compgen -W "$values" -- "$cur") )
      for index in "${{!COMPREPLY[@]}}"; do
        COMPREPLY[index]="$prefix${{COMPREPLY[index]}}"
      done
      return
    fi
  fi

  if [[ $cur == -* ]]; then
    values={_shell_single_quote(global_flags)}
    [[ -z $command_name ]] && values+={_shell_single_quote(" " + root_flags)}
    [[ -n $path_options ]] && values+=" $path_options"
    COMPREPLY=( $(compgen -W "$values" -- "$cur") )
    return
  fi

  if [[ -z $command_name ]]; then
    COMPREPLY=( $(compgen -W {_shell_single_quote(top_values)} -- "$cur") )
    return
  fi

  if [[ -z $action_name ]]; then
    case "$command_name" in
{_bash_action_cases()}
    esac
    if [[ -n $values ]]; then
      COMPREPLY=( $(compgen -W "$values" -- "$cur") )
      return
    fi
  fi

  case "$path_key" in
    'lists query')
      if (( ${{#positionals[@]}} == 0 )); then
        COMPREPLY=( $(compgen -W {_shell_single_quote(" ".join(LIST_NAMES))} -- "$cur") )
      fi
      ;;
    'completions')
      if (( ${{#positionals[@]}} == 0 )); then
        COMPREPLY=( $(compgen -W {_shell_single_quote(" ".join(SHELL_NAMES))} -- "$cur") )
      fi
      ;;
    'schema')
      if (( ${{#positionals[@]}} == 0 )); then
        COMPREPLY=( $(compgen -W {_shell_single_quote(" ".join(SCHEMA_NAMES))} -- "$cur") )
      fi
      ;;
    'help')
      if [[ -z $help_parent ]]; then
        values={_shell_single_quote(top_values)}
      elif [[ -z $help_action ]]; then
        case "$help_parent" in
{_bash_help_cases()}
        esac
      fi
      COMPREPLY=( $(compgen -W "$values" -- "$cur") )
      ;;
  esac
}}
complete -F _goodlinksctl goodlinksctl
"""


def _fish_option(item: CompletionOption, condition: str | None = None) -> str:
    parts = ["complete", "-c", "goodlinksctl"]
    if condition:
        parts.extend(["-n", _shell_single_quote(condition)])
    for flag in item.flags:
        if flag.startswith("--"):
            parts.extend(["-l", flag[2:]])
        else:
            parts.extend(["-s", flag[1:]])
    if item.value_name:
        parts.append("-r")
    if item.file_value:
        parts.append("-F")
    if item.values:
        parts.extend(["-a", _shell_single_quote(" ".join(item.values))])
    parts.extend(["-d", _shell_single_quote(item.description)])
    return " ".join(parts)


def _fish_path_condition(paths: list[tuple[str, ...]]) -> str:
    path = paths[0]
    if len(path) == 1:
        return f"__fish_seen_subcommand_from {path[0]}"
    actions = " ".join(item[1] for item in paths)
    return (
        f"__fish_seen_subcommand_from {path[0]}; "
        f"and __fish_seen_subcommand_from {actions}"
    )


def _group_option_paths() -> list[
    tuple[list[tuple[str, ...]], tuple[CompletionOption, ...]]
]:
    groups: list[tuple[list[tuple[str, ...]], tuple[CompletionOption, ...]]] = []
    for path, options in OPTIONS_BY_PATH.items():
        match = next(
            (
                paths
                for paths, existing in groups
                if existing == options
                and paths[0][0] == path[0]
                and len(paths[0]) == len(path)
            ),
            None,
        )
        if match is None:
            groups.append(([path], options))
        else:
            match.append(path)
    return groups


def fish_completion() -> str:
    top_names = " ".join(TOP_LEVEL)
    lines = ["complete -c goodlinksctl -f"]
    lines.extend(_fish_option(item) for item in GLOBAL_OPTIONS)
    root_condition = f"not __fish_seen_subcommand_from {top_names}"
    lines.extend(_fish_option(item, root_condition) for item in ROOT_ONLY_OPTIONS)
    for command in TOP_LEVEL:
        lines.append(
            " ".join(
                [
                    "complete -c goodlinksctl -f",
                    "-n",
                    _shell_single_quote(root_condition),
                    "-a",
                    command,
                    "-d",
                    _shell_single_quote(COMMAND_DESCRIPTIONS[command]),
                ]
            )
        )
    for parent, children in SUBCOMMANDS.items():
        child_names = " ".join(children)
        condition = (
            f"__fish_seen_subcommand_from {parent}; "
            f"and not __fish_seen_subcommand_from {child_names}"
        )
        for child in children:
            lines.append(
                " ".join(
                    [
                        "complete -c goodlinksctl -f",
                        "-n",
                        _shell_single_quote(condition),
                        "-a",
                        child,
                        "-d",
                        _shell_single_quote(ACTION_DESCRIPTIONS[(parent, child)]),
                    ]
                )
            )
    for paths, options in _group_option_paths():
        condition = _fish_path_condition(paths)
        lines.extend(_fish_option(item, condition) for item in options)

    list_condition = (
        "__fish_seen_subcommand_from lists; and __fish_seen_subcommand_from query; "
        f"and not __fish_seen_subcommand_from {' '.join(LIST_NAMES)}"
    )
    lines.append(
        f"complete -c goodlinksctl -f -n {_shell_single_quote(list_condition)} "
        f"-a {_shell_single_quote(' '.join(LIST_NAMES))} -d 'Official main list'"
    )
    shell_condition = (
        "__fish_seen_subcommand_from completions; "
        f"and not __fish_seen_subcommand_from {' '.join(SHELL_NAMES)}"
    )
    lines.append(
        f"complete -c goodlinksctl -f -n {_shell_single_quote(shell_condition)} "
        f"-a {_shell_single_quote(' '.join(SHELL_NAMES))} -d 'Shell completion format'"
    )
    schema_condition = (
        "__fish_seen_subcommand_from schema; "
        f"and not __fish_seen_subcommand_from {' '.join(SCHEMA_NAMES)}"
    )
    lines.append(
        f"complete -c goodlinksctl -f -n {_shell_single_quote(schema_condition)} "
        f"-a {_shell_single_quote(' '.join(SCHEMA_NAMES))} -d 'Bundled JSON Schema'"
    )
    return "\n".join(lines) + "\n"


GENERATORS = {"bash": bash_completion, "fish": fish_completion, "zsh": zsh_completion}
