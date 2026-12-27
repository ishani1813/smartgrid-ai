# Kubernetes / EKS deployment

These manifests describe the production application tier. PostgreSQL and Kafka
are expected to be managed services (for example RDS and MSK), not in-cluster
stateful workloads.

| Local service | Production target |
| --- | --- |
| backend | Backend Deployment + Service + HPA |
| frontend | Static frontend Deployment + Service |
| db-writer | Single-replica Kafka consumer Deployment |
| Kafka / Zookeeper | Amazon MSK |
| PostgreSQL | Amazon RDS for PostgreSQL |
| Airflow | Amazon MWAA |
| model artifacts | Versioned S3 objects synchronized by backend pods |

## Prerequisites

- EKS cluster and AWS Load Balancer Controller.
- EFS CSI driver and an EFS StorageClass named `efs-sc` supporting ReadWriteMany.
- Managed PostgreSQL and Kafka endpoints.
- A Kubernetes Secret named `smartgrid-secrets` containing `DATABASE_URL`
  and (optionally) `GEMINI_API_KEY`. The database writer also consumes the
  Kafka bootstrap address from `smartgrid-config`.
- Container images pushed to ECR.

Create the Secret through AWS Secrets Manager and External Secrets Operator.
Never commit real credentials. The non-secret ConfigMap example can be applied
after replacing the Kafka endpoint:

```bash
kubectl apply -f configmap.example.yaml
kubectl apply -f model-artifacts-pvc.yaml
kubectl apply -f backend-deployment.yaml
kubectl apply -f frontend-deployment.yaml
kubectl apply -f db-writer-deployment.yaml
kubectl apply -f ingress.yaml
```

Before applying, replace image placeholders with immutable ECR image tags.
The ConfigMap example uses a placeholder Kafka endpoint and must be edited.

## Model artifacts

The preferred production path is S3. The MWAA execution role publishes
versioned model and metadata objects and updates a per-region `latest.json`
manifest only after both uploads succeed. EKS backend pods use workload
identity (IRSA or EKS Pod Identity) with read-only access to the model prefix,
then synchronize the committed artifact pair into their local
`MODEL_ARTIFACTS_DIR`. Configure `MODEL_ARTIFACTS_S3_BUCKET` and
`MODEL_ARTIFACTS_S3_PREFIX` in the backend ConfigMap/Helm values.

The optional EFS PVC remains available for environments where both training
and serving workloads can mount the same filesystem. Do not assume MWAA can
mount an EKS PVC or that a task-local directory is shared.

## Ingress and TLS

The base Ingress routes `/api` to the backend and all other paths to the
frontend on one host. Configure DNS for `app.smartgrid.example.com`.
For HTTPS, add the ACM certificate ARN and SSL redirect/listen-port
annotations according to your AWS Load Balancer Controller setup.

## Helm

The reusable chart and environment values live in
`../helm/smartgrid-ai`. Prefer Helm for repeatable environment-specific
deployments; these raw manifests are reference examples.


## Prometheus and Grafana monitoring

Apply the monitoring stack after the application Services are deployed:

```bash
kubectl apply -f monitoring/prometheus.yaml
kubectl create secret generic grafana-admin -n monitoring \
  --from-literal=password='REPLACE_WITH_A_LONG_RANDOM_PASSWORD'
kubectl apply -f monitoring/grafana.yaml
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
starter/demo stack. For production, configure persistent storage, retention
and resource sizing, alert rules/Alertmanager, and an authenticated Grafana
access path. Apply RBAC according to your cluster security policy.
