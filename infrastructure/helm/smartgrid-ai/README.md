# SmartGrid AI Helm chart

This chart deploys the backend API, static frontend, Kafka-to-PostgreSQL
consumer, Services, optional ALB Ingress, backend HPA, and optional shared
model-artifact PVC.

## Prerequisites

- Kubernetes 1.27+
- Helm 3.12+
- Container images pushed to a registry reachable by the cluster
- A pre-created Kubernetes Secret named `smartgrid-secrets` by default,
  containing at least `DATABASE_URL` and optionally `GEMINI_API_KEY`.
  The db-writer also reads `DATABASE_URL` and `KAFKA_BOOTSTRAP_SERVERS`
  from that Secret/ConfigMap.
- PostgreSQL and Kafka endpoints supplied by managed services for production.
  This chart deliberately does not install stateful databases or Kafka brokers.
- AWS Load Balancer Controller when using the ALB Ingress.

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

## Model artifact storage

The chart leaves `modelArtifacts.enabled=false` by default. For multi-replica
backend pods, use shared storage (for example EFS with a ReadWriteMany StorageClass)
or an object-storage distribution mechanism. Do not use a ReadWriteOnce volume
for multiple replicas. Configure a shared persistent volume claim with
`modelArtifacts.enabled=true`, `modelArtifacts.storageClassName=efs-sc`, or
set `modelArtifacts.existingClaim` to an existing RWX claim. Airflow workers
must publish model artifacts to the same shared store; task-local filesystems
are not sufficient.

## Notes

- The frontend uses same-origin `/api` requests, routed by Ingress to the backend.
- TLS is enabled when an ACM certificate ARN is supplied.
- This chart expects externally managed PostgreSQL and Kafka in production.
- The db-writer is intentionally a single replica because all instances share
  one Kafka consumer group and should not be scaled without throughput and
  partition planning.
