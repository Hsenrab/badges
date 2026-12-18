#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

ref=""
ref_given=0
defaults=()
while (($#)); do
  case "$1" in
    --vcs-ref|-r)
      [[ $# -ge 2 && "$ref_given" == 0 ]] || { echo "Expected one release tag" >&2; exit 1; }
      ref="$2"
      ref_given=1
      shift 2
      ;;
    --vcs-ref=*)
      [[ "$ref_given" == 0 ]] || { echo "Expected one release tag" >&2; exit 1; }
      ref="${1#*=}"
      ref_given=1
      shift
      ;;
    --defaults)
      defaults=(--defaults)
      shift
      ;;
    *)
      echo "Usage: bash scripts/update-from-starter.sh [--defaults] [--vcs-ref vX.Y.Z]" >&2
      exit 1
      ;;
  esac
done

release_pattern='^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'
if [[ "$ref_given" == 1 && ! "$ref" =~ $release_pattern ]]; then
  echo "Only release tags in vX.Y.Z form are allowed" >&2
  exit 1
fi

metadata="$(python -E -P -c '
import yaml
with open(".copier-answers.yml", encoding="utf-8") as f:
    answers = yaml.safe_load(f)
for key in ("_src_path", "_commit"):
    value = answers.get(key)
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value:
        raise SystemExit(f"Missing or invalid {key} in .copier-answers.yml")
    print(value)
')"
source="${metadata%%$'\n'*}"
current="${metadata#*$'\n'}"
case "$source" in
  gh:*) source="https://github.com/${source#gh:}.git" ;;
  gl:*) source="https://gitlab.com/${source#gl:}.git" ;;
  git+*) source="${source#git+}" ;;
esac

remote_tags="$(git ls-remote --tags --refs -- "$source")"
tags=()
while IFS=$'\t' read -r hash tag; do
  tag="${tag#refs/tags/}"
  [[ "$tag" =~ $release_pattern ]] && tags+=("$tag")
done <<< "$remote_tags"
if ((${#tags[@]} == 0)); then
  echo "No release tags in vX.Y.Z form found; update cancelled" >&2
  exit 1
fi
if [[ "$ref_given" == 0 ]]; then
  ref="$(printf '%s\n' "${tags[@]}" | LC_ALL=C sort -V | tail -n 1)"
elif [[ ! " ${tags[*]} " == *" $ref "* ]]; then
  echo "Release tag $ref not found; update cancelled" >&2
  exit 1
fi

printf 'Starter version: %s -> %s\n' "$current" "$ref"
{
  PYTHONSAFEPATH=1 python -m copier update "${defaults[@]}" --vcs-ref "refs/tags/$ref" .
  conflicts="$(git diff --name-only --diff-filter=U)"
  if [[ -n "$conflicts" ]]; then
    printf 'Unresolved conflicts:\n%s\n' "$conflicts" >&2
    exit 1
  fi
  exit 0
}
