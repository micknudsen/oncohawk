"""Check Oncohawk's live development settings without changing GitHub."""

import json
import subprocess
import sys


REPO = "micknudsen/oncohawk"
RELEASE_ENV = "/environments/anaconda-release"
ACTIONS_APP_ID = 15368


def read(endpoint):
    data = subprocess.check_output(["gh", "api", f"repos/{REPO}{endpoint}"])
    return json.loads(data)


def protects(ruleset, target, pattern):
    """Only direct, active protections without exceptions meet the policy."""
    refs = ruleset.get("conditions", {}).get("ref_name", {})
    return (
        ruleset["target"] == target
        and ruleset["enforcement"] == "active"
        and ruleset.get("bypass_actors") == []
        and refs.get("include") == [pattern]
        and refs.get("exclude") == []
    )


def branch_policy(ruleset):
    if not protects(ruleset, "branch", "~DEFAULT_BRANCH"):
        return False

    rules = {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}
    checks = rules.get("required_status_checks", {})
    return (
        {"required_linear_history", "non_fast_forward", "deletion"} <= rules.keys()
        and rules.get("pull_request", {}).get("allowed_merge_methods") == ["squash"]
        and checks.get("strict_required_status_checks_policy") is True
        and checks.get("do_not_enforce_on_create") is False
        and any(
            check["context"] == "gwflow-ci" and check.get("integration_id") == ACTIONS_APP_ID
            for check in checks.get("required_status_checks", [])
        )
    )


def tag_policy(ruleset):
    return protects(ruleset, "tag", "refs/tags/v*") and {"update", "deletion"} <= {
        rule["type"] for rule in ruleset["rules"]
    }


def audit(get):
    failures = []
    repo = get("")
    if repo["full_name"] != REPO or repo["default_branch"] != "master":
        return ["Unexpected repository or default branch"]
    if not repo["allow_squash_merge"] or repo["allow_merge_commit"] or repo["allow_rebase_merge"]:
        failures.append("Allow only squash merges")
    if repo["allow_auto_merge"] or not repo["delete_branch_on_merge"]:
        failures.append("Disable auto-merge and delete merged branches")
    if "gwflow" not in get("/topics")["names"]:
        failures.append("Add the gwflow topic")

    actions = get("/actions/permissions")
    if not actions["enabled"] or not actions["sha_pinning_required"]:
        failures.append("Enable Actions with full commit SHA pins")
    token = get("/actions/permissions/workflow")
    if token["default_workflow_permissions"] != "read" or token["can_approve_pull_request_reviews"]:
        failures.append("Use read-only workflow defaults and disable PR approval by Actions")

    summaries = get("/rulesets?includes_parents=false&per_page=100")
    rulesets = [
        get(f"/rulesets/{entry['id']}") for entry in summaries
        if entry["target"] in ("branch", "tag") and entry["enforcement"] == "active"
    ]
    if not any(map(branch_policy, rulesets)):
        failures.append("Require protected linear history, squash PRs, and up-to-date gwflow-ci")
    if not any(map(tag_policy, rulesets)):
        failures.append("Prevent updates and deletion of v* tags")

    policy = get(RELEASE_ENV)["deployment_branch_policy"]
    if not policy or policy["protected_branches"] or not policy["custom_branch_policies"]:
        failures.append("Restrict anaconda-release deployments to selected tags")
    else:
        response = get(RELEASE_ENV + "/deployment-branch-policies")
        allowed = [(item["type"], item["name"]) for item in response["branch_policies"]]
        if response["total_count"] != 1 or allowed != [("tag", "v*")]:
            failures.append("Allow only v* tags to deploy to anaconda-release")

    if get("/actions/workflows/ci.yml")["state"] != "active":
        failures.append("Enable the CI workflow")
    runs = get("/commits/master/check-runs?per_page=100")["check_runs"]
    if not any(
        run["name"] == "gwflow-ci" and run["app"]["id"] == ACTIONS_APP_ID
        and run["conclusion"] == "success" for run in runs
    ):
        failures.append("Confirm a successful GitHub Actions gwflow-ci run on current master")
    return failures


if __name__ == "__main__":
    try:
        problems = audit(read)
    except (OSError, subprocess.CalledProcessError, KeyError, ValueError, TypeError) as error:
        sys.exit(f"Could not verify {REPO}: {error}")
    if problems:
        sys.exit("\n".join(problems))
    print(f"{REPO} development settings verified")
