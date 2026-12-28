# SmartGrid AI

[![CI](https://github.com/ishani1813/smartgrid-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/ishani1813/smartgrid-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A full-stack smart-grid monitoring and forecasting application. The system ingests simulated smart-meter readings, processes them through Kafka, stores telemetry in PostgreSQL, detects unusual consumption, and serves demand forecasts through a FastAPI API and React dashboard.

The repository includes a local development stack and deployment assets for containerized and Kubernetes-based environments. AWS infrastructure is described and partially provisioned as Terraform code; it has **not** been deployed to an AWS account.

## Application preview

![SmartGrid AI application demo](docs/screenshots/demo.gif)


## Overview

The local data path is:

```text
Meter simulator
      |
      v
 Apache Kafka
      |
      v
 Stream consumer -----> PostgreSQL <----- FastAPI
      |                     |                |
      |                     |                +---- REST API
      |                     |                +---- Forecast service
      |                     |                +---- Grid copilot
      |                     |
      +-- rolling z-score   +---- React dashboard
          alerting

Airflow DAGs support scheduled data preparation, anomaly scoring,
and model retraining. Model artifacts can be published to and retrieved
from S3 when the corresponding AWS settings and permissions are configured.
```

## Capabilities

- **Streaming ingestion:** simulated smart-meter readings are published to Kafka and persisted to PostgreSQL by a consumer.
- **Online alerting:** a rolling z-score check flags sharp consumption changes in the streaming path.
- **Demand forecasting:** an LSTM forecasting pipeline includes chronological train/validation handling and a seasonal baseline fallback.
- **Batch anomaly detection:** an IsolationForest detector supports offline evaluation and scheduled scoring.
- **API:** FastAPI exposes readings, forecast, alert, health, and copilot endpoints.
- **Dashboard:** a responsive React interface presents consumption, regional activity, forecasts, and alerts.
- **Copilot:** an optional Gemini-backed assistant receives application data as context; configure an API key to enable model requests.
- **Model operations:** Airflow DAGs support retraining, and S3 integration supports versioned model-artifact distribution.
- **Observability:** Prometheus metrics and Kubernetes monitoring resources are included.
- **Deployment:** Docker Compose, Kubernetes manifests, a Helm chart, and Terraform AWS foundation are maintained in the repository.

## Implementation status

The distinction between implemented code, local execution, and cloud deployment is important.

| Component | Status |
|---|---|
| FastAPI backend and React dashboard | Implemented; run locally with Docker Compose |
| Kafka producer/consumer and PostgreSQL persistence | Implemented; exercised by the local Compose stack |
| LSTM training and forecast evaluation | Implemented; train artifacts locally before using the trained model |
| IsolationForest anomaly detector | Implemented with evaluation scripts and tests |
| Airflow retraining DAGs | Implemented; Airflow is a separate deployment and is not started by the default Compose stack |
| Gemini copilot | Implemented; requires a user-provided API key |
| S3 model artifact integration | Implemented in application/orchestration code; requires AWS bucket and IAM configuration |
| Kubernetes manifests and Helm chart | Deployment definitions are included; they have not been applied to a live cluster as part of this repository's CI |
| Prometheus/Grafana resources | Configuration is included; a running monitoring environment requires deployment and configuration |
| Terraform AWS foundation | Defines networking, EKS, ECR, and model-artifact storage resources; not applied to AWS |
| Power BI | Dashboard integration is documented as a specification; a Power BI report file is not included |

## Technology stack

| Area | Technologies |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy |
| Frontend | React, Vite, JavaScript |
| Streaming | Apache Kafka, Zookeeper |
| Database | PostgreSQL |
| Machine learning | TensorFlow/Keras, scikit-learn |
| Orchestration | Apache Airflow |
| Containers | Docker, Docker Compose |
| Platform | Kubernetes, Helm |
| Infrastructure as code | Terraform, AWS provider |
| Cloud integrations | Amazon EKS, ECR, S3, IAM |
| Observability | Prometheus, Grafana |
| CI | GitHub Actions |

## Run locally

### Prerequisites

- Docker Engine
- Docker Compose plugin
- Git

### Start the application

```bash
git clone https://github.com/ishani1813/smartgrid-ai.git
cd smartgrid-ai
cp .env.example .env
```

Add a `GEMINI_API_KEY` to `.env` only if you want to use the copilot. The application can be run without it.

The forecasting model artifact is intentionally not committed to Git. To train the central-region model before starting the stack:

```bash
docker run --rm \
  -v "$(pwd)/ml/forecasting:/app" \
  -w /app \
  python:3.11-slim \
  bash -c "pip install -r requirements.txt && python train.py --region central --epochs 15"
```

Start the services:

```bash
docker compose up --build
```

The main local endpoints are:

| Service | Address |
|---|---|
| Web dashboard | http://localhost:5173 |
| API | http://localhost:8010 |
| Interactive API documentation | http://localhost:8010/docs |
| PostgreSQL | localhost:5433 |

Allow a short period for the meter simulator to publish readings and for the consumer to populate the database.

### Hosted demo mode

The repository also includes a Render deployment definition in `render.yaml`. The hosted demo uses `DEMO_MODE=true` to generate sample readings directly for the application database. This avoids relying on continuously running Kafka and Zookeeper services on a free hosting tier. The default local Compose workflow uses the Kafka ingestion path instead.

## Model training and evaluation

Train the forecasting model:

```bash
cd ml/forecasting
pip install -r requirements.txt
python train.py --region central --epochs 15
python eval_forecast.py --region central
```

Evaluate the anomaly detector:

```bash
pip install -r ml/anomaly_detection/requirements.txt
python ml/anomaly_detection/eval_anomaly.py
```

The forecasting requirements currently target Python versions supported by the TensorFlow release in use. If your host Python version is unsupported, run the training command in a compatible Python container as shown in the local setup section.

## Tests and validation

Install the test and backend dependencies, then run the test suite:

```bash
pip install -r tests/requirements.txt
pip install -r ml/anomaly_detection/requirements.txt
pip install -r backend/requirements.txt
pytest tests/ -v
```

The GitHub Actions workflow also validates the Compose configuration, builds application images, and runs the repository's configured checks, including Terraform formatting and validation.

## Deployment resources

Deployment assets are organized under `infrastructure/`:

| Path | Purpose |
|---|---|
| `infrastructure/docker/` | Docker-related configuration, including PostgreSQL initialization |
| `infrastructure/kubernetes/` | Kubernetes Deployments, Services, autoscaling, ingress, and monitoring resources |
| `infrastructure/helm/smartgrid-ai/` | Parameterized Helm chart with development and production values |
| `infrastructure/terraform/` | Terraform AWS foundation for networking, EKS, ECR, and S3 model artifacts |
| `infrastructure/aws/` | AWS architecture and operational notes |

Start with the [system architecture](docs/architecture.md) for the local data flow, AWS deployment target, identity boundaries, and release process.

Read the relevant deployment guide before applying resources:

- [Kubernetes deployment](infrastructure/kubernetes/README.md)
- [Helm chart and values](infrastructure/helm/smartgrid-ai/README.md)
- [Terraform AWS foundation](infrastructure/terraform/README.md)
- [AWS architecture notes](infrastructure/aws/README.md)

### Validate deployment configuration without AWS

You can validate the infrastructure and deployment definitions without an AWS account,
AWS credentials, a payment method, or creating cloud resources:

```bash
# From the repository root
docker compose config --quiet
helm lint infrastructure/helm/smartgrid-ai
helm template smartgrid infrastructure/helm/smartgrid-ai \
  --namespace smartgrid \
  --values infrastructure/helm/smartgrid-ai/values-dev.yaml

terraform -chdir=infrastructure/terraform fmt -check -recursive
terraform -chdir=infrastructure/terraform init -backend=false -input=false
terraform -chdir=infrastructure/terraform validate
```

Terraform initialization downloads the required providers and modules; with
`-backend=false`, it does not connect to or create a remote state backend.
These commands validate configuration only. They do not provision AWS resources
or incur AWS infrastructure charges. Docker image builds and local containers
still use your computer's resources.

An actual AWS deployment is optional and is a separate, potentially billable
activity. Do not run `terraform plan` or `terraform apply` as part of this
local-only workflow. If you later choose to deploy, first configure a secured
remote state backend, review the region, CIDR ranges, access configuration,
and AWS cost estimate, and obtain explicit approval before applying anything.

## Repository layout

```text
smartgrid-ai/
├── airflow/                 # Scheduled model and data workflows
├── backend/                 # FastAPI application and service logic
├── frontend/                # React dashboard
├── infrastructure/
│   ├── aws/                 # Cloud architecture documentation
│   ├── docker/              # Container support files
│   ├── helm/                # Helm chart
│   ├── kubernetes/          # Kubernetes manifests
│   └── terraform/           # AWS infrastructure as code
├── kafka/                   # Meter producer and stream consumer
├── llm/                     # Copilot prompts and configuration
├── ml/
│   ├── anomaly_detection/   # Batch anomaly detection and evaluation
│   └── forecasting/        # LSTM training and forecast evaluation
├── powerbi/                 # BI integration specification
├── tests/                   # Automated tests
├── docker-compose.yml
└── render.yaml
```

## Engineering notes

- **Streaming and batch detection serve different purposes.** The consumer applies a lightweight rolling z-score check during ingestion. The IsolationForest pipeline is intended for a separate batch analysis workflow.
- **Forecast availability does not depend on a trained artifact being present.** The forecasting service has a seasonal fallback so the API can still return a forecast before a model has been trained or distributed.
- **Model evaluation uses chronological data splits.** Forecast preprocessing is fitted on training data rather than the held-out period, reducing temporal leakage.
- **Kafka persistence and offset handling are coordinated.** Consumer offsets are committed after the database transaction succeeds. This provides at-least-once processing; downstream writes should account for possible replay after a failure.
- **Cloud resources are not implied by infrastructure code.** Terraform, Kubernetes, and Helm files describe deployment configurations. They only create or change resources when an operator applies them to a configured environment.

## License

This project is licensed under the [MIT License](LICENSE).
