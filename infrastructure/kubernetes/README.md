# Kubernetes / EKS deployment

These manifests describe how the local Docker Compose services map onto EKS
in production:

| Local (docker-compose)        | Production                                                         |
|--------------------------------|---------------------------------------------------------------------|
| `backend` container            | `smartgrid-backend` Deployment (HPA 3-12 pods) behind an ALB Ingress |
| `frontend` container           | `smartgrid-frontend` Deployment, static build served behind the ALB |
| `kafka` / `zookeeper`          | Amazon MSK (managed Kafka) — no self-hosted brokers in prod         |
| `postgres`                     | Amazon RDS for PostgreSQL (Multi-AZ)                                |
| `meter-simulator`               | Replaced by real AMI ingestion (IoT Core / MQTT bridge -> MSK)      |
| `db-writer`                    | Same consumer image, run as a separate Deployment or KEDA-scaled job |
| Airflow                        | Amazon MWAA (managed Airflow), DAGs synced from `airflow/dags/`     |
| Model artifacts volume mount   | S3 bucket, pulled by an init container on backend pod start          |

Apply order:
```bash
kubectl apply -f backend-deployment.yaml
kubectl apply -f frontend-deployment.yaml
kubectl apply -f ingress.yaml
```

Secrets (`smartgrid-secrets`) and config (`smartgrid-config`) are intentionally
not included here — provision them via AWS Secrets Manager + the External
Secrets Operator rather than committing them to the repo.
