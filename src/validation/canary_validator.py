"""Canary validation through traffic testing and metrics analysis.

Sends test prediction requests to the InferenceService and analyzes
response quality to determine whether the canary model is performing
acceptably.
"""

import json
import logging
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Results from a canary validation run.

    Attributes:
        total_requests: Total number of requests sent.
        successful_requests: Number of requests that returned 200.
        failed_requests: Number of requests that returned errors.
        error_rate: Fraction of failed requests (0.0 - 1.0).
        latencies_ms: List of response latencies in milliseconds.
        mean_latency_ms: Mean response latency in ms.
        p95_latency_ms: 95th percentile latency in ms.
        passed: Whether the validation passed all SLO checks.
        failure_reasons: List of reasons if validation failed.
    """

    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    error_rate: float = 0.0
    latencies_ms: List[float] = field(default_factory=list)
    mean_latency_ms: float = 0.0
    p95_latency_ms: float = 0.0
    passed: bool = True
    failure_reasons: List[str] = field(default_factory=list)


def load_input_data(input_file: str) -> Dict[str, Any]:
    """Load prediction input data from a JSON file.

    Args:
        input_file: Path to the input JSON file.

    Returns:
        Parsed JSON data as a dict.

    Raises:
        FileNotFoundError: If the input file does not exist.
    """
    path = Path(input_file)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {input_file}")

    with open(path) as f:
        return json.load(f)


def send_prediction(
    url: str,
    input_data: Dict[str, Any],
    host_header: Optional[str] = None,
    timeout_seconds: int = 30,
) -> Dict[str, Any]:
    """Send a single prediction request.

    Args:
        url: Full prediction URL.
        input_data: Request body as a dict.
        host_header: Optional Host header for Knative routing.
        timeout_seconds: Request timeout.

    Returns:
        Dict with keys: status_code, latency_ms, response_body, error.
    """
    headers = {"Content-Type": "application/json"}
    if host_header:
        headers["Host"] = host_header

    start = time.time()
    try:
        resp = requests.post(
            url, json=input_data, headers=headers, timeout=timeout_seconds
        )
        latency_ms = (time.time() - start) * 1000
        return {
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "response_body": resp.text,
            "error": None,
        }
    except requests.RequestException as e:
        latency_ms = (time.time() - start) * 1000
        return {
            "status_code": 0,
            "latency_ms": latency_ms,
            "response_body": None,
            "error": str(e),
        }


def validate_canary(
    ingress_url: str,
    model_name: str,
    input_data: Dict[str, Any],
    host_header: Optional[str] = None,
    num_requests: int = 20,
    max_error_rate: float = 0.05,
    max_latency_p95_ms: float = 1000.0,
) -> ValidationResult:
    """Run validation against the canary deployment.

    Sends multiple prediction requests and evaluates the results against
    the provided SLO thresholds.

    Args:
        ingress_url: Base URL of the ingress gateway (e.g., http://localhost:8080).
        model_name: Model name for the prediction path.
        input_data: Prediction request body.
        host_header: Optional Host header for routing.
        num_requests: Number of requests to send.
        max_error_rate: Maximum acceptable error rate.
        max_latency_p95_ms: Maximum acceptable p95 latency.

    Returns:
        ValidationResult with aggregated metrics and pass/fail status.
    """
    predict_url = f"{ingress_url.rstrip('/')}/v1/models/{model_name}:predict"
    logger.info(
        "Starting canary validation: %d requests to %s", num_requests, predict_url
    )

    result = ValidationResult()
    result.total_requests = num_requests

    for i in range(num_requests):
        resp = send_prediction(predict_url, input_data, host_header)
        result.latencies_ms.append(resp["latency_ms"])

        if resp["error"] is not None or resp["status_code"] != 200:
            result.failed_requests += 1
            logger.debug(
                "Request %d/%d failed: status=%s error=%s",
                i + 1,
                num_requests,
                resp["status_code"],
                resp["error"],
            )
        else:
            result.successful_requests += 1

    # Calculate metrics
    if result.total_requests > 0:
        result.error_rate = result.failed_requests / result.total_requests

    if result.latencies_ms:
        result.mean_latency_ms = statistics.mean(result.latencies_ms)
        sorted_latencies = sorted(result.latencies_ms)
        p95_idx = int(len(sorted_latencies) * 0.95)
        result.p95_latency_ms = sorted_latencies[min(p95_idx, len(sorted_latencies) - 1)]

    # Evaluate SLOs
    if result.error_rate > max_error_rate:
        result.passed = False
        result.failure_reasons.append(
            f"Error rate {result.error_rate:.2%} exceeds threshold {max_error_rate:.2%}"
        )

    if result.p95_latency_ms > max_latency_p95_ms:
        result.passed = False
        result.failure_reasons.append(
            f"P95 latency {result.p95_latency_ms:.1f}ms exceeds threshold {max_latency_p95_ms:.1f}ms"
        )

    logger.info(
        "Validation complete: %d/%d successful, error_rate=%.2f%%, "
        "mean_latency=%.1fms, p95_latency=%.1fms, passed=%s",
        result.successful_requests,
        result.total_requests,
        result.error_rate * 100,
        result.mean_latency_ms,
        result.p95_latency_ms,
        result.passed,
    )

    return result


def validate_tag_routing(
    ingress_url: str,
    model_name: str,
    namespace: str,
    input_data: Dict[str, Any],
) -> Dict[str, bool]:
    """Validate tag-based routing to specific revisions.

    When tag-based routing is enabled, KServe creates tagged routes:
      - ``latest-<name>-predictor-default.<namespace>...`` -> canary revision
      - ``prev-<name>-predictor-default.<namespace>...`` -> stable revision

    Args:
        ingress_url: Base ingress URL.
        model_name: InferenceService name.
        namespace: Kubernetes namespace.
        input_data: Prediction request body.

    Returns:
        Dict with 'latest_reachable' and 'prev_reachable' booleans.
    """
    results = {}
    predict_path = f"/v1/models/{model_name}:predict"

    for tag in ["latest", "prev"]:
        host = f"{tag}-{model_name}-predictor-default.{namespace}.example.com"
        url = f"{ingress_url.rstrip('/')}{predict_path}"
        resp = send_prediction(url, input_data, host_header=host)
        reachable = resp["status_code"] == 200
        results[f"{tag}_reachable"] = reachable
        logger.info(
            "Tag routing check: tag=%s host=%s reachable=%s status=%s",
            tag,
            host,
            reachable,
            resp["status_code"],
        )

    return results
