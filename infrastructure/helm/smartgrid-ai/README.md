# SmartGrid AI Helm chart

This chart deploys the backend API, static frontend, Kafka-to-PostgreSQL
consumer, Services, optional AWS ALB Ingress, backend HPA, and optional
model-artifact PVC.

## Prerequisites

- Kubernetes 1.27+ and Helm 3.12+.
- Backend, frontend, and Kafka-consumer images pushed to a registry reachable
  by the cluster. Override the example image repositories and tags for your
  registry; use immutable release tags rather than `latest` in production.
- A pre-created Kubernetes Secret named `smartgrid-secrets` by default,
  containing `DATABASE_URL` and optionally `GEMINI_API_KEY`.
- A reachable Kafka broker. Its address is supplied as the non-secret
  `KAFKA_BOOTSTRAP_SERVERS` ConfigMap value. Configure SASL credentials in
  the Secret if the Kafka cluster requires authentication; the current
  consumer implementation must also be configured for the matching auth mode.
- PostgreSQL and Kafka endpoints supplied by managed services for production.
  This chart deliberately does not install stateful databases or Kafka brokers.
- AWS Load Balancer Controller when using the ALB Ingress.

The `values-dev.yaml` file is a values overlay, not a complete local
dependency stack. It assumes that a reachable PostgreSQL database and Kafka
broker already exist in the target namespace/network. For a laptop workflow,
use the repository's Docker Compose setup instead.

## Install

Development values:
```bash
helm lint infrastructure/helm/smartgrid-ai
helm template smartgrid ./infrastructure/helm/smartgrid-ai -f infrastructure/helm/smartgrid-ai/values-dev.yaml
helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai -n smartgrid --create-namespace -f infrastructure/helm/smartgrid-ai/values-dev.yaml
```

Production values:
```bash
helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai -n smartgrid --create-namespace -f infrastructure/helm/smartgrid-ai/values-prod.yaml --set backend.image.repository=ACCOUNT.dkr.ecr.REGION.amazonaws.com/smartgrid-backend --set frontend.image.repository=ACCOUNT.dkr.ecr.REGION.amazonaws.com/smartgrid-frontend --set dbWriter.image.repository=ACCOUNT.dkr.ecr.REGION.amazonaws.com/smartgrid-kafka-consumer --set ingress.certificateArn=arn:aws:acm:REGION:ACCOUNT:certificate/ID
```

Do not put credentials in values files or command history. Create the
Kubernetes Secret through AWS Secrets Manager + External Secrets Operator
(or another approved secret manager) before installing the chart.

## Model artifact storage limitation

The chart leaves `modelArtifacts.enabled=false` by default. The Airflow DAG
currently writes model artifacts to `MODEL_ARTIFACTS_DIR` on the Airflow
worker filesystem. A PVC mounted by the backend does not automatically make
that directory shared with Amazon MWAA. Therefore, production model publishing
is not end-to-end configured yet.

Before enabling model-backed serving across replicas, implement an explicit
artifact distribution mechanism (for example, publish versioned model files
to S3 and synchronize them into backend pods, or use a supported shared
filesystem accessible to both training workers and serving pods). If using
EFS, verify that the selected Airflow environment can mount and write to the
same file system. Do not assume a task-local path or an EKS-only PVC is shared
with MWAA.

## Notes

- The frontend uses same-origin `/api` requests, routed by Ingress to the
  stable `smartgrid-backend` Service.
- The Ingress enables ALB certificate and HTTPS redirect annotations only
  when `ingress.certificateArn` is supplied.
- The chart expects externally managed PostgreSQL and Kafka in production.
- The db-writer is intentionally a single replica because all instances share
  one Kafka consumer group and should not be scaled without throughput and
  partition planning.
- Helm lint/render and Kubernetes schema validation run in GitHub Actions.
