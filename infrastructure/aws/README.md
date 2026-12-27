# AWS architecture (production target)

This local project runs entirely on Docker Compose. This document is the
design for what each local piece becomes in AWS, so the local -> cloud path
is explicit rather than hand-wavy.

## Service mapping

- **Ingestion**: AWS IoT Core (or an MQTT/HTTP bridge for utility AMI feeds)
  publishes into **Amazon MSK** (managed Kafka), replacing the local
  `meter-simulator` + self-hosted broker.
- **Stream processing**: the `db-writer` consumer logic runs as an MSK
  consumer group, deployed on EKS (or as a Lambda triggered by MSK for the
  lightweight z-score path).
- **Data lake**: raw readings land in **S3** (partitioned by
  `region/year/month/day`) via Kafka Connect's S3 sink connector — this is
  the durable, replayable source of truth the batch ML pipeline reads from.
- **Operational store**: **Amazon RDS for PostgreSQL** (Multi-AZ) backs the
  FastAPI read path (`/api/readings`, `/api/alerts`) for low-latency
  dashboard queries.
- **Orchestration**: **Amazon MWAA** (managed Airflow) runs the DAG in
  `airflow/dags/retrain_pipeline_dag.py` against the S3 data lake instead
  of directly against Postgres.
- **ML training & artifacts**: `ml/forecasting/train.py` runs as an MWAA
  task (or an ephemeral SageMaker Training Job for heavier retraining);
  the resulting `.keras` model + metadata are versioned in an **S3**
  bucket, which the backend pulls on startup / on a signal from Airflow.
- **Serving**: FastAPI backend + React frontend run as containers on
  **EKS**, built via CI and pushed to **ECR** (see
  `infrastructure/kubernetes/`).
- **BI**: **Power BI** connects directly to the RDS Postgres instance (or
  to a read replica) via the native PostgreSQL connector, and to S3 via
  the Amazon Athena connector for historical/ad-hoc analysis over the data
  lake. See `powerbi/dashboards/README.md`.
- **Secrets**: AWS Secrets Manager, synced into Kubernetes via the External
  Secrets Operator — `ANTHROPIC_API_KEY` and the RDS credentials never live
  in a manifest or the repo.
- **Observability**: CloudWatch Logs/Metrics for all services; the
  `/api/health` endpoint backs the ALB target group health check and the
  Kubernetes liveness/readiness probes.

## Why this split

Kafka/MSK decouples ingestion rate (bursty, meter-driven) from processing
rate. S3 is the cheap, durable, replayable layer the ML pipeline should
always be able to fall back to and reprocess from — Postgres is deliberately
scoped to "what the live dashboard needs right now," not a long-term
analytical store.

## Infra-as-code

This repo intentionally does not include Terraform/CDK yet — the manifests
in `infrastructure/kubernetes/` describe the Kubernetes-level shape, and
this document describes the AWS-level shape. Terraform modules for
MSK/RDS/EKS/S3 are the natural next addition once the app is deployed
manually once and the topology is confirmed.


## S3 model artifact IAM permissions

Use a dedicated bucket/prefix for model artifacts. The MWAA execution role
needs the following object-write permission (scope it to the actual prefix):

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["s3:PutObject"],
    "Resource": "arn:aws:s3:::YOUR_BUCKET/smartgrid/model-artifacts/*"
  }]
}
```

The EKS backend workload role needs read-only object access:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["s3:GetObject"],
    "Resource": "arn:aws:s3:::YOUR_BUCKET/smartgrid/model-artifacts/*"
  }]
}
```

If the bucket uses a customer-managed KMS key, grant the corresponding
`kms:Encrypt` permission to the publisher and `kms:Decrypt` permission to
the reader, scoped to that key. Configure the EKS role through IRSA or EKS
Pod Identity and the MWAA role through the environment execution role. Never
store long-lived AWS credentials in the repository.
