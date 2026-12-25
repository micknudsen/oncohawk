"""Offline checks for the maintainer audit. No GitHub credentials required."""

import unittest
from copy import deepcopy

from scripts.check_github import RELEASE_ENV, REPO, audit


def ruleset(target, pattern, *rules):
    return {
        "target": target,
        "enforcement": "active",
        "conditions": {"ref_name": {"include": [pattern], "exclude": []}},
        "bypass_actors": [],
        "rules": [{"type": name} for name in rules],
    }


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.branch = ruleset(
            "branch", "~DEFAULT_BRANCH", "deletion", "non_fast_forward", "required_linear_history"
        )
        self.checks = {
            "strict_required_status_checks_policy": True,
            "do_not_enforce_on_create": False,
            "required_status_checks": [{"context": "gwflow-ci", "integration_id": 15368}],
        }
        self.branch["rules"].extend([
            {"type": "pull_request", "parameters": {"allowed_merge_methods": ["squash"]}},
            {"type": "required_status_checks", "parameters": self.checks},
        ])
        self.tags = ruleset("tag", "refs/tags/v*", "update", "deletion")
        self.deployments = {"total_count": 1, "branch_policies": [{"type": "tag", "name": "v*"}]}
        self.settings = {
            "": {
                "full_name": REPO, "default_branch": "master", "allow_squash_merge": True,
                "allow_merge_commit": False, "allow_rebase_merge": False,
                "allow_auto_merge": False, "delete_branch_on_merge": True,
            },
            "/topics": {"names": ["gwflow", "another-topic"]},
            "/actions/permissions": {"enabled": True, "sha_pinning_required": True},
            "/actions/workflows/ci.yml": {"state": "active"},
            "/commits/master/check-runs?per_page=100": {"check_runs": [
                {"name": "gwflow-ci", "app": {"id": 15368}, "conclusion": "success"}
            ]},
            "/actions/permissions/workflow": {
                "default_workflow_permissions": "read", "can_approve_pull_request_reviews": False,
            },
            "/rulesets?includes_parents=false&per_page=100": [
                {"id": 1, "target": "branch", "enforcement": "active"},
                {"id": 2, "target": "tag", "enforcement": "active"},
            ],
            "/rulesets/1": self.branch,
            "/rulesets/2": self.tags,
            RELEASE_ENV: {"deployment_branch_policy": {
                "protected_branches": False, "custom_branch_policies": True,
            }},
            RELEASE_ENV + "/deployment-branch-policies": self.deployments,
        }

    def test_compliant_settings(self):
        self.assertEqual(audit(self.settings.__getitem__), [])

    def test_each_branch_guard_is_required(self):
        for rule in self.branch["rules"]:
            with self.subTest(rule=rule["type"]):
                altered = deepcopy(self.settings)
                altered["/rulesets/1"]["rules"].remove(rule)
                self.assertTrue(audit(altered.__getitem__))

    def test_check_from_another_app_cannot_substitute(self):
        self.checks["required_status_checks"][0]["integration_id"] = 1
        self.assertTrue(audit(self.settings.__getitem__))

    def test_stale_branch_is_insufficient(self):
        self.checks["strict_required_status_checks_policy"] = False
        self.assertTrue(audit(self.settings.__getitem__))

    def test_require_the_actual_actions_result_on_master(self):
        run = self.settings["/commits/master/check-runs?per_page=100"]["check_runs"][0]
        run["conclusion"] = "skipped"
        self.assertTrue(audit(self.settings.__getitem__))
        run["conclusion"] = "success"
        run["app"]["id"] = 1
        self.assertTrue(audit(self.settings.__getitem__))

    def test_no_bypass_or_tag_rewrites(self):
        self.branch["bypass_actors"] = [{"actor_type": "RepositoryRole"}]
        self.tags["rules"].remove({"type": "update"})
        self.assertEqual(len(audit(self.settings.__getitem__)), 2)

    def test_release_branch_is_not_a_release_tag(self):
        self.deployments["branch_policies"][0]["type"] = "branch"
        self.assertTrue(audit(self.settings.__getitem__))

    def test_detects_merge_and_workflow_permission_changes(self):
        self.settings[""]["allow_rebase_merge"] = True
        self.settings["/actions/permissions"]["sha_pinning_required"] = False
        self.settings["/actions/permissions/workflow"]["can_approve_pull_request_reviews"] = True
        self.assertEqual(len(audit(self.settings.__getitem__)), 3)
