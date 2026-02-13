#!/usr/bin/env python3
"""Check the current status of a KServe InferenceService canary deployment.

Displays the current traffic split, revision information, service URL,
and readiness status.

Usage:
    python scripts/check_status.py --name my-model --namespace default
    python scripts/check_status.py --help
"""

import argparse
import json
import logging
import sys

from src.utils.k8s import (
    get_inference_service,
    get_revision_info,
    get_service_url,
    load_kube_config,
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
        "--name",
        type=str,
        required=True,
        help="InferenceService name.",
    )
    parser.add_argument(
        "--namespace",
        type=str,
        default="default",
        help="Kubernetes namespace.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="output_json",
        help="Output full status as JSON.",
    )
    args = parser.parse_args()

    load_kube_config()

    try:
        isvc = get_inference_service(args.name, args.namespace)
    except Exception as e:
        logger.error("Failed to get InferenceService %s/%s: %s", args.namespace, args.name, e)
        sys.exit(1)

    if args.output_json:
        print(json.dumps(isvc.get("status", {}), indent=2))
        return

    status = isvc.get("status", {})
    conditions = status.get("conditions", [])
    url = status.get("url", "N/A")

    ready_condition = next(
        (c for c in conditions if c.get("type") == "Ready"), {}
    )

    revisions = get_revision_info(args.name, args.namespace)

    print(f"\n--- InferenceService: {args.namespace}/{args.name} ---")
    print(f"URL:                         {url}")
    print(f"Ready:                       {ready_condition.get('status', 'Unknown')}")
    print(f"Ready Reason:                {ready_condition.get('reason', 'N/A')}")
    print(f"Latest Ready Revision:       {revisions.get('latestReadyRevision', 'N/A')}")
    print(f"Latest Created Revision:     {revisions.get('latestCreatedRevision', 'N/A')}")
    print(f"Latest Rolled Out Revision:  {revisions.get('latestRolledoutRevision', 'N/A')}")
    print(f"Previous Rolled Out Revision:{revisions.get('previousRolledoutRevision', 'N/A')}")

    # Show traffic split from spec
    spec = isvc.get("spec", {})
    canary_pct = spec.get("predictor", {}).get("canaryTrafficPercent")
    if canary_pct is not None:
        print(f"\nTraffic Split:")
        print(f"  Canary (latest):  {canary_pct}%")
        print(f"  Stable (prev):    {100 - canary_pct}%")
    else:
        print(f"\nTraffic Split:  100% to latest (no canary active)")


if __name__ == "__main__":
    main()
