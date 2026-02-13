#!/usr/bin/env python3
"""Validate a canary deployment by sending test prediction requests.

Standalone validation script that can be run independently of the full
rollout workflow. Useful for ad-hoc canary testing.

Usage:
    python scripts/validate_canary.py --ingress-url http://localhost:8080 --model my-model
    python scripts/validate_canary.py --config config/default.yaml
    python scripts/validate_canary.py --help
"""

import argparse
import json
import logging
import sys

from src.validation.canary_validator import (
    load_input_data,
    validate_canary,
    validate_tag_routing,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--ingress-url",
        type=str,
        default="http://localhost:8080",
        help="Base URL of the ingress gateway.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="my-model",
        help="InferenceService model name.",
    )
    parser.add_argument(
        "--namespace",
        type=str,
        default="default",
        help="Kubernetes namespace.",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Host header for routing (e.g., my-model.default.example.com).",
    )
    parser.add_argument(
        "--input-file",
        type=str,
        default="examples/input.json",
        help="Path to the prediction input JSON file.",
    )
    parser.add_argument(
        "--num-requests",
        type=int,
        default=20,
        help="Number of test requests to send.",
    )
    parser.add_argument(
        "--max-error-rate",
        type=float,
        default=0.05,
        help="Maximum acceptable error rate (0.0 - 1.0).",
    )
    parser.add_argument(
        "--max-latency-p95",
        type=float,
        default=1000.0,
        help="Maximum acceptable p95 latency in milliseconds.",
    )
    parser.add_argument(
        "--check-tag-routing",
        action="store_true",
        help="Also validate tag-based routing to latest/prev revisions.",
    )
    args = parser.parse_args()

    input_data = load_input_data(args.input_file)

    result = validate_canary(
        ingress_url=args.ingress_url,
        model_name=args.model,
        input_data=input_data,
        host_header=args.host,
        num_requests=args.num_requests,
        max_error_rate=args.max_error_rate,
        max_latency_p95_ms=args.max_latency_p95,
    )

    print("\n--- Validation Results ---")
    print(f"Total requests:     {result.total_requests}")
    print(f"Successful:         {result.successful_requests}")
    print(f"Failed:             {result.failed_requests}")
    print(f"Error rate:         {result.error_rate:.2%}")
    print(f"Mean latency:       {result.mean_latency_ms:.1f} ms")
    print(f"P95 latency:        {result.p95_latency_ms:.1f} ms")
    print(f"Passed:             {result.passed}")

    if result.failure_reasons:
        print(f"Failure reasons:    {', '.join(result.failure_reasons)}")

    if args.check_tag_routing:
        print("\n--- Tag Routing Check ---")
        tag_results = validate_tag_routing(
            ingress_url=args.ingress_url,
            model_name=args.model,
            namespace=args.namespace,
            input_data=input_data,
        )
        for key, val in tag_results.items():
            print(f"  {key}: {val}")

    sys.exit(0 if result.passed else 1)


if __name__ == "__main__":
    main()
