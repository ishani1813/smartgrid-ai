# Airflow — retrain pipeline

`dags/retrain_pipeline_dag.py` is not run as a service in the local
`docker-compose.yml` (a full Airflow stack — webserver, scheduler,
metadata DB — is heavy for local development and orthogonal to
demonstrating the pipeline logic itself). To run it for real:

## Option A — Astro CLI (fastest local Airflow)

```bash
curl -sSL install.astronomer.io | sudo bash
cd airflow
astro dev init   # if not already an Astro project
astro dev start
```

Copy `dags/retrain_pipeline_dag.py` into the generated `dags/` folder, set
`DATABASE_URL` in the Astro project's `.env`, and the DAG
(`smartgrid_retrain_pipeline`) will appear in the Airflow UI at
http://localhost:8080.

## Option B — Amazon MWAA (production)

Sync this `dags/` folder to the S3 bucket backing your MWAA environment.
See `infrastructure/aws/README.md` for how the DAG's data sources change
(S3 data lake instead of direct Postgres queries) in that deployment.

## What the DAG does

`extract_recent_readings → clean_and_aggregate → [score_batch_anomalies, retrain_forecasting_model]`

Both downstream tasks fan out from the cleaned data in parallel: anomaly
scoring doesn't need to block model retraining, and vice versa.


## Publishing model artifacts to S3

For MWAA, set `MODEL_ARTIFACTS_S3_BUCKET` and optionally
`MODEL_ARTIFACTS_S3_PREFIX` in the environment available to the training
task. The default prefix is `smartgrid/model-artifacts`. The MWAA execution
role needs `s3:PutObject` for
`arn:aws:s3:::YOUR_BUCKET/YOUR_PREFIX/*`. Training uploads each region's
versioned model and metadata, then updates that region's `latest.json`
manifest only after both uploads succeed. The backend EKS role should have
read-only `s3:GetObject` access to the same prefix.

Use IAM roles and the AWS credential provider chain; do not configure static
AWS access keys in the DAG or environment variables.
