"""Tests for configuration loading and validation."""

import os
import tempfile

import pytest
import yaml

from src.utils.config import RolloutConfig, load_config


class TestRolloutConfig:
    def test_valid_config(self):
        config = RolloutConfig(
            name="test",
            namespace="default",
            framework="sklearn",
            initial_storage_uri="gs://bucket/v1",
            canary_storage_uri="gs://bucket/v2",
        )
        assert config.name == "test"
        assert config.initial_canary_percent == 10

    def test_empty_name_raises(self):
        with pytest.raises(ValueError, match="name must not be empty"):
            RolloutConfig(
                name="",
                namespace="default",
                framework="sklearn",
                initial_storage_uri="gs://bucket/v1",
                canary_storage_uri="gs://bucket/v2",
            )

    def test_invalid_canary_percent(self):
        with pytest.raises(ValueError, match="initial_canary_percent"):
            RolloutConfig(
                name="test",
                namespace="default",
                framework="sklearn",
                initial_storage_uri="gs://bucket/v1",
                canary_storage_uri="gs://bucket/v2",
                initial_canary_percent=0,
            )

    def test_unsorted_increments(self):
        with pytest.raises(ValueError, match="ascending order"):
            RolloutConfig(
                name="test",
                namespace="default",
                framework="sklearn",
                initial_storage_uri="gs://bucket/v1",
                canary_storage_uri="gs://bucket/v2",
                traffic_increments=[50, 25, 100],
            )


class TestLoadConfig:
    def test_load_valid_yaml(self):
        data = {
            "inference_service": {"name": "test-model", "namespace": "prod"},
            "initial_model": {
                "framework": "tensorflow",
                "storage_uri": "gs://bucket/v1",
            },
            "canary_model": {"storage_uri": "gs://bucket/v2"},
            "rollout": {"initial_canary_percent": 20},
        }
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            yaml.dump(data, f)
            f.flush()
            config = load_config(f.name)

        os.unlink(f.name)
        assert config.name == "test-model"
        assert config.namespace == "prod"
        assert config.initial_canary_percent == 20

    def test_load_missing_file(self):
        with pytest.raises(FileNotFoundError):
            load_config("/nonexistent/path.yaml")
