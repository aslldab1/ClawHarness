"""Tests for validator pipeline."""
import yaml
import pytest
from engine.validator import run_validation, format_report_markdown


class TestRunValidation:
    def test_all_pass(self, tmp_rules_dir):
        report = run_validation(rules_dirs=[tmp_rules_dir], diff_text="clean code")
        # l1-lint and l1-coverage are command rules that echo OK patterns
        # l3-security is LLM rule, skipped without callback
        assert report.overall_passed is True
        assert report.total_count >= 2

    def test_failing_rule_produces_report(self, tmp_path):
        l1 = tmp_path / "L1-ci"
        l1.mkdir()
        rule = {
            "id": "l1-fail",
            "layer": "L1",
            "name": "Always fail",
            "severity": "required",
            "type": "command",
            "command": "exit 1",
            "fail_message": "Intentional failure",
        }
        (l1 / "fail.yaml").write_text(yaml.dump(rule))

        report = run_validation(rules_dirs=[tmp_path])
        assert report.overall_passed is False
        fail = [r for r in report.results if not r.passed]
        assert len(fail) == 1
        assert "Intentional failure" in fail[0].message

    def test_recommended_fail_does_not_block(self, tmp_path):
        l3 = tmp_path / "L3-review"
        l3.mkdir()
        rule = {
            "id": "l3-style",
            "layer": "L3",
            "name": "Style check",
            "severity": "recommended",
            "type": "command",
            "command": "exit 1",
            "fail_message": "Style issue",
        }
        (l3 / "style.yaml").write_text(yaml.dump(rule))

        report = run_validation(rules_dirs=[tmp_path])
        assert report.overall_passed is True
        assert report.total_count == 1


class TestFormatReportMarkdown:
    def test_generates_markdown_report(self, tmp_rules_dir):
        report = run_validation(rules_dirs=[tmp_rules_dir])
        md = format_report_markdown(report)
        assert "VALIDATOR" in md
        assert "PASS" in md

    def test_fail_report_shows_implementing(self, tmp_path):
        l1 = tmp_path / "L1-ci"
        l1.mkdir()
        rule = {
            "id": "l1-x",
            "layer": "L1",
            "name": "Fail",
            "severity": "required",
            "type": "command",
            "command": "exit 1",
        }
        (l1 / "x.yaml").write_text(yaml.dump(rule))
        report = run_validation(rules_dirs=[tmp_path])
        md = format_report_markdown(report)
        assert "implementing" in md
