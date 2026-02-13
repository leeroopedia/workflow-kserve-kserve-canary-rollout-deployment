"""Tests for canary validation logic."""

from src.validation.canary_validator import ValidationResult


class TestValidationResult:
    def test_default_passes(self):
        result = ValidationResult()
        assert result.passed is True
        assert result.failure_reasons == []

    def test_error_rate_tracking(self):
        result = ValidationResult(
            total_requests=100,
            successful_requests=95,
            failed_requests=5,
            error_rate=0.05,
        )
        assert result.error_rate == 0.05

    def test_failure_reasons(self):
        result = ValidationResult(
            passed=False,
            failure_reasons=["Error rate too high", "Latency too high"],
        )
        assert not result.passed
        assert len(result.failure_reasons) == 2
