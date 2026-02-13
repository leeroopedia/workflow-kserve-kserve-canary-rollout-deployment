# KServe Canary Rollout Deployment

> Safely roll out new ML model versions using progressive canary traffic splitting, automated validation, and one-command promotion or rollback on KServe.

## Overview

### What is this?

A toolkit for performing canary deployments of machine learning models served by [KServe](https://kserve.github.io/website/). Instead of replacing a production model all at once, this workflow gradually shifts traffic from the current stable model to a new version, validates the new version under real traffic, and provides instant rollback if anything goes wrong.

### Why use this?

Deploying a new model version directly to production is risky — a regression in accuracy, increased latency, or unexpected errors could impact all users immediately. Canary rollouts solve this by:

- Limiting blast radius: only a small percentage of traffic hits the new model initially
- Providing automated validation with configurable SLO thresholds (error rate, latency)
- Enabling instant rollback with a single command if the canary underperforms
- Supporting gradual traffic ramps (e.g., 10% → 25% → 50% → 100%)

### When to use this?

Use this workflow when you need to:

- Update a production KServe InferenceService with a new model version
- Validate model quality under real traffic before full promotion
- Maintain zero-downtime deployments with rollback capability

**Example use cases:**

- Rolling out a retrained image classification model with updated weights
- Deploying a new version of a fraud detection model during business hours
- A/B testing two model versions with controlled traffic percentages
- Gradual migration from one model framework to another (e.g., TensorFlow to PyTorch)

---

## Quick Start

### Prerequisites

- Python 3.10+
- A Kubernetes cluster with [KServe installed](https://kserve.github.io/website/docs/admin/serverless/serverless/)
- `kubectl` configured to access the cluster
- Istio ingress gateway accessible (for prediction requests)

### Installation

```bash
git clone https://github.com/leeroopedia/workflow-kserve-kserve-canary-rollout-deployment.git
cd workflow-kserve-kserve-canary-rollout-deployment
pip install -r requirements.txt
```

### Basic Usage

**Generate manifests** (no cluster required):

```bash
python scripts/generate_manifests.py --config config/default.yaml --output-dir manifests/
```

**Run the full automated rollout** (requires cluster access):

```bash
python scripts/run_rollout.py --config config/default.yaml --auto-promote
```

**Validate an existing canary deployment**:

```bash
python scripts/validate_canary.py \
  --ingress-url http://localhost:8080 \
  --model my-model \
  --input-file examples/iris_input.json \
  --num-requests 50
```

---

## Project Structure

```
workflow-kserve-kserve-canary-rollout-deployment/
├── README.md
├── requirements.txt
├── .gitignore
├── config/
│   └── default.yaml              # Rollout configuration (model URIs, traffic strategy, SLOs)
├── src/
│   ├── __init__.py
│   ├── manifests/
│   │   ├── __init__.py
│   │   └── inference_service.py  # InferenceService YAML manifest generation
│   ├── rollout/
│   │   ├── __init__.py
│   │   └── canary_rollout.py     # Five-step rollout orchestrator
│   ├── validation/
│   │   ├── __init__.py
│   │   └── canary_validator.py   # Traffic testing and SLO validation
│   └── utils/
│       ├── __init__.py
│       ├── config.py             # Configuration loading and validation
│       └── k8s.py                # Kubernetes/KServe client utilities
├── scripts/
│   ├── run_rollout.py            # Main entry point: full automated rollout
│   ├── generate_manifests.py     # Generate YAML manifests for manual apply
│   ├── validate_canary.py        # Standalone canary validation
│   └── check_status.py           # Check current InferenceService status
├── tests/
│   ├── __init__.py
│   ├── test_config.py
│   ├── test_manifests.py
│   └── test_validation.py
└── examples/
    ├── input.json                # TensorFlow flowers prediction input
    └── iris_input.json           # Sklearn iris prediction input
```

**Why this structure?** The repository separates concerns into four areas: manifest generation (`src/manifests/`), rollout orchestration (`src/rollout/`), canary validation (`src/validation/`), and shared utilities (`src/utils/`). This mirrors the workflow stages and makes it straightforward to use individual components independently — for example, generating manifests without running the full rollout, or validating a canary deployed through another tool.

---

## Configuration

All rollout parameters are defined in a single YAML configuration file. See `config/default.yaml` for the full template.

### Key Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| `inference_service.name` | InferenceService resource name | `my-model` |
| `inference_service.namespace` | Kubernetes namespace | `default` |
| `initial_model.framework` | Model framework (tensorflow, sklearn, pytorch, xgboost) | `tensorflow` |
| `initial_model.storage_uri` | Storage URI for the stable model | `gs://kfserving-examples/models/tensorflow/flowers` |
| `canary_model.storage_uri` | Storage URI for the canary model | `gs://kfserving-examples/models/tensorflow/flowers-2` |
| `rollout.initial_canary_percent` | Starting traffic percentage for canary | `10` |
| `rollout.traffic_increments` | Traffic ramp schedule | `[10, 25, 50, 75, 100]` |
| `rollout.enable_tag_routing` | Enable direct canary/stable access via tagged URLs | `true` |
| `validation.num_requests` | Number of test requests per validation round | `20` |
| `validation.max_error_rate` | Maximum acceptable error rate (0.0–1.0) | `0.05` |
| `validation.max_latency_p95_ms` | Maximum acceptable p95 latency (ms) | `1000` |

---

## Detailed Usage

### Step-by-Step Guide

The canary rollout follows five steps, matching the KServe canary deployment pattern:

#### Step 1: Deploy the initial model

```bash
# Via the automated workflow:
python scripts/run_rollout.py --config config/default.yaml

# Or manually:
python scripts/generate_manifests.py --config config/default.yaml
kubectl apply -f generated_manifests/01-initial-deployment.yaml
kubectl wait --for=condition=Ready isvc/my-model --timeout=600s
```

This creates the InferenceService with the initial model version serving 100% of traffic.

#### Step 2: Deploy canary with traffic split

The canary model is deployed alongside the stable model with a configured traffic percentage (default 10%):

```bash
kubectl apply -f generated_manifests/02-canary-deployment.yaml
```

Verify the traffic split:

```bash
kubectl get isvc my-model
# NAME       URL                                  READY  PREV  LATEST  AGE
# my-model   http://my-model.default.example.com  True   90    10      5m
```

#### Step 3: Validate the canary

Send test requests and check error rates and latency:

```bash
python scripts/validate_canary.py \
  --ingress-url http://${INGRESS_HOST}:${INGRESS_PORT} \
  --model my-model \
  --host my-model.default.example.com \
  --input-file examples/input.json \
  --num-requests 50
```

With tag-based routing enabled, you can also test specific revisions directly:

```bash
# Test canary only
curl -H "Host: latest-my-model-predictor-default.default.example.com" \
  http://${INGRESS_HOST}:${INGRESS_PORT}/v1/models/my-model:predict -d @examples/input.json

# Test stable only
curl -H "Host: prev-my-model-predictor-default.default.example.com" \
  http://${INGRESS_HOST}:${INGRESS_PORT}/v1/models/my-model:predict -d @examples/input.json
```

#### Step 4: Increase traffic gradually

```bash
kubectl apply -f generated_manifests/02-canary-traffic-50pct.yaml
# Re-validate at each increment
python scripts/validate_canary.py --ingress-url http://${INGRESS_HOST}:${INGRESS_PORT} --model my-model
```

#### Step 5: Promote or rollback

```bash
# Promote canary to production (100% traffic to new model)
kubectl apply -f generated_manifests/03-promotion.yaml

# OR rollback to previous stable model
kubectl apply -f generated_manifests/04-rollback.yaml
```

### Advanced Options

**Automated end-to-end rollout with auto-promotion:**

```bash
python scripts/run_rollout.py \
  --config config/default.yaml \
  --ingress-url http://istio-ingressgateway.istio-system:80 \
  --auto-promote \
  --wait-timeout 900
```

**Check current deployment status:**

```bash
python scripts/check_status.py --name my-model --namespace default
python scripts/check_status.py --name my-model --json
```

---

## Development

### Running Tests

```bash
pip install pytest
pytest tests/ -v
```

### Code Style

The project uses type hints throughout. To check types:

```bash
pip install mypy
mypy src/ scripts/
```

---

## How It Works

KServe manages canary rollouts through its `canaryTrafficPercent` field on the InferenceService spec. When this field is set:

1. **Knative creates a new revision** for the updated model
2. **Traffic is split** between the previous stable revision and the new canary revision according to the percentage
3. **Tag-based routing** (when enabled via annotation) allows direct access to specific revisions through tagged hostnames
4. **Promotion** removes `canaryTrafficPercent`, making the canary the new stable revision
5. **Rollback** sets `canaryTrafficPercent: 0`, pinning all traffic to the previous stable revision

The traffic splitting logic is implemented in the [KServe Knative reconciler](https://github.com/kserve/kserve/blob/master/pkg/controller/v1beta1/inferenceservice/reconcilers/knative/ksvc_reconciler.go), which configures Knative Service traffic targets based on the `CanaryTrafficPercent` field from the `ComponentExtensionSpec`.

---

## References

- [KServe Documentation](https://kserve.github.io/website/)
- [KServe Canary Rollout Guide](https://kserve.github.io/website/docs/modelserving/v1beta1/rollout/canary)
- [KServe GitHub Repository](https://github.com/kserve/kserve)
- [Knative Traffic Management](https://knative.dev/docs/serving/traffic-management/)

---

## License

This project is provided under the Apache License 2.0, consistent with the KServe project.
