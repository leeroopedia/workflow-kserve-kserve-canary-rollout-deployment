#!/usr/bin/env python3
"""Generate KServe InferenceService YAML manifests for each rollout stage.

Writes manifest files for inspection or manual kubectl apply without
requiring a live Kubernetes connection.

Usage:
    python scripts/generate_manifests.py --config config/default.yaml
    python scripts/generate_manifests.py --config config/default.yaml --output-dir manifests/
    python scripts/generate_manifests.py --help
"""

import argparse
import logging
from pathlib import Path

from src.manifests.inference_service import (
    build_canary_manifest,
    build_initial_manifest,
    build_promotion_manifest,
    build_rollback_manifest,
    manifest_to_yaml,
)
from src.utils.config import load_config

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
        "--output-dir",
        type=str,
        default="generated_manifests",
        help="Directory to write generated manifests.",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    manifests = {
        "01-initial-deployment.yaml": build_initial_manifest(config),
        "02-canary-deployment.yaml": build_canary_manifest(config),
        "03-promotion.yaml": build_promotion_manifest(config),
        "04-rollback.yaml": build_rollback_manifest(config),
    }

    # Also generate incremental traffic manifests
    for pct in config.traffic_increments:
        filename = f"02-canary-traffic-{pct}pct.yaml"
        manifests[filename] = build_canary_manifest(config, traffic_percent=pct)

    for filename, manifest in manifests.items():
        filepath = output_dir / filename
        filepath.write_text(manifest_to_yaml(manifest))
        logger.info("Written: %s", filepath)

    logger.info(
        "Generated %d manifests in %s/", len(manifests), output_dir
    )
    logger.info(
        "Apply manually with: kubectl apply -f %s/<manifest>.yaml", output_dir
    )


if __name__ == "__main__":
    main()
