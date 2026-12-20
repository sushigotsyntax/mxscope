"""The catalogue, the checks and docs/rules.md must never drift apart."""

import unittest

import _bootstrap
from mx_message_validator.rules import PIPELINE_RULE_IDS, RULES
from mx_message_validator.validator import RULE_CHECKS


class TestCatalogueConsistency(unittest.TestCase):
    def test_rule_ids_unique_and_sequential(self):
        ids = [rule.rule_id for rule in RULES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(
            ids, [f"MXV{i:03d}" for i in range(1, len(ids) + 1)]
        )

    def test_every_rule_has_a_check_or_is_pipeline(self):
        catalogue = {rule.rule_id for rule in RULES}
        self.assertEqual(catalogue, set(RULE_CHECKS) | set(PIPELINE_RULE_IDS))
        self.assertFalse(set(RULE_CHECKS) & set(PIPELINE_RULE_IDS))

    def test_every_rule_documented_in_rules_md(self):
        doc = (_bootstrap.REPO_ROOT / "docs" / "rules.md").read_text(
            encoding="utf-8"
        )
        for rule in RULES:
            with self.subTest(rule=rule.rule_id):
                self.assertIn(rule.rule_id, doc)
                self.assertIn(rule.title, doc)
                self.assertIn(rule.severity.value, doc)
                self.assertIn(rule.source, doc)

    def test_every_rule_has_remediation(self):
        for rule in RULES:
            with self.subTest(rule=rule.rule_id):
                self.assertTrue(rule.description.strip())
                self.assertTrue(rule.remediation.strip())


if __name__ == "__main__":
    unittest.main()
