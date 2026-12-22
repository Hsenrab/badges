#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 2 || ! $1 =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ || ( $# -eq 2 && $2 != --apply ) ]]; then
  echo "Usage: bash scripts/setup-repo.sh OWNER/REPO [--apply]" >&2
  exit 1
fi

repo=$1
apply=${2:-}
api="repos/$repo"

change() {
  local description=$1 method=$2 endpoint=$3 body=${4:-}
  printf '%s: %s\n' "${apply:---dry-run}" "$description"
  if [[ $apply == --apply ]]; then
    if [[ -n $body ]]; then
      printf '%s' "$body" | gh api --method "$method" "$endpoint" --input - >/dev/null
    else
      gh api --method "$method" "$endpoint" >/dev/null
    fi
  fi
}

settings=$(gh api "$api" --jq '[.default_branch, .allow_merge_commit, .allow_squash_merge, .allow_rebase_merge, .delete_branch_on_merge, .allow_auto_merge, .private] | @tsv')
IFS=$'\t' read -r default_branch merge squash rebase delete_branch auto_merge private <<< "$settings"
if [[ $default_branch != main ]]; then
  echo "The default branch must be main (found $default_branch)." >&2
  exit 1
fi
if [[ $merge != true || $squash != false || $rebase != false || $delete_branch != true ]]; then
  change "Set merge commits only and delete merged branches" PATCH "$api" \
    '{"allow_merge_commit":true,"allow_squash_merge":false,"allow_rebase_merge":false,"delete_branch_on_merge":true}'
fi

rulesets=$(gh api "$api/rulesets?includes_parents=false&per_page=100" --paginate \
  --jq '.[] | select(.name == "main" or .name == "release-tags") | [.name, .id] | @tsv')

main_body='{"name":"main","target":"branch","enforcement":"active","bypass_actors":[],"conditions":{"ref_name":{"include":["~DEFAULT_BRANCH"],"exclude":[]}},"rules":[{"type":"deletion"},{"type":"non_fast_forward"},{"type":"pull_request","parameters":{"dismiss_stale_reviews_on_push":false,"require_code_owner_review":false,"require_last_push_approval":false,"required_approving_review_count":0,"required_review_thread_resolution":false}},{"type":"required_status_checks","parameters":{"required_status_checks":[{"context":"check"}],"strict_required_status_checks_policy":false}}]}'
tag_body='{"name":"release-tags","target":"tag","enforcement":"active","bypass_actors":[{"actor_type":"RepositoryRole","actor_id":5,"bypass_mode":"always"}],"conditions":{"ref_name":{"include":["refs/tags/v*"],"exclude":[]}},"rules":[{"type":"creation"},{"type":"update","parameters":{"update_allows_fetch_and_merge":false}},{"type":"deletion"}]}'

for name in main release-tags; do
  ids=''
  while IFS=$'\t' read -r rule_name rule_id; do
    [[ $rule_name == "$name" ]] || continue
    if [[ -n $ids ]]; then
      echo "More than one repository ruleset is named $name; resolve this before continuing." >&2
      exit 1
    fi
    ids=$rule_id
  done <<< "$rulesets"
  if [[ $name == main ]]; then
    body=$main_body
    predicate='
      .target == "branch" and .enforcement == "active" and .bypass_actors == [] and
      .conditions.ref_name.include == ["~DEFAULT_BRANCH"] and .conditions.ref_name.exclude == [] and
      ([.rules[].type] | sort) == ["deletion","non_fast_forward","pull_request","required_status_checks"] and
      ([.rules[] | select(.type == "pull_request") | .parameters |
        .required_approving_review_count == 0 and .dismiss_stale_reviews_on_push == false and
        .require_code_owner_review == false and .require_last_push_approval == false and
        .required_review_thread_resolution == false and
        (.require_extra_approval_for_unattributed_changes // false) == false and
        ((.required_reviewers // []) | length) == 0] == [true]) and
      ([.rules[] | select(.type == "required_status_checks") | .parameters |
        .strict_required_status_checks_policy == false and
        (.do_not_enforce_on_create // false) == false and
        (.required_status_checks | length == 1 and .[0].context == "check" and .[0].integration_id == null)] == [true])'
  else
    body=$tag_body
    predicate='
      .target == "tag" and .enforcement == "active" and
      ([.bypass_actors[] | [.actor_type, .actor_id, .bypass_mode]] == [["RepositoryRole",5,"always"]]) and
      .conditions.ref_name.include == ["refs/tags/v*"] and .conditions.ref_name.exclude == [] and
      ([.rules[].type] | sort) == ["creation","deletion","update"] and
      ([.rules[] | select(.type == "update") | (.parameters.update_allows_fetch_and_merge // false)] == [false])'
  fi
  if [[ -z $ids ]]; then
    change "Create $name ruleset" POST "$api/rulesets" "$body"
  else
    ruleset_ok=$(gh api "$api/rulesets/$ids" --jq "$predicate")
    if [[ $ruleset_ok != true ]]; then
      change "Update $name ruleset" PUT "$api/rulesets/$ids" "$body"
    fi
  fi
done

labels=$(gh api "$api/labels?per_page=100" --paginate --jq '.[].name')
for label in hold waiting-for-me check-with-me review-fixed from-review high; do
  found=false
  while IFS= read -r existing_label; do
    if [[ ${existing_label,,} == "$label" ]]; then
      found=true
      if [[ $existing_label != "$label" ]]; then
        change "Rename label $existing_label to $label" PATCH "$api/labels/$existing_label" "{\"new_name\":\"$label\"}"
      fi
      break
    fi
  done <<< "$labels"
  if [[ $found == false ]]; then
    change "Create label $label" POST "$api/labels" "{\"name\":\"$label\",\"color\":\"ededed\"}"
  fi
done

env_api="$api/environments/task-chain"
env_exists=$(gh api "$api/environments?per_page=100" --paginate \
  --jq '.environments[] | select((.name | ascii_downcase) == "task-chain") | true')
env_ok=false
custom_policies=false
if [[ $env_exists == true ]]; then
  env_settings=$(gh api "$env_api" --jq '[
    (.deployment_branch_policy.protected_branches == false and
    .deployment_branch_policy.custom_branch_policies == true and
    ([.protection_rules[]? | select((.type == "wait_timer" and .wait_timer != 0) or
      (.type == "required_reviewers" and (.reviewers | length) > 0))] | length == 0)),
    (.deployment_branch_policy.custom_branch_policies // false)] | @tsv')
  IFS=$'\t' read -r env_ok custom_policies <<< "$env_settings"
fi
if [[ $env_ok != true ]]; then
  change "Configure task-chain environment" PUT "$env_api" \
    '{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}'
  if [[ $env_exists == true && $apply == --apply ]]; then
    custom_policies=true
  fi
fi

policies=''
if [[ $custom_policies == true ]]; then
  policies=$(gh api "$env_api/deployment-branch-policies?per_page=100" --paginate \
    --jq '.branch_policies[] | [.id, .name, .type] | @tsv')
fi
main_policy=false
while IFS=$'\t' read -r id name type; do
  if [[ $name == main && $type == branch ]]; then
    main_policy=true
  fi
done <<< "$policies"
if [[ $main_policy == false ]]; then
  change "Allow main to use task-chain" POST "$env_api/deployment-branch-policies" '{"name":"main","type":"branch"}'
fi
while IFS=$'\t' read -r id name type; do
  [[ -z $id || ( $name == main && $type == branch ) ]] && continue
  change "Remove task-chain deployment policy $name ($type)" DELETE "$env_api/deployment-branch-policies/$id"
done <<< "$policies"

if [[ $auto_merge != true ]]; then
  change "Enable Allow auto-merge" PATCH "$api" '{"allow_auto_merge":true}'
fi

read_actions_policy_status() {
  local summaries ids id source detail details='[]' inherited=false
  summaries=$(gh api "$api/actions/policies?per_page=100&has_parents=true" --paginate --slurp |
    jq -ce '
      if length == 0 or any(.[]; (.policies | type) != "array") or
        any(.[].policies[]; ((.id | type) != "number" or .id < 1 or .id != (.id | floor) or
          (.enforcement != "active" and .enforcement != "disabled" and .enforcement != "evaluate") or
          (.source_type != "Repository" and .source_type != "Organization" and .source_type != "Enterprise")))
      then error("invalid policies") else [.[].policies[] | select(.enforcement == "active")] end') || return 1
  ids=$(jq -r '.[] | [.id, .source_type] | @tsv' <<< "$summaries") || return 1
  while IFS=$'\t' read -r id source; do
    [[ -n $id ]] || continue
    if [[ $source != Repository ]]; then
      inherited=true
      continue
    fi
    detail=$(gh api "$api/actions/policies/$id") || return 1
    details=$(jq -ce --argjson id "$id" --argjson policy "$detail" '
      if $policy.id != $id or $policy.source_type != "Repository" or $policy.enforcement != "active"
      then error("invalid policy") else . + [$policy] end' <<< "$details") || return 1
  done <<< "$ids"
  jq -r --argjson inherited "$inherited" '
    def pattern: contains("*") or contains("?") or contains("[") or contains("{") or startswith("!");
    def scope:
      if .source_type != "Repository" then "unknown"
      elif .conditions.workflow_path == null then "yes"
      else .conditions.workflow_path |
        if (.include | type) != "array" or (.exclude | type) != "array" then error("invalid workflow paths")
        elif any(.exclude[]; . == ".github/workflows/task-chain-1-review.yml") then "no"
        elif any(.exclude[]; pattern) then "unknown"
        elif (.include | length) == 0 or any(.include[]; . == "~ALL" or . == ".github/workflows/task-chain-1-review.yml") then "yes"
        elif any(.include[]; pattern) then "unknown"
        else "no" end
      end;
    if any(.[]; (.rules | type) != "array") then error("invalid policies") else
      [.[] | . as $policy | .rules[] | select(.type == "restrict_action_events") |
        if (.parameters.allowed_events | type) != "array" then error("invalid events") else
          {scope: ($policy | scope), allowed: (.parameters.allowed_events | index("pull_request_target") != null)}
        end] |
      if $inherited or any(.[]; .scope == "unknown") then "unknown"
      elif any(.[]; .scope == "yes" and (.allowed | not)) then "missing"
      elif any(.[]; .scope == "yes" and .allowed) then "ok"
      else "missing" end
    end' <<< "$details"
}

if [[ $private == true ]]; then
  echo "Actions policy check skipped: this repository is private."
elif [[ $private == false ]]; then
  # GitHub's public-repository default blocks pull_request_target without an event policy.
  if policy_status=$(read_actions_policy_status 2>/dev/null); then
    case $policy_status in
      ok) echo "Actions policy OK: pull_request_target allowed for task-chain-1-review.yml" ;;
      missing) echo "Warning: pull_request_target is not allowed for task-chain-1-review.yml; check Settings > Actions > Policies." ;;
      *) echo "Warning: cannot confirm the Actions policy for task-chain-1-review.yml; check Settings > Actions > Policies." ;;
    esac
  else
    echo "Warning: GitHub's API could not read the Actions policy; check Settings > Actions > Policies."
  fi
else
  echo "Warning: repository visibility is unknown; check the Actions policy in Settings > Actions > Policies."
fi

cat <<EOF

Manual steps:
1. GitHub > Settings > Developer settings > Personal access tokens > Fine-grained tokens:
   add $repo to the "copilot task chain" token.
2. Run: gh secret set COPILOT_ASSIGN_TOKEN --env task-chain --repo $repo
   Paste the token when asked. Never store it as a repository or Agents secret.
3. Public repositories only: Settings > Actions > Policies: allow pull_request_target
   for .github/workflows/task-chain-1-review.yml.
4. Settings > Copilot > Cloud agent: turn off Require approval for workflow runs.
EOF
