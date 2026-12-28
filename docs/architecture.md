# Architecture

## System boundaries

SmartGrid AI has two execution paths:

1. **Local application path** — Docker Compose runs the simulator, Kafka, PostgreSQL, backend, and frontend for development and demonstration.
2. **AWS deployment path** — Terraform defines the cloud foundation, while Helm and GitHub Actions describe how application workloads can be released to a private EKS cluster. The AWS path is configuration and automation; it is not a claim that the infrastructure has been deployed.

## Local data flow

```text
Meter simulator
      |
      | readings
      v
    Kafka ------------------------------+
      |                                |
      v                                |
 Kafka consumer                        |
      |                                |
      | transaction                    |
      v                                |
 PostgreSQL <------ FastAPI API -------+
      |                  |
      |                  +---- forecast and alert endpoints
      |                  +---- optional copilot endpoints
      |
      v
 React dashboard

Airflow DAGs --> model training / evaluation --> model artifacts
                                               |
                                      optional S3 integration
```

The simulator publishes readings to Kafka. The consumer persists readings and performs lightweight streaming anomaly checks. FastAPI serves persisted data and forecast/alert functionality to the React dashboard. The forecasting pipeline can use trained artifacts when available and has a seasonal fallback. Batch anomaly detection is a separate offline workflow.

## AWS deployment target

```text
GitHub tag
   |
   v
GitHub Actions (OIDC) ---> Amazon ECR
                              |
                              | immutable image tags
                              v
Private EKS cluster <--- GitHub Actions deploy job
   |                         |
   |                         +-- Helm release
   |
   +-- backend / frontend / db-writer
   |        |
   |        +---- IRSA ----> S3 model artifacts
   |        |
   |        +---- External Secrets Operator
   |                         |
   |                         v
   |                 AWS Secrets Manager
   |
   +---- private network ----> RDS PostgreSQL
   |
   +---- private network ----> Amazon MSK

AWS Load Balancer Controller --> ALB / application Ingress
Prometheus and Grafana        --> cluster monitoring resources
```

Terraform defines the VPC, private EKS cluster, managed node group, ECR repositories, S3 model-artifact bucket, RDS PostgreSQL, MSK, and workload IAM roles. The AWS Load Balancer Controller and External Secrets Operator are installed separately using the scripts under `infrastructure/aws/`. DNS, ACM certificates, the private runner, GitHub OIDC roles, and runtime configuration must also be prepared by an operator.

## Identity and secret boundaries

- GitHub Actions uses OIDC to assume separate roles for ECR publishing and EKS deployment; long-lived AWS access keys are not required.
- The deployment role obtains Kubernetes authorization through an EKS access entry and scoped RBAC. It is not the application runtime identity.
- The backend ServiceAccount uses IRSA to read only the configured model-artifact prefix in S3.
- External Secrets Operator uses its own IRSA role to read the application's runtime secret from Secrets Manager.
- Database and Kafka credentials are synchronized into the Kubernetes Secret consumed by the backend and db-writer workloads. Secret values must not be placed in Git, Helm values, or ConfigMaps.

## Release flow

1. Push a version tag matching `v*` to build and publish the application images to ECR.
2. Confirm the image-publishing workflow succeeded and record its full commit SHA.
3. Prepare the private EKS cluster, namespace, operators, secrets, IAM trust, RBAC, and production GitHub environment.
4. Manually run the EKS deployment workflow with the published 40-character SHA.
5. The workflow deploys the production Helm values, waits for External Secrets synchronization, and checks the application Deployment rollouts.

The deployment workflow requires a self-hosted runner with the `smartgrid-vpc` label and private network access to the EKS API. It does not create AWS infrastructure, the runner, DNS records, certificates, or prerequisite operators.

## Validation boundary

GitHub Actions validates repository checks and deployment configuration. A passing CI run does not prove that AWS resources exist or that a live EKS deployment works. Live validation requires an AWS account, configured IAM/OIDC and GitHub settings, a reachable cluster, and an approved deployment. See the [AWS deployment guide](../infrastructure/aws/README.md), [Terraform guide](../infrastructure/terraform/README.md), and [Helm guide](../infrastructure/helm/smartgrid-ai/README.md) for operational prerequisites and cost considerations.
