# Kubernetes / EKS deployment

These manifests describe the application tier for a Kubernetes cluster. PostgreSQL and Kafka are expected to be managed services (for example, Amazon RDS and Amazon MSK), not in-cluster stateful workloads.

| Local service | Kubernetes / AWS target |
| --- | --- |
| backend | Backend Deployment + Service + HPA |
| frontend | Static frontend Deployment + Service |
| db-writer | Single-replica Kafka consumer Deployment |
| Kafka / Zookeeper | Amazon MSK |
| PostgreSQL | Amazon RDS for PostgreSQL |
| Airflow | Amazon MWAA |
| model artifacts | S3 objects synchronized by backend pods |

## Prerequisites

- A Kubernetes cluster (EKS for the AWS deployment described here).
- AWS Load Balancer Controller for the included ALB Ingress.
- Managed PostgreSQL and Kafka endpoints reachable from the cluster.
- Container images pushed to a registry reachable by the cluster.
- A Kubernetes Secret named `smartgrid-secrets` containing `DATABASE_URL` and, when enabled, `GEMINI_API_KEY`.
- A Kubernetes ServiceAccount named `smartgrid-backend` for the backend Deployment.
- A ConfigMap named `smartgrid-config` containing the non-secret application settings.

Create the Secret through AWS Secrets Manager and External Secrets Operator, or another approved secret-management process. Do not commit credentials. The example ConfigMap contains a placeholder Kafka endpoint and must be edited for the target environment.

## Deploy the application manifests

Run these commands from the repository root. Before applying, replace image placeholders in the Deployment manifests with immutable image tags and edit the Kafka endpoint and application host for your environment.

```bash
kubectl create namespace smartgrid --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f infrastructure/kubernetes/configmap.example.yaml -n smartgrid
kubectl apply -f infrastructure/kubernetes/backend-serviceaccount.yaml -n smartgrid
kubectl apply -f infrastructure/kubernetes/backend-deployment.yaml -n smartgrid
kubectl apply -f infrastructure/kubernetes/frontend-deployment.yaml -n smartgrid
kubectl apply -f infrastructure/kubernetes/db-writer-deployment.yaml -n smartgrid
kubectl apply -f infrastructure/kubernetes/ingress.yaml -n smartgrid
```

Create the `smartgrid-secrets` Secret before starting the workloads. The backend and db-writer Deployments reference it. The backend Deployment uses the `smartgrid-backend` ServiceAccount; annotate that account with the IAM role ARN when using IRSA.

The base backend manifest does not mount the optional EFS PVC. S3 is the preferred model-artifact distribution path. If you deliberately choose a shared filesystem instead, install the EFS CSI driver, provision an EFS StorageClass named `efs-sc`, apply `model-artifacts-pvc.yaml`, and add the matching volume and mount to the backend Deployment. Do not apply a PVC and assume it is mounted automatically.

## Model artifacts

The preferred production path is S3. The training workflow publishes immutable versioned model and metadata objects and updates a per-region `latest.json` manifest only after both uploads succeed. EKS backend pods use workload identity (IRSA or EKS Pod Identity) with read-only access to the model prefix, then synchronize the committed artifact pair into their local `MODEL_ARTIFACTS_DIR`.

Set `MODEL_ARTIFACTS_S3_BUCKET` and `MODEL_ARTIFACTS_S3_PREFIX` in the backend ConfigMap/Helm values. The backend ServiceAccount must be associated with an IAM role that can read the configured prefix. The training/MWAA execution role needs write access to publish model versions and update the manifest.

Do not assume MWAA can mount an EKS PVC or that a task-local directory is shared with EKS pods.

## Ingress and TLS

The base Ingress routes `/api` to the backend and all other paths to the frontend on one host. Configure DNS for the host in `ingress.yaml`. For HTTPS, add the ACM certificate ARN and SSL redirect/listen-port annotations required by your AWS Load Balancer Controller configuration. The included manifest is a starting point; the controller, certificate, DNS record, and security groups must be configured separately.

## Helm

The reusable chart and environment values live in `../helm/smartgrid-ai`. Prefer Helm for repeatable environment-specific deployments. The development values file is an overlay, not a self-contained local stack; use Docker Compose for laptop development.

## Prometheus and Grafana monitoring

Apply the monitoring stack after the application Services are deployed. The monitoring manifests create resources in the `monitoring` namespace.

```bash
kubectl apply -f infrastructure/kubernetes/monitoring/prometheus.yaml
kubectl create secret generic grafana-admin -n monitoring \
  --from-literal=password='REPLACE_WITH_A_LONG_RANDOM_PASSWORD'
kubectl apply -f infrastructure/kubernetes/monitoring/grafana.yaml
kubectl -n monitoring port-forward svc/prometheus 9090:9090
kubectl -n monitoring port-forward svc/grafana 3000:3000
```

Open Prometheus at `http://localhost:9090` and Grafana at
`http://localhost:3000`. Grafana's admin username is `admin`; its password
comes from the `grafana-admin` Secret. Do not expose either service publicly
without authentication, TLS, and network restrictions.

The backend exposes Prometheus metrics at `/metrics`. Prometheus discovers
the `smartgrid-backend` Service through its scrape annotations. The included
Grafana dashboard tracks request rate, p95 latency, and 5xx responses.

The sample Prometheus deployment uses ephemeral storage and is intended as a
starter/demo stack. For production, configure persistent storage, retention,
resource sizing, alert rules/Alertmanager, and an authenticated Grafana access
path. Review RBAC and network access according to your cluster security policy.

## Validation and operational notes

The repository CI validates the Kubernetes and Helm resources using the checks configured in the workflow. Passing static validation does not prove that a cluster has the required IAM roles, network routes, storage drivers, secrets, image access, or AWS controllers. Verify those prerequisites in the target environment before treating a deployment as operational.

## AWS Secrets Manager integration

For EKS, install External Secrets Operator with
`infrastructure/aws/install-external-secrets.sh` after Terraform is applied.
The script uses the Terraform `external_secrets_role_arn` output and applies
the IRSA-backed ClusterSecretStore in
`external-secrets/cluster-secret-store.yaml`. The store is restricted to
namespace `smartgrid`. Enable `externalSecrets.enabled` in the application
Helm values and set `externalSecrets.remoteKey` to
`<name_prefix>-<environment>/runtime`. The generated Kubernetes Secret is
named `smartgrid-secrets`, matching the backend and db-writer workloads.
Do not apply the ClusterSecretStore before the CRDs are installed.

