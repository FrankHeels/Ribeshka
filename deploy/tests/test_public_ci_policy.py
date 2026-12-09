import copy
import unittest
from unittest.mock import patch

from deploy.agent.github import GitHub
from deploy.configure_github import rulesets


APP_ID = 123
REPOSITORY = "FrankHeels/Ribeshka"


class PublicCIPolicyTests(unittest.TestCase):
    def setUp(self):
        self.github = GitHub({
            "repository": REPOSITORY, "repository_policy": "public-ci", "app_id": APP_ID,
        }, "test")
        self.repository = {
            "full_name": REPOSITORY, "private": False,
            "allow_squash_merge": True, "allow_merge_commit": False, "allow_rebase_merge": False,
        }
        self.history, self.reviewed = copy.deepcopy(rulesets(APP_ID))
        self.history["id"], self.reviewed["id"] = 11, 12
        review = self.reviewed["rules"][0]["parameters"]
        review["required_approving_review_count"] = 0
        review["require_last_push_approval"] = False

    def api(self, path):
        if path == "":
            return self.repository
        if path == "/rules/branches/main":
            return self.history["rules"] + self.reviewed["rules"]
        if path == "/rulesets?per_page=100":
            return [self.history, self.reviewed]
        if path == "/rulesets/11":
            return self.history
        if path == "/rulesets/12":
            return self.reviewed
        raise AssertionError(path)

    def ready(self):
        with patch.object(self.github, "api", side_effect=self.api):
            self.github.rules_ready()

    def test_public_ci_accepts_squash_pr_and_actions_ci_without_outside_review(self):
        self.ready()

    def test_public_ci_accepts_bypass_metadata_omitted_from_read_only_response(self):
        self.history.pop("bypass_actors")
        self.reviewed.pop("bypass_actors")
        self.ready()

    def test_repository_identity_visibility_and_merge_methods_are_enforced(self):
        for changes in (
            {"private": True}, {"full_name": "other/repository"},
            {"allow_squash_merge": False}, {"allow_merge_commit": True}, {"allow_rebase_merge": True},
        ):
            with self.subTest(changes=changes):
                original = self.repository.copy()
                self.repository.update(changes)
                with self.assertRaises(ValueError):
                    self.ready()
                self.repository = original

    def test_ci_must_be_strict_and_bound_to_github_actions_integration(self):
        checks = self.reviewed["rules"][1]["parameters"]
        for required in (
            [],
            [{"context": "CI required", "integration_id": 999}],
            [{"context": "CI required"}],
            [{"context": "other", "integration_id": 15368}],
        ):
            with self.subTest(required=required):
                checks["required_status_checks"] = required
                with self.assertRaises(ValueError):
                    self.ready()
        checks["required_status_checks"] = [{"context": "CI required", "integration_id": 15368}]
        checks["strict_required_status_checks_policy"] = False
        with self.assertRaises(ValueError):
            self.ready()

    def test_history_rewrite_rules_have_no_bypass_and_review_bypass_is_only_app(self):
        for ruleset in (self.history, self.reviewed):
            original = copy.deepcopy(ruleset["bypass_actors"])
            for actors in (
                [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}],
                [{"actor_id": APP_ID + 1, "actor_type": "Integration", "bypass_mode": "always"}],
            ):
                with self.subTest(ruleset=ruleset["name"], actors=actors):
                    ruleset["bypass_actors"] = actors
                    with self.assertRaises(ValueError):
                        self.ready()
            ruleset["bypass_actors"] = original

    def test_missing_history_or_pull_request_rule_is_rejected(self):
        for ruleset in (self.history, self.reviewed):
            original = ruleset["rules"]
            for removed in ("deletion", "non_fast_forward", "pull_request"):
                if not any(rule["type"] == removed for rule in original):
                    continue
                with self.subTest(removed=removed):
                    ruleset["rules"] = [rule for rule in original if rule["type"] != removed]
                    with self.assertRaises(ValueError):
                        self.ready()
            ruleset["rules"] = original

    def test_managed_rulesets_must_be_active_and_apply_to_main_without_exclusions(self):
        for ruleset in (self.history, self.reviewed):
            for key, value in (
                ("enforcement", "disabled"),
                ("target", "tag"),
                ("conditions", {"ref_name": {"include": ["refs/heads/other"], "exclude": []}}),
                ("conditions", {"ref_name": {"include": ["refs/heads/main"], "exclude": ["refs/heads/main"]}}),
            ):
                with self.subTest(ruleset=ruleset["name"], key=key, value=value):
                    original = ruleset[key]
                    ruleset[key] = value
                    with self.assertRaises(ValueError):
                        self.ready()
                    ruleset[key] = original

    def test_generator_can_configure_public_ci_while_default_keeps_review(self):
        history, reviewed = rulesets(APP_ID, require_review=False)
        self.assertEqual(history["bypass_actors"], [])
        self.assertEqual({rule["type"] for rule in history["rules"]}, {"deletion", "non_fast_forward"})
        generated = {rule["type"]: rule["parameters"] for rule in reviewed["rules"]}
        self.assertEqual(generated["pull_request"]["required_approving_review_count"], 0)
        self.assertFalse(generated["pull_request"]["require_last_push_approval"])
        self.assertEqual(generated["pull_request"]["allowed_merge_methods"], ["squash"])
        self.assertTrue(generated["required_status_checks"]["strict_required_status_checks_policy"])
        self.assertEqual(generated["required_status_checks"]["required_status_checks"], [
            {"context": "CI required", "integration_id": 15368},
        ])
        self.assertEqual(reviewed["bypass_actors"], [
            {"actor_id": APP_ID, "actor_type": "Integration", "bypass_mode": "always"},
        ])
        default = rulesets(APP_ID)[1]["rules"][0]["parameters"]
        self.assertEqual(default["required_approving_review_count"], 1)
        self.assertTrue(default["require_last_push_approval"])

    def test_protected_mode_still_requires_an_approving_reviewer(self):
        self.github.config["repository_policy"] = "protected"
        with self.assertRaises(ValueError):
            self.ready()
        parameters = self.reviewed["rules"][0]["parameters"]
        parameters["required_approving_review_count"] = 1
        parameters["require_last_push_approval"] = True
        self.ready()
