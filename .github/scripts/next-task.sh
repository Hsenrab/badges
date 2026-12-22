#!/usr/bin/env bash
set -euo pipefail

: "${GH_TOKEN:?COPILOT_ASSIGN_TOKEN is required}"
: "${GH_REPO:?GH_REPO is required}"
: "${ISSUE_NUMBER:?ISSUE_NUMBER is required}"
[[ "$ISSUE_NUMBER" =~ ^[1-9][0-9]*$ ]] || { echo "Invalid issue number"; exit 1; }
DRY_RUN="${DRY_RUN:-false}"
[[ "$DRY_RUN" == true || "$DRY_RUN" == false ]] || { echo "Invalid dry_run value"; exit 1; }
TASK_BASE_BRANCH="${TASK_BASE_BRANCH:-main}"
max_tasks="${COPILOT_MAX_TASKS:-5}"
[[ "$max_tasks" =~ ^[0-9]+$ && "$max_tasks" =~ [1-9] ]] || {
  echo "COPILOT_MAX_TASKS must be a whole number of at least 1" >&2
  exit 1
}
max_tasks="${max_tasks#"${max_tasks%%[!0]*}"}"
owner="${GH_REPO%%/*}"
repo="${GH_REPO#*/}"

# GraphQL variables are expanded by GitHub, not the shell.
# shellcheck disable=SC2016
issue=$(gh api graphql -f query='
  query IssueParent($owner: String!, $repo: String!, $number: Int!) {
    repository(owner: $owner, name: $repo) {
      issue(number: $number) {
        state stateReason issueType { name }
        parent { number repository { nameWithOwner } issueType { name } }
      }
    }
  }' -f owner="$owner" -f repo="$repo" -F number="$ISSUE_NUMBER")
issue=$(jq -e '.data.repository.issue // error("Issue not found")' <<<"$issue")
if [[ $(jq -r '.state + ":" + (.stateReason // "")' <<<"$issue") != CLOSED:COMPLETED ]]; then
  echo "Issue #$ISSUE_NUMBER is not closed as completed; stopping."
  exit 0
fi
if [[ $(jq -r '.issueType.name // empty' <<<"$issue") != Task ]]; then
  echo "Issue #$ISSUE_NUMBER is not a Task; stopping."
  exit 0
fi
parent=$(jq -r '.parent.number // empty' <<<"$issue")
if [[ -z "$parent" ]]; then
  echo "Issue #$ISSUE_NUMBER has no parent; stopping."
  exit 0
fi
parent_repository=$(jq -r '.parent.repository.nameWithOwner // empty' <<<"$issue")
if [[ "$parent_repository" != "$GH_REPO" ]]; then
  echo "Parent #$parent belongs to $parent_repository, not $GH_REPO; stopping."
  exit 0
fi
if [[ $(jq -r '.parent.issueType.name // empty' <<<"$issue") != Feature ]]; then
  echo "Parent #$parent is not a Feature; stopping."
  exit 0
fi

open_blockers=false
eligible() {
    local candidate=$1 kind=${2:-task} label_cursor='' label_args label_page labels blockers blocker_count
    while :; do
      label_args=(-f owner="$owner" -f repo="$repo" -F number="$candidate")
      [[ -z "$label_cursor" ]] || label_args+=(-f cursor="$label_cursor")
      # shellcheck disable=SC2016
      label_page=$(gh api graphql -f query='
        query LabelsPage($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
          repository(owner: $owner, name: $repo) {
            issue(number: $number) {
              labels(first: 100, after: $cursor) {
                nodes { name }
                pageInfo { hasNextPage endCursor }
              }
            }
          }
        }' "${label_args[@]}") || exit 1
      labels=$(jq -e '(.data.repository.issue.labels // error("Labels not found")) |
        if (.nodes | type) == "array" and (.pageInfo.hasNextPage | type) == "boolean"
        then . else error("Invalid labels") end' <<<"$label_page") || exit 1
      if jq -e --arg kind "$kind" 'any(.nodes[]; .name == "hold" or
        (if $kind == "feature" then .name == "check-with-me" else .name == "waiting-for-me" end))' <<<"$labels" >/dev/null; then
        return 1
      fi
      [[ $(jq -r '.pageInfo.hasNextPage' <<<"$labels") == true ]] || break
      label_cursor=$(jq -er '.pageInfo.endCursor // error("Missing label cursor")' <<<"$labels") || exit 1
    done
    [[ "$kind" != feature ]] || return 0
    blockers=$(gh api --paginate --slurp "repos/$GH_REPO/issues/$candidate/dependencies/blocked_by?per_page=100") || exit 1
    blocker_count=$(jq -er '[.[][] | select(.state == "open")] | length' <<<"$blockers") || exit 1
    if (( blocker_count > 0 )); then
      open_blockers=true
      return 1
    fi
}

scan_feature() {
local feature=$1 cursor='' args page connection candidate
picked=
open_tasks=false
while :; do
  args=(-f owner="$owner" -f repo="$repo" -F number="$feature")
  [[ -z "$cursor" ]] || args+=(-f cursor="$cursor")
  # shellcheck disable=SC2016
  page=$(gh api graphql -f query='
    query SubIssuesPage($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
      repository(owner: $owner, name: $repo) {
        issue(number: $number) {
          subIssues(first: 100, after: $cursor) {
          nodes { number state issueType { name } repository { nameWithOwner } assignees(first: 1) { totalCount } }
            pageInfo { hasNextPage endCursor }
          }
        }
      }
    }' "${args[@]}")
  connection=$(jq -e '.data.repository.issue.subIssues // error("Sub-issues not found")' <<<"$page")
  if jq -e 'any(.nodes[]; .state == "OPEN" and .issueType.name == "Task")' <<<"$connection" >/dev/null; then
    open_tasks=true
  fi
  while IFS= read -r candidate; do
    [[ -n "$candidate" ]] || continue
    if eligible "$candidate"; then
      picked="$candidate"
      break
    fi
  done < <(jq -r --arg repository "$GH_REPO" '.nodes[] | select(.state == "OPEN" and .issueType.name == "Task" and .repository.nameWithOwner == $repository and .assignees.totalCount == 0) | .number' <<<"$connection")
  [[ -z "$picked" ]] || break
  [[ $(jq -r '.pageInfo.hasNextPage' <<<"$connection") == true ]] || break
  cursor=$(jq -er '.pageInfo.endCursor // error("Missing sub-issue cursor")' <<<"$connection")
done
}
scan_feature "$parent"

comment() {
  local number=$1 body=$2
  if [[ "$DRY_RUN" == true ]]; then
    echo "Would comment on #$number: $body"
  else
    gh api "repos/$GH_REPO/issues/$number/comments" -f body="$body" >/dev/null
    echo "Commented on #$number: $body"
  fi
}

count=
start_task() {
  local number=$1 message=$2 assigned
  if [[ -z "$count" ]]; then
    assigned=$(gh api --paginate --slurp "repos/$GH_REPO/issues?state=open&assignee=copilot-swe-agent%5Bbot%5D&per_page=100")
    count=$(jq '[.[][] | select(.pull_request == null)] | length' <<<"$assigned")
  fi
  # Compare decimal strings to avoid shell integer overflow for large settings.
  # shellcheck disable=SC2071
  if (( ${#count} > ${#max_tasks} )) ||
    { (( ${#count} == ${#max_tasks} )) && [[ "$count" == "$max_tasks" || "$count" > "$max_tasks" ]]; }; then
    echo "Copilot already has $count open tasks; stopping."
    comment "$number" "Waiting: Copilot already has $max_tasks tasks"
    return
  fi
  if [[ "$DRY_RUN" == true ]]; then
    echo "Would assign #$number to Copilot (base branch: $TASK_BASE_BRANCH)."
  else
    jq -cn --arg repo "$GH_REPO" --arg branch "$TASK_BASE_BRANCH" \
      '{assignees: ["copilot-swe-agent[bot]"], agent_assignment: {target_repo: $repo, base_branch: $branch}}' |
      gh api --method POST "repos/$GH_REPO/issues/$number/assignees" --input - >/dev/null
    echo "Assigned #$number to Copilot."
  fi
  count=$((count + 1))
  comment "$number" "$message"
}

if [[ -n "$picked" ]]; then
  start_task "$picked" "Started automatically after #$ISSUE_NUMBER was completed."
  exit 0
else
  if [[ "$open_tasks" == true ]]; then
    if [[ "$open_blockers" == true ]]; then
      echo "Remaining tasks are blocked; waiting."
    else
      echo "Open tasks remain; waiting."
    fi
  else
    message="All tasks done; feature ready for review"
    comments=$(gh api --paginate --slurp "repos/$GH_REPO/issues/$parent/comments?per_page=100")
    if jq -e --arg message "$message" 'any(.[][]; .body == $message)' <<<"$comments" >/dev/null; then
      echo "Feature #$parent already has the review comment."
    else
      comment "$parent" "$message"
    fi
  fi
fi

# shellcheck disable=SC2016
feature=$(gh api graphql -f query='
    query FeatureParent($owner: String!, $repo: String!, $number: Int!) {
      repository(owner: $owner, name: $repo) {
        issue(number: $number) {
          parent { number repository { nameWithOwner } issueType { name } }
        }
      }
    }' -f owner="$owner" -f repo="$repo" -F number="$parent")
epic=$(jq -er --arg repo "$GH_REPO" '
    .data.repository.issue // error("Feature not found") |
    .parent | if .repository.nameWithOwner == $repo and .issueType.name == "Epic" then .number else "" end
  ' <<<"$feature")
unparented=$(jq -r '.data.repository.issue.parent == null' <<<"$feature")

blocking=$(gh api --paginate --slurp "repos/$GH_REPO/issues/$ISSUE_NUMBER/dependencies/blocking?per_page=100")
blocked_candidates=$(jq -r --arg repo "/repos/$GH_REPO" \
  '[.[][] | select(.state == "open" and .type.name == "Task" and (.assignees | length) == 0 and (.repository_url | endswith($repo))) | .number] | sort | .[]' <<<"$blocking")
while IFS= read -r candidate; do
  [[ -n "$candidate" ]] || continue
  # shellcheck disable=SC2016
  candidate_issue=$(gh api graphql -f query='
    query CandidateParent($owner: String!, $repo: String!, $number: Int!) {
      repository(owner: $owner, name: $repo) {
        issue(number: $number) {
          parent {
            number state issueType { name } repository { nameWithOwner }
            parent { number repository { nameWithOwner } issueType { name } }
          }
        }
      }
    }' -f owner="$owner" -f repo="$repo" -F number="$candidate")
  candidate_feature=$(jq -er --arg repo "$GH_REPO" --arg epic "$epic" --argjson unparented "$unparented" --argjson parent "$parent" '
    .data.repository.issue // error("Candidate not found") | .parent |
    if .number != $parent and .state == "OPEN" and .issueType.name == "Feature"
      and .repository.nameWithOwner == $repo and
      (if $epic != "" then
        (.parent.number | tostring) == $epic and .parent.repository.nameWithOwner == $repo and .parent.issueType.name == "Epic"
       else $unparented and .parent == null end)
    then .number else "" end
  ' <<<"$candidate_issue")
  [[ -n "$candidate_feature" ]] || continue
  eligible "$candidate_feature" feature || continue
  if eligible "$candidate"; then
    start_task "$candidate" "Started automatically after #$ISSUE_NUMBER was completed (it was blocking this task)."
    exit 0
  fi
done <<<"$blocked_candidates"

if [[ "$open_tasks" == false && -n "$epic" ]]; then
    cursor=
    after_feature=false
    while :; do
      args=(-f owner="$owner" -f repo="$repo" -F number="$epic")
      [[ -z "$cursor" ]] || args+=(-f cursor="$cursor")
      # shellcheck disable=SC2016
      page=$(gh api graphql -f query='
        query EpicFeaturesPage($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
          repository(owner: $owner, name: $repo) {
            issue(number: $number) {
              subIssues(first: 100, after: $cursor) {
                nodes { number state issueType { name } repository { nameWithOwner } }
                pageInfo { hasNextPage endCursor }
              }
            }
          }
        }' "${args[@]}")
      connection=$(jq -e '.data.repository.issue.subIssues // error("Epic sub-issues not found")' <<<"$page")
      while IFS= read -r entry; do
        number=$(jq -r '.number' <<<"$entry")
        if [[ "$number" == "$parent" ]]; then after_feature=true; continue; fi
        [[ "$after_feature" == true ]] || continue
        if ! jq -e --arg repo "$GH_REPO" '.state == "OPEN" and .issueType.name == "Feature" and .repository.nameWithOwner == $repo' <<<"$entry" >/dev/null; then
          continue
        fi
        if eligible "$number" feature; then
          scan_feature "$number"
          if [[ -n "$picked" ]]; then
            start_task "$picked" "Started automatically: next feature after #$ISSUE_NUMBER (feature #$parent) was finished."
            exit 0
          fi
        fi
      done < <(jq -c '.nodes[]' <<<"$connection")
      [[ $(jq -r '.pageInfo.hasNextPage' <<<"$connection") == true ]] || break
      cursor=$(jq -er '.pageInfo.endCursor // error("Missing epic sub-issue cursor")' <<<"$connection")
    done
fi
