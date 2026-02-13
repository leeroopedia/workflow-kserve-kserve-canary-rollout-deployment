"""Configuration loading and validation for canary rollout deployments."""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)


class RolloutConfig:
    """Parsed and validated canary rollout configuration.

    Attributes:
        name: InferenceService name.
        namespace: Kubernetes namespace.
        framework: Model framework (tensorflow, sklearn, pytorch, etc.).
        initial_storage_uri: Storage URI for the initial model version.
        canary_storage_uri: Storage URI for the canary model version.
        service_account_name: Optional service account for storage credentials.
        initial_canary_percent: Starting traffic percentage for canary.
        traffic_increments: List of traffic percentages for gradual rollout.
        enable_tag_routing: Whether to enable tag-based routing.
        num_validation_requests: Number of test requests during validation.
        input_file: Path to the prediction input JSON file.
        max_error_rate: Maximum acceptable error rate.
        max_latency_p95_ms: Maximum acceptable p95 latency in ms.
        resource_requests: CPU/memory requests dict.
        resource_limits: CPU/memory limits dict.
    """

    def __init__(
        self,
        name: str,
        namespace: str,
        framework: str,
        initial_storage_uri: str,
        canary_storage_uri: str,
        service_account_name: Optional[str] = None,
        initial_canary_percent: int = 10,
        traffic_increments: Optional[List[int]] = None,
        enable_tag_routing: bool = True,
        num_validation_requests: int = 20,
        input_file: str = "examples/input.json",
        max_error_rate: float = 0.05,
        max_latency_p95_ms: int = 1000,
        resource_requests: Optional[Dict[str, str]] = None,
        resource_limits: Optional[Dict[str, str]] = None,
    ) -> None:
        self.name = name
        self.namespace = namespace
        self.framework = framework
        self.initial_storage_uri = initial_storage_uri
        self.canary_storage_uri = canary_storage_uri
        self.service_account_name = service_account_name
        self.initial_canary_percent = initial_canary_percent
        self.traffic_increments = traffic_increments or [10, 25, 50, 75, 100]
        self.enable_tag_routing = enable_tag_routing
        self.num_validation_requests = num_validation_requests
        self.input_file = input_file
        self.max_error_rate = max_error_rate
        self.max_latency_p95_ms = max_latency_p95_ms
        self.resource_requests = resource_requests or {"cpu": "1", "memory": "2Gi"}
        self.resource_limits = resource_limits or {"cpu": "2", "memory": "4Gi"}

        self._validate()

    def _validate(self) -> None:
        """Validate configuration values."""
        if not self.name:
            raise ValueError("InferenceService name must not be empty")
        if not self.initial_storage_uri:
            raise ValueError("Initial model storage URI must not be empty")
        if not self.canary_storage_uri:
            raise ValueError("Canary model storage URI must not be empty")
        if not 0 < self.initial_canary_percent <= 100:
            raise ValueError(
                f"initial_canary_percent must be between 1 and 100, got {self.initial_canary_percent}"
            )
        for pct in self.traffic_increments:
            if not 0 < pct <= 100:
                raise ValueError(
                    f"Traffic increment must be between 1 and 100, got {pct}"
                )
        if self.traffic_increments != sorted(self.traffic_increments):
            raise ValueError("Traffic increments must be in ascending order")


def load_config(config_path: str) -> RolloutConfig:
    """Load rollout configuration from a YAML file.

    Args:
        config_path: Path to the YAML configuration file.

    Returns:
        Parsed RolloutConfig instance.

    Raises:
        FileNotFoundError: If the configuration file does not exist.
        ValueError: If the configuration is invalid.
    """
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(path) as f:
        raw: Dict[str, Any] = yaml.safe_load(f)

    logger.info("Loaded configuration from %s", config_path)

    isvc = raw.get("inference_service", {})
    initial = raw.get("initial_model", {})
    canary = raw.get("canary_model", {})
    rollout = raw.get("rollout", {})
    validation = raw.get("validation", {})
    resources = raw.get("resources", {})

    return RolloutConfig(
        name=isvc.get("name", "my-model"),
        namespace=isvc.get("namespace", "default"),
        framework=initial.get("framework", "tensorflow"),
        initial_storage_uri=initial.get(
            "storage_uri", "gs://kfserving-examples/models/tensorflow/flowers"
        ),
        canary_storage_uri=canary.get(
            "storage_uri", "gs://kfserving-examples/models/tensorflow/flowers-2"
        ),
        service_account_name=initial.get("service_account_name"),
        initial_canary_percent=rollout.get("initial_canary_percent", 10),
        traffic_increments=rollout.get("traffic_increments", [10, 25, 50, 75, 100]),
        enable_tag_routing=rollout.get("enable_tag_routing", True),
        num_validation_requests=validation.get("num_requests", 20),
        input_file=validation.get("input_file", "examples/input.json"),
        max_error_rate=validation.get("max_error_rate", 0.05),
        max_latency_p95_ms=validation.get("max_latency_p95_ms", 1000),
        resource_requests=resources.get("requests", {"cpu": "1", "memory": "2Gi"}),
        resource_limits=resources.get("limits", {"cpu": "2", "memory": "4Gi"}),
    )
