"""Canary rollout orchestrator for KServe InferenceService.

Coordinates the five-step canary rollout workflow:
  1. Deploy the initial model version
  2. Update with canary traffic split
  3. Validate canary under partial traffic
  4. Gradually increase canary traffic
  5. Promote or rollback
"""

import logging
from typing import Optional

from src.manifests.inference_service import (
    build_canary_manifest,
    build_initial_manifest,
    build_promotion_manifest,
    build_rollback_manifest,
    manifest_to_yaml,
)
from src.utils.config import RolloutConfig
from src.utils.k8s import (
    apply_inference_service,
    get_revision_info,
    get_service_url,
    wait_for_ready,
)
from src.validation.canary_validator import (
    ValidationResult,
    load_input_data,
    validate_canary,
)

logger = logging.getLogger(__name__)


class CanaryRollout:
    """Orchestrates a canary rollout for a KServe InferenceService.

    This class manages the lifecycle of a canary deployment, from initial
    model deployment through traffic splitting, validation, and final
    promotion or rollback.

    Args:
        config: Rollout configuration.
        ingress_url: Base URL of the ingress gateway for sending predictions.
        wait_timeout: Seconds to wait for InferenceService readiness.

    Example:
        >>> config = load_config("config/default.yaml")
        >>> rollout = CanaryRollout(config, ingress_url="http://localhost:8080")
        >>> rollout.deploy_initial()
        >>> rollout.deploy_canary()
        >>> result = rollout.validate()
        >>> if result.passed:
        ...     rollout.promote()
        ... else:
        ...     rollout.rollback()
    """

    def __init__(
        self,
        config: RolloutConfig,
        ingress_url: str = "http://localhost:8080",
        wait_timeout: int = 600,
    ) -> None:
        self.config = config
        self.ingress_url = ingress_url
        self.wait_timeout = wait_timeout

    def deploy_initial(self) -> None:
        """Step 1: Deploy the initial model version.

        Creates the InferenceService with the initial model and waits
        for it to become ready. This establishes the baseline revision
        that will serve 100% of traffic.
        """
        logger.info("=" * 60)
        logger.info("Step 1: Deploying initial model version")
        logger.info("=" * 60)

        manifest = build_initial_manifest(self.config)
        logger.info("Manifest:\n%s", manifest_to_yaml(manifest))

        apply_inference_service(manifest, self.config.namespace)
        wait_for_ready(
            self.config.name, self.config.namespace, timeout_seconds=self.wait_timeout
        )

        url = get_service_url(self.config.name, self.config.namespace)
        logger.info("Initial deployment ready. Service URL: %s", url)

    def deploy_canary(self, traffic_percent: Optional[int] = None) -> None:
        """Step 2: Update InferenceService with canary traffic split.

        Updates the InferenceService to point to the new model version
        and splits traffic between the stable and canary revisions.

        Args:
            traffic_percent: Canary traffic percentage. Uses config default if None.
        """
        pct = traffic_percent or self.config.initial_canary_percent
        logger.info("=" * 60)
        logger.info("Step 2: Deploying canary with %d%% traffic", pct)
        logger.info("=" * 60)

        manifest = build_canary_manifest(self.config, traffic_percent=pct)
        logger.info("Manifest:\n%s", manifest_to_yaml(manifest))

        apply_inference_service(manifest, self.config.namespace)
        wait_for_ready(
            self.config.name, self.config.namespace, timeout_seconds=self.wait_timeout
        )

        revisions = get_revision_info(self.config.name, self.config.namespace)
        logger.info("Revision info: %s", revisions)
        logger.info(
            "Canary deployed: %d%% canary / %d%% stable", pct, 100 - pct
        )

    def validate(self) -> ValidationResult:
        """Step 3: Validate canary model under partial traffic.

        Sends test prediction requests and evaluates response quality
        against the configured SLO thresholds.

        Returns:
            ValidationResult with metrics and pass/fail status.
        """
        logger.info("=" * 60)
        logger.info("Step 3: Validating canary under partial traffic")
        logger.info("=" * 60)

        input_data = load_input_data(self.config.input_file)

        service_url = get_service_url(self.config.name, self.config.namespace)
        host_header = None
        if service_url:
            # Extract hostname from service URL for Host header routing
            host_header = service_url.replace("http://", "").replace("https://", "").rstrip("/")

        result = validate_canary(
            ingress_url=self.ingress_url,
            model_name=self.config.name,
            input_data=input_data,
            host_header=host_header,
            num_requests=self.config.num_validation_requests,
            max_error_rate=self.config.max_error_rate,
            max_latency_p95_ms=self.config.max_latency_p95_ms,
        )

        if result.passed:
            logger.info("Canary validation PASSED")
        else:
            logger.warning("Canary validation FAILED: %s", result.failure_reasons)

        return result

    def increase_traffic(self, traffic_percent: int) -> None:
        """Step 4: Increase canary traffic to a specific percentage.

        Args:
            traffic_percent: New canary traffic percentage (1-100).
        """
        logger.info("=" * 60)
        logger.info("Step 4: Increasing canary traffic to %d%%", traffic_percent)
        logger.info("=" * 60)

        manifest = build_canary_manifest(self.config, traffic_percent=traffic_percent)
        apply_inference_service(manifest, self.config.namespace)
        wait_for_ready(
            self.config.name, self.config.namespace, timeout_seconds=self.wait_timeout
        )

        logger.info(
            "Traffic updated: %d%% canary / %d%% stable",
            traffic_percent,
            100 - traffic_percent,
        )

    def promote(self) -> None:
        """Step 5a: Promote the canary to production.

        Removes canaryTrafficPercent so 100% of traffic goes to the
        new revision. The old revision pods automatically scale to zero.
        """
        logger.info("=" * 60)
        logger.info("Step 5: Promoting canary to production")
        logger.info("=" * 60)

        manifest = build_promotion_manifest(self.config)
        logger.info("Manifest:\n%s", manifest_to_yaml(manifest))

        apply_inference_service(manifest, self.config.namespace)
        wait_for_ready(
            self.config.name, self.config.namespace, timeout_seconds=self.wait_timeout
        )

        url = get_service_url(self.config.name, self.config.namespace)
        logger.info("Promotion complete. Service URL: %s", url)
        logger.info("Canary is now the stable revision serving 100%% traffic")

    def rollback(self) -> None:
        """Step 5b: Rollback to the previous stable revision.

        Sets canaryTrafficPercent to 0, directing all traffic to the
        previous stable revision. Canary revision pods will scale down.
        """
        logger.info("=" * 60)
        logger.info("Step 5: Rolling back to previous stable revision")
        logger.info("=" * 60)

        manifest = build_rollback_manifest(self.config)
        logger.info("Manifest:\n%s", manifest_to_yaml(manifest))

        apply_inference_service(manifest, self.config.namespace)
        wait_for_ready(
            self.config.name, self.config.namespace, timeout_seconds=self.wait_timeout
        )

        logger.info("Rollback complete. All traffic pinned to previous stable revision")

    def run_full_rollout(self, auto_promote: bool = False) -> bool:
        """Run the complete canary rollout workflow.

        Executes all five steps of the canary rollout:
          1. Deploy initial model
          2. Deploy canary with initial traffic split
          3. Validate canary
          4. Gradually increase traffic (with validation at each step)
          5. Promote or rollback based on validation results

        Args:
            auto_promote: If True, automatically promote after successful
                validation at each traffic increment. If False, stop after
                validation for manual decision.

        Returns:
            True if the canary was promoted, False if rolled back.
        """
        logger.info("Starting full canary rollout for %s", self.config.name)

        # Step 1: Deploy initial model
        self.deploy_initial()

        # Step 2: Deploy canary
        self.deploy_canary()

        # Step 3: Validate at initial traffic level
        result = self.validate()
        if not result.passed:
            logger.warning("Initial canary validation failed, rolling back")
            self.rollback()
            return False

        if not auto_promote:
            logger.info(
                "Canary validated at %d%% traffic. Manual promotion required.",
                self.config.initial_canary_percent,
            )
            return True

        # Step 4: Gradually increase traffic
        for pct in self.config.traffic_increments:
            if pct <= self.config.initial_canary_percent:
                continue  # Skip increments at or below current level

            self.increase_traffic(pct)
            result = self.validate()

            if not result.passed:
                logger.warning(
                    "Canary validation failed at %d%% traffic, rolling back", pct
                )
                self.rollback()
                return False

            logger.info("Canary validated at %d%% traffic", pct)

        # Step 5: Promote
        self.promote()
        return True
