# AWS deployment architecture

This document describes the intended AWS deployment for SmartGrid AI and distinguishes the infrastructure currently defined in Terraform from services that remain future integration work.

The default development environment runs with Docker Compose. The Kubernetes and Helm resources describe the application deployment tier. The Terraform root in `infrastructure/terraform/` provisions an initial AWS foundation; it does not provision every managed service described below.

## Architecture

```text
Smart meter devices / simulator
             |
       IoT or ingestion bridge                 (future)
             |
       Amazon MSK                              (future)
             |
     Kafka consumer on EKS
             |
       Amazon RDS                              (future)
             |
       FastAPI on EKS ------ React frontend on EKS
             |
       Forecast and alert APIs

Airflow / MWAA (future managed deployment)
             |
       Model training and evaluation
             |
       Versioned model artifacts in S3
             |
       Backend workload identity reads artifacts

ECR stores application images
Prometheus and Grafana provide application metrics
CloudWatch integration is a future operational task
```

## Service mapping and implementation status

| Concern | Local implementation | AWS target | Repository status |
|---|---|---|---|
| Meter ingestion | Meter simulator | IoT Core or approved AMI/MQTT/HTTP bridge | AWS integration is a design target |
| Event streaming | Kafka and Zookeeper | Amazon MSK | Managed service is not provisioned by current Terraform |
| Stream processing | Kafka consumer / db-writer | Consumer workload on EKS | Application and Kubernetes deployment definitions exist |
| Operational database | PostgreSQL | Amazon RDS for PostgreSQL | RDS is not provisioned by current Terraform |
| Historical data lake | Model and application data workflows | S3 with partitioned raw readings | Model-artifact bucket is provisioned by Terraform; raw-reading ingestion is future work |
| Model orchestration | Apache Airflow DAG | Amazon MWAA | DAG exists; MWAA environment is not provisioned |
| Model artifacts | Local artifact directory with optional S3 integration | Versioned S3 objects | S3 model-artifact bucket and backend read role are defined in Terraform |
| Application runtime | Docker Compose | Amazon EKS | EKS foundation and Kubernetes/Helm deployment definitions exist |
| Container registry | Local Docker images | Amazon ECR | ECR repositories are defined in Terraform |
| Ingress | Local frontend/API routing | AWS Load Balancer Controller and ALB | Kubernetes/Helm Ingress definitions exist; controller and ALB are not provisioned by current Terraform |
| Secrets | Environment variables / Kubernetes Secret | AWS Secrets Manager and External Secrets Operator | Integration is a deployment prerequisite/future task |
| Monitoring | Prometheus and Grafana configuration | Managed or self-hosted monitoring plus CloudWatch | Prometheus/Grafana resources exist; CloudWatch integration is not configured |
| BI | Power BI integration specification | RDS/Athena connectors | Documentation/specification only; no deployed report is included |

## Terraform foundation currently included

The Terraform root currently defines:

- A VPC spanning two Availability Zones, with public and private subnets.
- A single NAT Gateway for private-subnet egress.
- A private EKS cluster and managed on-demand node group.
- EKS IAM Roles for Service Accounts (IRSA) support.
- ECR repositories for application containers, immutable image tags, scan-on-push, and lifecycle cleanup.
- A private, versioned, encrypted S3 bucket for model artifacts.
- An IAM policy and IRSA role that allow the backend ServiceAccount to read only the configured model-artifact prefix.
- S3 public-access blocking and a policy denying insecure transport.

The foundation does **not** currently create RDS, MSK, MWAA, AWS Load Balancer Controller, External Secrets Operator, or a complete CloudWatch setup. Review `infrastructure/terraform/README.md` before planning any AWS resources.

## Model artifact permissions

The model publishing workflow needs permission to write versioned artifacts and update the region's `latest.json` manifest. The backend workload needs read access to the same prefix.

The current Terraform foundation creates the backend read policy and IRSA role. The role for the publishing workflow must be configured separately for the selected Airflow/MWAA execution environment. Scope permissions to the exact bucket and prefix; do not use wildcard access across unrelated buckets.

For a customer-managed KMS key, grant only the required encryption/decryption permissions to the publishing and serving identities. The current bucket configuration uses S3-managed AES-256 encryption.

## Network and access considerations

- The EKS Kubernetes API endpoint is private by default. Operators need network access to the VPC, such as through an approved VPN, bastion, or controlled runner.
- Private worker nodes use the NAT Gateway for outbound access in the current foundation. A single NAT Gateway is a cost-conscious starting point, not a highly available multi-AZ egress design.
- Public application access requires a separately configured ingress controller, load balancer, DNS record, and TLS certificate.
- Restrict administrative access and avoid opening the Kubernetes API to `0.0.0.0/0`.
- Keep database, Kafka, and S3 access private and grant workloads only the permissions they require.

## Operational considerations

Before production use, plan and validate:

1. Remote encrypted Terraform state with locking and recovery procedures.
2. RDS backups, encryption, subnet groups, security groups, and connection management.
3. MSK authentication, encryption, broker sizing, and Kafka topic/partition strategy.
4. MWAA networking, execution role, DAG delivery, and S3 publishing permissions.
5. AWS Load Balancer Controller installation and certificate/DNS management.
6. External Secrets Operator or another approved secrets integration.
7. Persistent monitoring storage, alerting, log retention, and operational dashboards.
8. Multi-AZ egress and disaster-recovery requirements.
9. Cost budgets and alarms for EKS, EC2, NAT Gateway, storage, and data transfer.

## Cost and deployment warning

Terraform configuration does not create AWS resources until an operator runs `terraform apply`. Applying the current foundation creates billable resources, including the EKS control plane, EC2 worker nodes, and NAT Gateway. Review `terraform plan` and the AWS pricing model before deployment. Do not apply or destroy resources in a shared or production account without an approved change plan.

## Related documentation

- [Terraform foundation](../terraform/README.md)
- [Kubernetes deployment](../kubernetes/README.md)
- [Helm chart](../helm/smartgrid-ai/README.md)
- [Power BI integration specification](../../powerbi/dashboards/README.md)
