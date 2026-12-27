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
  `KAFKA_BOOTSTRAP_SERVERS` ConfigMap value. The current consumer uses
  kafka-python's default PLAINTEXT connection; it does not yet implement
  TLS, SASL/SCRAM, or Amazon MSK IAM authentication. Do not point it at an
  authenticated production broker until that client configuration is added.
- PostgreSQL and Kafka endpoints supplied by managed services for production.
  This chart deliberately does not install stateful databases or Kafka brokers.
- AWS Load Balancer Controller when using the ALB Ingress.

The `values-dev.yaml` file is a values overlay, not a complete local
dependency stack. It assumes that a reachable PostgreSQL database and Kafka
broker already exist in the target namespace/network. For a laptop workflow,
use the repository's Docker Compose setup instead.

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

Example release deployment (replace the placeholders with Terraform
outputs and environment-specific values):

```bash
RELEASE_SHA=FULL_COMMIT_SHA
AWS_ACCOUNT_ID=YOUR_ACCOUNT_ID
AWS_REGION=ap-south-1
ECR_BASE="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"

helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai \\
  --namespace smartgrid --create-namespace \\
  --values infrastructure/helm/smartgrid-ai/values-prod.yaml \\
  --set backend.image.repository="$ECR_BASE/smartgrid-backend" \\
  --set frontend.image.repository="$ECR_BASE/smartgrid-frontend" \\
  --set dbWriter.image.repository="$ECR_BASE/smartgrid-kafka-consumer" \\
  --set backend.image.tag="$RELEASE_SHA" \\
  --set frontend.image.tag="$RELEASE_SHA" \\
  --set dbWriter.image.tag="$RELEASE_SHA" \\
  --set backend.env.MODEL_ARTIFACTS_S3_BUCKET=YOUR_MODEL_ARTIFACTS_BUCKET \\
  --set ingress.host=app.example.com \\
  --set ingress.certificateArn=YOUR_ACM_CERTIFICATE_ARN \\
  --set-string serviceAccount.annotations.eks\\.amazonaws\\.com/role-arn=YOUR_BACKEND_IRSA_ROLE_ARN
```

The example assumes that EKS access, AWS Load Balancer Controller, DNS,
ACM certificate, database and Kafka networking, and the Kubernetes Secret
are already configured. Terraform outputs provide the ECR repository URLs,
cluster name, S3 bucket, and backend IRSA role ARN. The private EKS API
requires a deployment runner or operator with network access to the VPC.

## Install

Development values:
```bash
helm lint infrastructure/helm/smartgrid-ai
helm template smartgrid ./infrastructure/helm/smartgrid-ai -f infrastructure/helm/smartgrid-ai/values-dev.yaml
helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai -n smartgrid --create-namespace -f infrastructure/helm/smartgrid-ai/values-dev.yaml
```

Production values:
```bash
helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai -n smartgrid --create-namespace -f infrastructure/helm/smartgrid-ai/values-prod.yaml --set backend.image.repository=ACCOUNT.dkr.ecr.REGION.amazonaws.com/smartgrid-backend --set frontend.image.repository=ACCOUNT.dkr.ecr.REGION.amazonaws.com/smartgrid-frontend --set dbWriter.image.repository=ACCOUNT.dkr.ecr.REGION.amazonaws.com/smartgrid-kafka-consumer --set backend.image.tag=RELEASE_SHA --set frontend.image.tag=RELEASE_SHA --set dbWriter.image.tag=RELEASE_SHA --set backend.env.MODEL_ARTIFACTS_S3_BUCKET=MODEL_ARTIFACTS_BUCKET --set ingress.host=app.example.com --set ingress.certificateArn=arn:aws:acm:REGION:ACCOUNT:certificate/ID --set-string 'serviceAccount.annotations.eks\.amazonaws\.com/role-arn=arn:aws:iam::ACCOUNT:role/ROLE'
```

Create the `smartgrid-secrets` Secret before installing the chart. It must
contain `DATABASE_URL` (for example,
`postgresql://USER:PASSWORD@HOST:5432/DATABASE`); `GEMINI_API_KEY` is
optional for deployments that use that integration. Both the backend and
db-writer consume this Secret. For production, sync it from AWS Secrets
Manager with External Secrets Operator or another approved secret manager.
Do not commit credentials, put them in Helm values, or pass them on a
command line. For a controlled non-production environment, you can create
a local, untracked env file with the required key and apply it as follows:

```bash
kubectl create secret generic smartgrid-secrets \\
  --namespace smartgrid \\
  --from-env-file=.env.k8s \\
  --dry-run=client -o yaml | kubectl apply -f -
```

Keep `.env.k8s` out of version control and restrict access to it. The file
must contain `DATABASE_URL=...` and may contain `GEMINI_API_KEY=...`.

## S3 model artifact distribution

Set `backend.env.MODEL_ARTIFACTS_S3_BUCKET` to enable S3-backed model
synchronization. The optional prefix defaults to
`smartgrid/model-artifacts`. Training uploads immutable versioned model and
metadata objects, then updates `<prefix>/<region>/latest.json` last. Backend
pods read that manifest and download the complete pair into
`MODEL_ARTIFACTS_DIR`; without the bucket setting, the existing local/shared
filesystem behavior remains unchanged.

For EKS, create an IAM role trusted by the cluster's OIDC provider and grant
the backend role `s3:GetObject` on
`arn:aws:s3:::BUCKET/PREFIX/*`. Create a Kubernetes ServiceAccount with the
role annotation `eks.amazonaws.com/role-arn: arn:aws:iam::ACCOUNT:role/ROLE`,
then set `serviceAccount.name` to that ServiceAccount in Helm values. Alternatively, let the chart create it with `serviceAccount.create=true` and set `serviceAccount.annotations.eks.amazonaws.com/role-arn` to the role ARN. Do not
put AWS access keys in Kubernetes Secrets or Helm values. The MWAA execution
role needs `s3:PutObject` on the same prefix so the training task can publish
artifacts. Use the normal AWS credential provider chain.

Example using an already-created, IRSA-annotated ServiceAccount:
```bash
helm upgrade --install smartgrid ./infrastructure/helm/smartgrid-ai \
  -n smartgrid --create-namespace \
  -f infrastructure/helm/smartgrid-ai/values-prod.yaml \
  --set backend.env.MODEL_ARTIFACTS_S3_BUCKET=YOUR_BUCKET \
  --set serviceAccount.create=false \
  --set serviceAccount.name=smartgrid-backend
```

If you prefer the chart to create the ServiceAccount, keep
`serviceAccount.create=true` and supply the IAM role annotation through
`serviceAccount.annotations`. Do not set both approaches at once.

The EKS role annotation is configured on the ServiceAccount itself, not on
the Deployment. The chart can reference an existing ServiceAccount; create
and annotate it through your platform/IaC process. S3 access and actual
AWS identity trust must be configured in the AWS account before deployment.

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


## Metrics and dashboards

The backend exposes `/metrics` through
`prometheus-fastapi-instrumentator`. The raw Kubernetes Service and Helm
Service include Prometheus scrape annotations. A starter Prometheus/Grafana
stack and SmartGrid API dashboard are provided under
`infrastructure/kubernetes/monitoring/`. See the Kubernetes README for
installation and secure access instructions. The included Prometheus data
volume is ephemeral; configure persistent storage and alerting before
production use.
