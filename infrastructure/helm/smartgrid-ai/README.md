# SmartGrid AI Helm chart

This chart deploys the backend API, static frontend, Kafka-to-PostgreSQL
consumer, Services, optional AWS ALB Ingress, backend HPA, and optional
model-artifact PVC.

## Prerequisites

- Kubernetes 1.27+ and Helm 3.12+.
- Backend, frontend, and Kafka-consumer images pushed to a registry reachable
  by the cluster. Use immutable release tags rather than `latest` in production.
- A pre-created Kubernetes Secret named `smartgrid-secrets` by default,
  containing `DATABASE_URL`, optional `GEMINI_API_KEY`, and Kafka SASL
  credentials when SASL is enabled.
- A reachable Kafka broker. The producer and consumer support PLAINTEXT, SSL,
  SASL_PLAINTEXT, and SASL_SSL using kafka-python. Terraform provisions MSK
  with SASL_SSL and SCRAM-SHA-512 on port 9096.
- Private RDS PostgreSQL and Amazon MSK endpoints supplied by Terraform. This
  chart consumes the managed services; it does not install databases or brokers.
- AWS Load Balancer Controller when using the ALB Ingress.

## Kafka security configuration

The local Docker Compose setup continues to use PLAINTEXT. For a secured
broker, set the non-secret protocol and mechanism in Helm values:

```yaml
config:
  KAFKA_BOOTSTRAP_SERVERS: "broker.example.internal:9094"
  KAFKA_SECURITY_PROTOCOL: "SASL_SSL"
  KAFKA_SASL_MECHANISM: "SCRAM-SHA-512"
```

Add `KAFKA_SASL_USERNAME` and `KAFKA_SASL_PASSWORD` to the
`smartgrid-secrets` Kubernetes Secret. For a private CA, mount the CA
certificate into the db-writer container and set
`KAFKA_SSL_CA_LOCATION` in the ConfigMap to its in-container path. For
mutual TLS, also set `KAFKA_SSL_CERT_LOCATION` and
`KAFKA_SSL_KEY_LOCATION`, and mount the client certificate/key securely.
Never put credentials or private keys in Helm values or ConfigMaps.

Supported SASL mechanisms are PLAIN, SCRAM-SHA-256, and SCRAM-SHA-512.
Terraform configures MSK for SCRAM-SHA-512 over TLS, not MSK IAM. MSK IAM
is not implemented by kafka-python's built-in mechanisms.
The standalone meter simulator accepts the same environment variables.

## Publish and deploy a release

The `.github/workflows/publish-ecr.yml` workflow publishes all four
application images to the Terraform-created ECR repositories when a
`v*` release tag is pushed. Configure the GitHub Actions OIDC role and
`AWS_REGION` variable as described in
`infrastructure/terraform/README.md`. After the workflow succeeds, use the
full commit SHA shown for that tagged release as the immutable image tag.

The Helm chart deploys the backend, frontend, and Kafka consumer. The
Kafka producer image is built and published for independent use; it is not
part of this chart's current workload set.

Example release deployment (replace placeholders with Terraform outputs and environment-specific values):

```bash
RELEASE_SHA=FULL_COMMIT_SHA
AWS_ACCOUNT_ID=YOUR_ACCOUNT_ID
AWS_REGION=ap-south-1
ECR_BASE="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"

helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai \
  --namespace smartgrid --create-namespace \
  --values infrastructure/helm/smartgrid-ai/values-prod.yaml \
  --set backend.image.repository="$ECR_BASE/smartgrid-backend" \
  --set frontend.image.repository="$ECR_BASE/smartgrid-frontend" \
  --set dbWriter.image.repository="$ECR_BASE/smartgrid-kafka-consumer" \
  --set backend.image.tag="$RELEASE_SHA" \
  --set frontend.image.tag="$RELEASE_SHA" \
  --set dbWriter.image.tag="$RELEASE_SHA" \
  --set backend.env.MODEL_ARTIFACTS_S3_BUCKET=YOUR_MODEL_ARTIFACTS_BUCKET \
  --set ingress.host=app.example.com \
  --set ingress.certificateArn=YOUR_ACM_CERTIFICATE_ARN \
  --set-string serviceAccount.annotations.eks\.amazonaws\.com/role-arn=YOUR_BACKEND_IRSA_ROLE_ARN
```

The example assumes that EKS access, AWS Load Balancer Controller, DNS,
ACM certificate, database and Kafka networking, and the Kubernetes Secret
are already configured. Terraform outputs provide the ECR repository URLs,
cluster name, S3 bucket, and backend IRSA role ARN. The private EKS API
requires a deployment runner or operator with network access to the VPC.

## Install

```bash
helm lint infrastructure/helm/smartgrid-ai
helm template smartgrid infrastructure/helm/smartgrid-ai -f infrastructure/helm/smartgrid-ai/values-dev.yaml
helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai -n smartgrid --create-namespace -f infrastructure/helm/smartgrid-ai/values-dev.yaml
```

Create the `smartgrid-secrets` Secret before installing the chart. It must
contain `DATABASE_URL`; `GEMINI_API_KEY` is optional. When SASL is enabled,
it must also contain `KAFKA_SASL_USERNAME` and `KAFKA_SASL_PASSWORD`.
For production, sync it from AWS Secrets Manager with External Secrets
Operator or another approved secret manager. Do not commit credentials or
put them in Helm values.

## S3 model artifact distribution

Set `backend.env.MODEL_ARTIFACTS_S3_BUCKET` to enable S3-backed model
synchronization. Training uploads immutable versioned model and metadata
objects, then updates the latest manifest only after both objects upload.
Backend pods read that manifest and download the complete pair into
`MODEL_ARTIFACTS_DIR`. For EKS, use the backend IRSA role and grant
`s3:GetObject` only on the required bucket prefix. The MWAA execution role
needs `s3:PutObject` on that prefix. Do not use static AWS keys.

## Operations notes

- The frontend uses same-origin `/api` requests, routed by Ingress to the
  stable `smartgrid-backend` Service.
- The Ingress enables ALB certificate and HTTPS redirect annotations only
  when `ingress.certificateArn` is supplied.
- The chart expects externally managed PostgreSQL and Kafka in production.
- The db-writer is intentionally a single replica; scale only after reviewing
  topic partitions and consumer-group throughput.
- Prometheus, Grafana, and Alertmanager manifests are under
  `infrastructure/kubernetes/monitoring/`. Prometheus retains 15 days of TSDB
  data on a 20Gi PVC; Grafana stores its state on a 5Gi PVC; Alertmanager
  stores silences and notification state on a 2Gi PVC. These claims use the
  cluster's default StorageClass unless a `storageClassName` is added.
- Prometheus evaluates backend availability, 5xx rate, and p95 latency alerts.
  Alertmanager currently has a safe no-op receiver: alerts are evaluated and
  visible in its UI, but no external notifications are sent until an approved
  receiver (for example, email or a team webhook) is configured in
  `alertmanager-config`.
- Create the `grafana-admin` Secret in the `monitoring` namespace before
  deploying Grafana. Do not commit its password to Git.

## AWS Secrets Manager with External Secrets Operator

The chart optionally creates an `ExternalSecret` that synchronizes a JSON
secret from AWS Secrets Manager into the Kubernetes Secret consumed by the
backend and db-writer. Install External Secrets Operator and configure its
AWS Secrets Manager `ClusterSecretStore` (or a namespaced `SecretStore`)
before enabling this option. The store's controller identity needs least-
privilege `secretsmanager:GetSecretValue` access to the selected secret.

Store a JSON object at the configured remote key with at least
`DATABASE_URL`; include `GEMINI_API_KEY` and Kafka SASL credentials only
when required. Terraform outputs `runtime_secret_arn` for the generated
runtime secret containing the database URL and MSK SCRAM credentials. Do not place secret values in Helm values or Git.

Example production override:

```yaml
externalSecrets:
  enabled: true
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: aws-secrets-manager
  remoteKey: smartgrid/production/runtime
  targetSecretName: smartgrid-secrets
```

The ExternalSecret target name must match both `backend.secretName` and
`dbWriter.secretName`. The operator creates and refreshes the Kubernetes
Secret; this chart does not create a static copy. External Secrets Operator,
its AWS identity/permissions, and the SecretStore are external prerequisites
and are not provisioned by this Terraform configuration.
