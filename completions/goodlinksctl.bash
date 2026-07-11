_goodlinksctl() {
  local cur prev command_name='' action_name='' skip_next=0 after_separator=0
  local path_key='' path_options='' values='' prefix='' help_parent='' help_action=''
  local -a positionals=()
  local index word
  COMPREPLY=()
  cur="${COMP_WORDS[COMP_CWORD]}"
  prev=''
  (( COMP_CWORD > 0 )) && prev="${COMP_WORDS[COMP_CWORD-1]}"

  for (( index=1; index<COMP_CWORD; index++ )); do
    word="${COMP_WORDS[index]}"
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
        --add-tag|--added-after|--added-at|--added-before|--api-url|--content|--created-after|--created-before|--format|--highlighted|--limit|--link-id|--max-items|--note|--offset|--output-format|--query|--read-after|--read-before|--remove-tag|--save|--search|--sort|--summary|--tag|--tagged|--timeout|--title|--url|--word-count-max|--word-count-min|-q) skip_next=1; continue ;;
        --*=*) continue ;;
        -*) continue ;;
      esac
    fi
    if [[ -z $command_name ]]; then
      command_name=$word
      continue
    fi
    case "$command_name" in
      links|lists|tags|highlights|auth)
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
    'links list') path_options='--search --tag --starred --read --tagged --highlighted --word-count-min --word-count-max --added-after --added-before --read-after --read-before --sort --limit --offset --all-pages --max-items' ;;
    'links search') path_options='--search --tag --starred --read --tagged --highlighted --word-count-min --word-count-max --added-after --added-before --read-after --read-before --sort --limit --offset --all-pages --max-items' ;;
    'links get') path_options='--url --stdin' ;;
    'links current') path_options='' ;;
    'links add') path_options='--stdin --stdin-jsonl --title --summary --tag --read --unread --starred --unstarred --added-at' ;;
    'links upsert') path_options='--stdin --stdin-jsonl --title --summary --tag --read --unread --starred --unstarred --added-at' ;;
    'links update') path_options='--stdin --stdin-jsonl --title --summary --read --unread --starred --unstarred --add-tag --remove-tag --tag --clear-tags' ;;
    'links delete') path_options='--stdin --yes --dry-run --allow-partial' ;;
    'links content') path_options='--format --auto-download --no-auto-download --save --force' ;;
    'lists list') path_options='' ;;
    'lists query') path_options='--search --tag --include-read --no-include-read --limit --offset --all-pages --max-items' ;;
    'tags list') path_options='' ;;
    'highlights list') path_options='-q --query --link-id --content --note --created-after --created-before --sort --limit --offset --all-pages --max-items' ;;
    'highlights search') path_options='-q --query --link-id --content --note --created-after --created-before --sort --limit --offset --all-pages --max-items' ;;
    'highlights update') path_options='--stdin --stdin-jsonl --note --clear-note' ;;
    'highlights export') path_options='--save --force' ;;
    'auth status') path_options='--verify' ;;
    'auth set') path_options='--stdin' ;;
    'auth delete') path_options='--yes' ;;
    'setup') path_options='--stdin' ;;
    'doctor') path_options='' ;;
    'completions') path_options='' ;;
    'schema') path_options='' ;;
    'help') path_options='' ;;
    'version') path_options='' ;;
  esac

  case "$prev" in
    --output-format) values='table plain json' ;;
    --sort)
      case "$path_key" in
        'links list'|'links search') values='newestSaved oldestSaved newestRead oldestRead shortest longest titleA titleZ' ;;
        'highlights list'|'highlights search') values='newest oldest linkID content note' ;;
      esac
      ;;
    --format) values='html plaintext markdown' ;;
    --starred|--read)
      case "$path_key" in
        'links list'|'links search') values='true false 1 0 yes no' ;;
      esac
      ;;
    --tagged|--highlighted) values='true false 1 0 yes no' ;;
    --save)
      COMPREPLY=( $(compgen -f -- "$cur") )
      return
      ;;
    --add-tag|--added-after|--added-at|--added-before|--api-url|--content|--created-after|--created-before|--format|--highlighted|--limit|--link-id|--max-items|--note|--offset|--output-format|--query|--read-after|--read-before|--remove-tag|--save|--search|--sort|--summary|--tag|--tagged|--timeout|--title|--url|--word-count-max|--word-count-min|-q) return ;;
  esac
  if [[ -n $values ]]; then
    COMPREPLY=( $(compgen -W "$values" -- "$cur") )
    return
  fi

  if [[ $cur == --*=* ]]; then
    prefix=${cur%%=*}=
    case "${path_key}:${cur%%=*}" in
      ':--output-format'|*':--output-format') values='table plain json' ;;
      'links list:--starred') values='true false 1 0 yes no' ;;
      'links list:--read') values='true false 1 0 yes no' ;;
      'links list:--tagged') values='true false 1 0 yes no' ;;
      'links list:--highlighted') values='true false 1 0 yes no' ;;
      'links list:--sort') values='newestSaved oldestSaved newestRead oldestRead shortest longest titleA titleZ' ;;
      'links search:--starred') values='true false 1 0 yes no' ;;
      'links search:--read') values='true false 1 0 yes no' ;;
      'links search:--tagged') values='true false 1 0 yes no' ;;
      'links search:--highlighted') values='true false 1 0 yes no' ;;
      'links search:--sort') values='newestSaved oldestSaved newestRead oldestRead shortest longest titleA titleZ' ;;
      'links content:--format') values='html plaintext markdown' ;;
      'highlights list:--sort') values='newest oldest linkID content note' ;;
      'highlights search:--sort') values='newest oldest linkID content note' ;;
    esac
    if [[ -n $values ]]; then
      cur=${cur#*=}
      COMPREPLY=( $(compgen -W "$values" -- "$cur") )
      for index in "${!COMPREPLY[@]}"; do
        COMPREPLY[index]="$prefix${COMPREPLY[index]}"
      done
      return
    fi
  fi

  if [[ $cur == -* ]]; then
    values='--api-url --timeout --output-format --json --no-color --token-stdin -h --help'
    [[ -z $command_name ]] && values+=' --version'
    [[ -n $path_options ]] && values+=" $path_options"
    COMPREPLY=( $(compgen -W "$values" -- "$cur") )
    return
  fi

  if [[ -z $command_name ]]; then
    COMPREPLY=( $(compgen -W 'links lists tags highlights auth setup doctor completions schema help version' -- "$cur") )
    return
  fi

  if [[ -z $action_name ]]; then
    case "$command_name" in
      links) values='list search get current add upsert update delete content' ;;
      lists) values='list query' ;;
      tags) values='list' ;;
      highlights) values='list search update export' ;;
      auth) values='status set delete' ;;
    esac
    if [[ -n $values ]]; then
      COMPREPLY=( $(compgen -W "$values" -- "$cur") )
      return
    fi
  fi

  case "$path_key" in
    'lists query')
      if (( ${#positionals[@]} == 0 )); then
        COMPREPLY=( $(compgen -W 'unread read starred untagged highlighted all' -- "$cur") )
      fi
      ;;
    'completions')
      if (( ${#positionals[@]} == 0 )); then
        COMPREPLY=( $(compgen -W 'zsh bash fish' -- "$cur") )
      fi
      ;;
    'schema')
      if (( ${#positionals[@]} == 0 )); then
        COMPREPLY=( $(compgen -W 'batch-result error highlight link all' -- "$cur") )
      fi
      ;;
    'help')
      if [[ -z $help_parent ]]; then
        values='links lists tags highlights auth setup doctor completions schema help version'
      elif [[ -z $help_action ]]; then
        case "$help_parent" in
      links) values='list search get current add upsert update delete content' ;;
      lists) values='list query' ;;
      tags) values='list' ;;
      highlights) values='list search update export' ;;
      auth) values='status set delete' ;;
        esac
      fi
      COMPREPLY=( $(compgen -W "$values" -- "$cur") )
      ;;
  esac
}
complete -F _goodlinksctl goodlinksctl
