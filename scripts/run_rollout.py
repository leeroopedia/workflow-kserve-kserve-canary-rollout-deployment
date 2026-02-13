#!/usr/bin/env python3
"""Run a canary rollout deployment for a KServe InferenceService.

Orchestrates the full five-step canary rollout workflow:
  1. Deploy the initial model version
  2. Update with canary traffic split
  3. Validate canary under partial traffic
  4. Gradually increase canary traffic
  5. Promote or rollback

Usage:
    python scripts/run_rollout.py --config config/default.yaml
    python scripts/run_rollout.py --config config/default.yaml --auto-promote
    python scripts/run_rollout.py --help
"""

import argparse
import logging
import sys

from src.rollout.canary_rollout import CanaryRollout
from src.utils.config import load_config
from src.utils.k8s import load_kube_config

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
        "--config",
        type=str,
        default="config/default.yaml",
        help="Path to the rollout configuration YAML file.",
    )
    parser.add_argument(
        "--ingress-url",
        type=str,
        default="http://localhost:8080",
        help="Base URL of the Istio ingress gateway.",
    )
    parser.add_argument(
        "--auto-promote",
        action="store_true",
        help="Automatically promote after successful validation at each traffic level.",
    )
    parser.add_argument(
        "--wait-timeout",
        type=int,
        default=600,
        help="Seconds to wait for InferenceService readiness (default: 600).",
    )
    args = parser.parse_args()

    logger.info("Loading configuration from %s", args.config)
    config = load_config(args.config)

    logger.info("Connecting to Kubernetes cluster...")
    load_kube_config()

    rollout = CanaryRollout(
        config=config,
        ingress_url=args.ingress_url,
        wait_timeout=args.wait_timeout,
    )

    success = rollout.run_full_rollout(auto_promote=args.auto_promote)

    if success:
        logger.info("Canary rollout completed successfully!")
        sys.exit(0)
    else:
        logger.error("Canary rollout failed, rolled back to stable.")
        sys.exit(1)


if __name__ == "__main__":
    main()
