"""InferenceService manifest generation for canary rollout deployments.

Generates Kubernetes-compatible InferenceService YAML manifests for each stage
of a canary rollout: initial deployment, canary update, promotion, and rollback.
"""

import logging
from typing import Any, Dict, Optional

import yaml

from src.utils.config import RolloutConfig

logger = logging.getLogger(__name__)


def _base_manifest(
    name: str,
    namespace: str,
    framework: str,
    storage_uri: str,
    service_account_name: Optional[str] = None,
    canary_traffic_percent: Optional[int] = None,
    enable_tag_routing: bool = False,
    resource_requests: Optional[Dict[str, str]] = None,
    resource_limits: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Build an InferenceService manifest dict.

    Args:
        name: InferenceService name.
        namespace: Kubernetes namespace.
        framework: Model framework (tensorflow, sklearn, pytorch, xgboost, etc.).
        storage_uri: Storage URI for model artifacts.
        service_account_name: Optional service account name.
        canary_traffic_percent: Optional canary traffic percentage (1-100).
        enable_tag_routing: Whether to add the tag-routing annotation.
        resource_requests: CPU/memory resource requests.
        resource_limits: CPU/memory resource limits.

    Returns:
        InferenceService manifest as a dict.
    """
    predictor: Dict[str, Any] = {}

    if canary_traffic_percent is not None:
        predictor["canaryTrafficPercent"] = canary_traffic_percent

    # Use the 'model' format (canonical) for well-known frameworks
    predictor["model"] = {
        "modelFormat": {"name": framework},
        "storageUri": storage_uri,
    }

    if resource_requests or resource_limits:
        resources: Dict[str, Any] = {}
        if resource_requests:
            resources["requests"] = resource_requests
        if resource_limits:
            resources["limits"] = resource_limits
        predictor["model"]["resources"] = resources

    if service_account_name:
        predictor["serviceAccountName"] = service_account_name

    manifest: Dict[str, Any] = {
        "apiVersion": "serving.kserve.io/v1beta1",
        "kind": "InferenceService",
        "metadata": {
            "name": name,
            "namespace": namespace,
        },
        "spec": {
            "predictor": predictor,
        },
    }

    if enable_tag_routing:
        manifest["metadata"]["annotations"] = {
            "serving.kserve.io/enable-tag-routing": "true"
        }

    return manifest


def build_initial_manifest(config: RolloutConfig) -> Dict[str, Any]:
    """Build the initial deployment manifest (100% traffic, no canary).

    Args:
        config: Rollout configuration.

    Returns:
        InferenceService manifest dict.
    """
    logger.info("Building initial deployment manifest for %s", config.name)
    return _base_manifest(
        name=config.name,
        namespace=config.namespace,
        framework=config.framework,
        storage_uri=config.initial_storage_uri,
        service_account_name=config.service_account_name,
        enable_tag_routing=config.enable_tag_routing,
        resource_requests=config.resource_requests,
        resource_limits=config.resource_limits,
    )


def build_canary_manifest(
    config: RolloutConfig, traffic_percent: Optional[int] = None
) -> Dict[str, Any]:
    """Build a canary deployment manifest with traffic split.

    Args:
        config: Rollout configuration.
        traffic_percent: Canary traffic percentage. Uses config default if None.

    Returns:
        InferenceService manifest dict with canaryTrafficPercent set.
    """
    pct = traffic_percent if traffic_percent is not None else config.initial_canary_percent
    logger.info(
        "Building canary manifest for %s with %d%% traffic", config.name, pct
    )
    return _base_manifest(
        name=config.name,
        namespace=config.namespace,
        framework=config.framework,
        storage_uri=config.canary_storage_uri,
        service_account_name=config.service_account_name,
        canary_traffic_percent=pct,
        enable_tag_routing=config.enable_tag_routing,
        resource_requests=config.resource_requests,
        resource_limits=config.resource_limits,
    )


def build_promotion_manifest(config: RolloutConfig) -> Dict[str, Any]:
    """Build a promotion manifest (remove canaryTrafficPercent, 100% to latest).

    After promotion, the canary revision becomes the new stable revision
    and old revision pods scale to zero.

    Args:
        config: Rollout configuration.

    Returns:
        InferenceService manifest dict without canaryTrafficPercent.
    """
    logger.info("Building promotion manifest for %s", config.name)
    return _base_manifest(
        name=config.name,
        namespace=config.namespace,
        framework=config.framework,
        storage_uri=config.canary_storage_uri,
        service_account_name=config.service_account_name,
        enable_tag_routing=config.enable_tag_routing,
        resource_requests=config.resource_requests,
        resource_limits=config.resource_limits,
    )


def build_rollback_manifest(config: RolloutConfig) -> Dict[str, Any]:
    """Build a rollback manifest (canaryTrafficPercent=0, pin to previous stable).

    Sets canary traffic to 0%, directing all traffic to the previous
    stable revision. The canary revision pods will scale down.

    Args:
        config: Rollout configuration.

    Returns:
        InferenceService manifest dict with canaryTrafficPercent=0.
    """
    logger.info("Building rollback manifest for %s", config.name)
    return _base_manifest(
        name=config.name,
        namespace=config.namespace,
        framework=config.framework,
        storage_uri=config.canary_storage_uri,
        service_account_name=config.service_account_name,
        canary_traffic_percent=0,
        enable_tag_routing=config.enable_tag_routing,
        resource_requests=config.resource_requests,
        resource_limits=config.resource_limits,
    )


def manifest_to_yaml(manifest: Dict[str, Any]) -> str:
    """Convert a manifest dict to a YAML string.

    Args:
        manifest: InferenceService manifest dict.

    Returns:
        YAML-formatted string.
    """
    return yaml.dump(manifest, default_flow_style=False, sort_keys=False)
