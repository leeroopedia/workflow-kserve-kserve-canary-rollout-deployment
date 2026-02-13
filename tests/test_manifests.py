"""Tests for InferenceService manifest generation."""

import yaml

from src.manifests.inference_service import (
    build_canary_manifest,
    build_initial_manifest,
    build_promotion_manifest,
    build_rollback_manifest,
    manifest_to_yaml,
)
from src.utils.config import RolloutConfig


def _make_config(**overrides) -> RolloutConfig:
    defaults = dict(
        name="test-model",
        namespace="test-ns",
        framework="tensorflow",
        initial_storage_uri="gs://bucket/models/v1",
        canary_storage_uri="gs://bucket/models/v2",
    )
    defaults.update(overrides)
    return RolloutConfig(**defaults)


class TestInitialManifest:
    def test_basic_structure(self):
        config = _make_config()
        manifest = build_initial_manifest(config)

        assert manifest["apiVersion"] == "serving.kserve.io/v1beta1"
        assert manifest["kind"] == "InferenceService"
        assert manifest["metadata"]["name"] == "test-model"
        assert manifest["metadata"]["namespace"] == "test-ns"

    def test_no_canary_traffic(self):
        config = _make_config()
        manifest = build_initial_manifest(config)
        predictor = manifest["spec"]["predictor"]

        assert "canaryTrafficPercent" not in predictor

    def test_storage_uri(self):
        config = _make_config()
        manifest = build_initial_manifest(config)
        model = manifest["spec"]["predictor"]["model"]

        assert model["storageUri"] == "gs://bucket/models/v1"
        assert model["modelFormat"]["name"] == "tensorflow"

    def test_tag_routing_annotation(self):
        config = _make_config(enable_tag_routing=True)
        manifest = build_initial_manifest(config)

        assert (
            manifest["metadata"]["annotations"][
                "serving.kserve.io/enable-tag-routing"
            ]
            == "true"
        )

    def test_no_tag_routing(self):
        config = _make_config(enable_tag_routing=False)
        manifest = build_initial_manifest(config)

        assert "annotations" not in manifest["metadata"]

    def test_service_account(self):
        config = _make_config(service_account_name="my-sa")
        manifest = build_initial_manifest(config)

        assert manifest["spec"]["predictor"]["serviceAccountName"] == "my-sa"


class TestCanaryManifest:
    def test_canary_traffic_percent(self):
        config = _make_config(initial_canary_percent=10)
        manifest = build_canary_manifest(config)

        assert manifest["spec"]["predictor"]["canaryTrafficPercent"] == 10

    def test_custom_traffic_percent(self):
        config = _make_config()
        manifest = build_canary_manifest(config, traffic_percent=50)

        assert manifest["spec"]["predictor"]["canaryTrafficPercent"] == 50

    def test_canary_storage_uri(self):
        config = _make_config()
        manifest = build_canary_manifest(config)
        model = manifest["spec"]["predictor"]["model"]

        assert model["storageUri"] == "gs://bucket/models/v2"


class TestPromotionManifest:
    def test_no_canary_traffic(self):
        config = _make_config()
        manifest = build_promotion_manifest(config)

        assert "canaryTrafficPercent" not in manifest["spec"]["predictor"]

    def test_uses_canary_uri(self):
        config = _make_config()
        manifest = build_promotion_manifest(config)
        model = manifest["spec"]["predictor"]["model"]

        assert model["storageUri"] == "gs://bucket/models/v2"


class TestRollbackManifest:
    def test_zero_canary_traffic(self):
        config = _make_config()
        manifest = build_rollback_manifest(config)

        assert manifest["spec"]["predictor"]["canaryTrafficPercent"] == 0


class TestManifestToYaml:
    def test_roundtrip(self):
        config = _make_config()
        manifest = build_initial_manifest(config)
        yaml_str = manifest_to_yaml(manifest)
        parsed = yaml.safe_load(yaml_str)

        assert parsed["metadata"]["name"] == "test-model"
        assert parsed["kind"] == "InferenceService"
