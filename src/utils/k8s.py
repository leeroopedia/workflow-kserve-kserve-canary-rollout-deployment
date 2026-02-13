"""Kubernetes client utilities for interacting with KServe InferenceService resources."""

import json
import logging
import time
from typing import Any, Dict, Optional, Tuple

from kubernetes import client, config
from kubernetes.client.rest import ApiException

logger = logging.getLogger(__name__)

KSERVE_GROUP = "serving.kserve.io"
KSERVE_VERSION = "v1beta1"
KSERVE_PLURAL = "inferenceservices"


def load_kube_config() -> None:
    """Load Kubernetes configuration from default locations.

    Tries in-cluster config first, then falls back to kubeconfig file.
    """
    try:
        config.load_incluster_config()
        logger.info("Loaded in-cluster Kubernetes config")
    except config.ConfigException:
        config.load_kube_config()
        logger.info("Loaded Kubernetes config from kubeconfig file")


def get_custom_api() -> client.CustomObjectsApi:
    """Get a Kubernetes CustomObjectsApi client."""
    return client.CustomObjectsApi()


def apply_inference_service(
    manifest: Dict[str, Any], namespace: str
) -> Dict[str, Any]:
    """Create or update an InferenceService resource.

    Args:
        manifest: InferenceService manifest as a dict.
        namespace: Kubernetes namespace.

    Returns:
        The API response as a dict.
    """
    api = get_custom_api()
    name = manifest["metadata"]["name"]

    try:
        existing = api.get_namespaced_custom_object(
            group=KSERVE_GROUP,
            version=KSERVE_VERSION,
            namespace=namespace,
            plural=KSERVE_PLURAL,
            name=name,
        )
        manifest["metadata"]["resourceVersion"] = existing["metadata"][
            "resourceVersion"
        ]
        result = api.replace_namespaced_custom_object(
            group=KSERVE_GROUP,
            version=KSERVE_VERSION,
            namespace=namespace,
            plural=KSERVE_PLURAL,
            name=name,
            body=manifest,
        )
        logger.info("Updated InferenceService %s/%s", namespace, name)
        return result
    except ApiException as e:
        if e.status == 404:
            result = api.create_namespaced_custom_object(
                group=KSERVE_GROUP,
                version=KSERVE_VERSION,
                namespace=namespace,
                plural=KSERVE_PLURAL,
                body=manifest,
            )
            logger.info("Created InferenceService %s/%s", namespace, name)
            return result
        raise


def get_inference_service(name: str, namespace: str) -> Dict[str, Any]:
    """Get an InferenceService resource.

    Args:
        name: InferenceService name.
        namespace: Kubernetes namespace.

    Returns:
        The InferenceService resource as a dict.
    """
    api = get_custom_api()
    return api.get_namespaced_custom_object(
        group=KSERVE_GROUP,
        version=KSERVE_VERSION,
        namespace=namespace,
        plural=KSERVE_PLURAL,
        name=name,
    )


def wait_for_ready(
    name: str, namespace: str, timeout_seconds: int = 600, poll_interval: int = 10
) -> Dict[str, Any]:
    """Wait for an InferenceService to become ready.

    Args:
        name: InferenceService name.
        namespace: Kubernetes namespace.
        timeout_seconds: Maximum time to wait.
        poll_interval: Seconds between status checks.

    Returns:
        The ready InferenceService resource.

    Raises:
        TimeoutError: If the service does not become ready within the timeout.
    """
    logger.info(
        "Waiting for InferenceService %s/%s to become ready (timeout=%ds)",
        namespace,
        name,
        timeout_seconds,
    )
    deadline = time.time() + timeout_seconds

    while time.time() < deadline:
        try:
            isvc = get_inference_service(name, namespace)
            conditions = isvc.get("status", {}).get("conditions", [])
            for condition in conditions:
                if condition.get("type") == "Ready" and condition.get("status") == "True":
                    logger.info("InferenceService %s/%s is ready", namespace, name)
                    return isvc
            ready_status = next(
                (c["status"] for c in conditions if c.get("type") == "Ready"),
                "Unknown",
            )
            logger.info(
                "InferenceService %s/%s not ready yet (Ready=%s), retrying...",
                namespace,
                name,
                ready_status,
            )
        except ApiException as e:
            logger.warning("Error checking status: %s", e.reason)

        time.sleep(poll_interval)

    raise TimeoutError(
        f"InferenceService {namespace}/{name} did not become ready "
        f"within {timeout_seconds}s"
    )


def get_traffic_status(name: str, namespace: str) -> Tuple[Optional[int], Optional[int]]:
    """Get the current traffic split for an InferenceService.

    Args:
        name: InferenceService name.
        namespace: Kubernetes namespace.

    Returns:
        Tuple of (latest_traffic_percent, previous_traffic_percent).
        Either may be None if not available.
    """
    isvc = get_inference_service(name, namespace)
    status = isvc.get("status", {})
    components = status.get("components", {})
    predictor = components.get("predictor", {})

    latest_pct = predictor.get("traffic", {}).get("latestRevision")
    prev_pct = predictor.get("traffic", {}).get("previousRevision")

    # Also try the top-level fields used in some KServe versions
    if latest_pct is None:
        latest_pct = status.get("traffic", [{}])[0].get("percent") if status.get("traffic") else None

    return latest_pct, prev_pct


def get_service_url(name: str, namespace: str) -> Optional[str]:
    """Get the external URL for an InferenceService.

    Args:
        name: InferenceService name.
        namespace: Kubernetes namespace.

    Returns:
        The service URL, or None if not available.
    """
    isvc = get_inference_service(name, namespace)
    return isvc.get("status", {}).get("url")


def get_revision_info(name: str, namespace: str) -> Dict[str, Optional[str]]:
    """Get revision tracking information for an InferenceService.

    Args:
        name: InferenceService name.
        namespace: Kubernetes namespace.

    Returns:
        Dict with keys: latestReadyRevision, latestCreatedRevision,
        latestRolledoutRevision, previousRolledoutRevision.
    """
    isvc = get_inference_service(name, namespace)
    predictor = isvc.get("status", {}).get("components", {}).get("predictor", {})
    return {
        "latestReadyRevision": predictor.get("latestReadyRevision"),
        "latestCreatedRevision": predictor.get("latestCreatedRevision"),
        "latestRolledoutRevision": predictor.get("latestRolledoutRevision"),
        "previousRolledoutRevision": predictor.get("previousRolledoutRevision"),
    }
