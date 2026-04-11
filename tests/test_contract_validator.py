"""Tests for engine.contract_validator."""
import pytest
from engine.contract_validator import ContractValidator, ContractResult


@pytest.fixture
def validator():
    return ContractValidator()


class TestForbiddenKeywords:
    def test_title_with_evaluator(self, validator):
        result = validator.validate_for_generator(
            title="E2E evaluator 验收",
            body="## 任务描述\ntest\n## 验收标准\n- [ ] 标准1 → 验证: pytest",
        )
        assert not result.passed
        assert any("禁止创建验收类子 issue" in e for e in result.errors)

    def test_title_with_acceptance(self, validator):
        result = validator.validate_for_generator(
            title="Acceptance test for module",
            body="## 任务描述\ntest\n## 验收标准\n- [ ] 标准1 → 验证: pytest",
        )
        assert not result.passed

    def test_title_without_forbidden(self, validator):
        result = validator.validate_for_generator(
            title="实现用户列表页面",
            body="## 任务描述\n实现列表\n## 验收标准\n- [ ] 标准1 → 验证: pytest",
        )
        assert result.passed


class TestRequiredSections:
    def test_missing_task_description(self, validator):
        result = validator.validate_for_generator(
            title="Some task",
            body="## 验收标准\n- [ ] test",
        )
        assert not result.passed
        assert any("缺少必需 section: ## 任务描述" in e for e in result.errors)

    def test_missing_acceptance_criteria(self, validator):
        result = validator.validate_for_generator(
            title="Some task",
            body="## 任务描述\ndo stuff",
        )
        assert not result.passed
        assert any("缺少必需 section: ## 验收标准" in e for e in result.errors)

    def test_both_sections_present(self, validator):
        result = validator.validate_for_generator(
            title="Some task",
            body="## 任务描述\ndo stuff\n## 验收标准\n- [ ] ok → 验证: test",
        )
        assert result.passed

    def test_empty_body(self, validator):
        result = validator.validate_for_generator(title="Task", body="")
        assert not result.passed
        assert len(result.errors) == 2  # Both sections missing


class TestFrontendConstraints:
    def test_frontend_without_design(self, validator):
        result = validator.validate_for_generator(
            title="Create dashboard",
            body="## 任务描述\nhas_frontend: true\n## 验收标准\n- [ ] ok → 验证: test",
        )
        assert not result.passed
        assert any("前端任务缺少设计约束" in e for e in result.errors)

    def test_frontend_with_stitch(self, validator):
        result = validator.validate_for_generator(
            title="Create dashboard",
            body="## 任务描述\nhas_frontend: true\nstitch_screens: abc123\n## 验收标准\n- [ ] ok → 验证: test",
        )
        assert result.passed

    def test_frontend_with_design_constraints(self, validator):
        result = validator.validate_for_generator(
            title="Create dashboard",
            body="## 任务描述\nhas_frontend: true\n设计约束: 浅色主题\n## 验收标准\n- [ ] ok → 验证: test",
        )
        assert result.passed

    def test_non_frontend_no_design_needed(self, validator):
        result = validator.validate_for_generator(
            title="Add API endpoint",
            body="## 任务描述\nadd endpoint\n## 验收标准\n- [ ] ok → 验证: test",
        )
        assert result.passed


class TestVagueCriteria:
    def test_vague_criteria(self, validator):
        result = validator.validate_for_generator(
            title="Task",
            body="## 任务描述\ndo stuff\n## 验收标准\n- [ ] 功能正常",
        )
        assert not result.passed
        assert any("验收标准过于模糊" in e for e in result.errors)

    def test_specific_criteria(self, validator):
        result = validator.validate_for_generator(
            title="Task",
            body="## 任务描述\ndo stuff\n## 验收标准\n- [ ] API 返回 200 → 验证: curl test",
        )
        assert result.passed


class TestContractResult:
    def test_passed_result(self):
        r = ContractResult(passed=True)
        assert r.passed
        assert r.error_summary == ""

    def test_failed_result(self):
        r = ContractResult(passed=False, errors=("error1", "error2"))
        assert not r.passed
        assert "error1" in r.error_summary
        assert "error2" in r.error_summary


class TestFrontendDesignInfoVariants:
    """Regression: ISS-011 — Planner uses 执行上下文 instead of 设计约束."""

    def test_frontend_with_execution_context(self, validator):
        """执行上下文 section should satisfy frontend design check."""
        result = validator.validate_for_generator(
            title="Create dashboard",
            body=(
                "## Harness Metadata\nhas_frontend: true\n"
                "## 执行上下文 (CONTEXT)\n技术栈: Streamlit\n"
                "## 任务描述\nimpl\n## 验收标准\n- [ ] ok → 验证: test"
            ),
        )
        assert result.passed

    def test_frontend_with_design_token(self, validator):
        """Design Token mention should satisfy frontend design check."""
        result = validator.validate_for_generator(
            title="Create dashboard",
            body=(
                "has_frontend: true\nDesign Token 定义在 styles.py\n"
                "## 任务描述\nimpl\n## 验收标准\n- [ ] ok → 验证: test"
            ),
        )
        assert result.passed

    def test_frontend_with_dev_package(self, validator):
        """开发任务包 reference should satisfy frontend design check."""
        result = validator.validate_for_generator(
            title="Create dashboard",
            body=(
                "has_frontend: true\n开发任务包: docs/tasks/dev.md\n"
                "## 任务描述\nimpl\n## 验收标准\n- [ ] ok → 验证: test"
            ),
        )
        assert result.passed

    def test_frontend_with_no_design_info_still_fails(self, validator):
        """has_frontend: true with zero design info should still fail."""
        result = validator.validate_for_generator(
            title="Create dashboard",
            body=(
                "has_frontend: true\n"
                "## 任务描述\nimpl\n## 验收标准\n- [ ] ok → 验证: test"
            ),
        )
        assert not result.passed
        assert any("前端任务缺少设计约束" in e for e in result.errors)


class TestMultipleErrors:
    def test_accumulates_all_errors(self, validator):
        result = validator.validate_for_generator(
            title="验收 E2E test",
            body="has_frontend: true\n功能正常",
        )
        assert not result.passed
        assert len(result.errors) >= 3  # forbidden keyword + missing sections + vague
