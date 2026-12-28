# AWS deployment architecture

This document describes the intended AWS deployment for SmartGrid AI and distinguishes the infrastructure currently defined in Terraform from services that remain future integration work.

The default development environment runs with Docker Compose. The Kubernetes and Helm resources describe the application deployment tier. The Terraform root in `infrastructure/terraform/` provisions an initial AWS foundation; it does not provision every managed service described below.

## Architecture

```text
Smart meter devices / simulator
             |
       IoT or ingestion bridge                 (future)
             |
       Amazon MSK                              (Terraform-managed)
             |
     Kafka consumer on EKS
             |
       Amazon RDS                              (Terraform-managed)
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
| Event streaming | Kafka and Zookeeper | Amazon MSK | Two-broker provisioned MSK with TLS/SCRAM is defined in Terraform; deployment not yet applied |
| Stream processing | Kafka consumer / db-writer | Consumer workload on EKS | Application and Kubernetes deployment definitions exist |
| Operational database | PostgreSQL | Amazon RDS for PostgreSQL | Private encrypted PostgreSQL instance is defined in Terraform; deployment not yet applied |
| Historical data lake | Model and application data workflows | S3 with partitioned raw readings | Model-artifact bucket is provisioned by Terraform; raw-reading ingestion is future work |
| Model orchestration | Apache Airflow DAG | Amazon MWAA | DAG exists; MWAA environment is not provisioned |
| Model artifacts | Local artifact directory with optional S3 integration | Versioned S3 objects | S3 model-artifact bucket and backend read role are defined in Terraform |
| Application runtime | Docker Compose | Amazon EKS | EKS foundation and Kubernetes/Helm deployment definitions exist |
| Container registry | Local Docker images | Amazon ECR | ECR repositories are defined in Terraform |
| Ingress | Local frontend/API routing | AWS Load Balancer Controller and ALB | Kubernetes/Helm Ingress definitions exist; controller and ALB are not provisioned by current Terraform |
| Secrets | Environment variables / Kubernetes Secret | AWS Secrets Manager and External Secrets Operator | Runtime and MSK SCRAM secrets plus an External Secrets IRSA role are defined; ESO and its ClusterSecretStore remain deployment prerequisites |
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

The Terraform foundation also defines private RDS PostgreSQL, two-broker MSK with TLS/SCRAM, the EBS CSI managed add-on and its IRSA role, and an External Secrets Operator IRSA role scoped to the runtime secret. These resources are configuration only until Terraform is applied. MWAA, AWS Load Balancer Controller, External Secrets Operator itself, its ClusterSecretStore, DNS/ACM, and a complete CloudWatch setup remain external deployment tasks. Review `infrastructure/terraform/README.md` before planning any AWS resources.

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
2. Confirm the selected EKS Kubernetes version and add-on compatibility in the target AWS region.
3. Review RDS backups, encryption, subnet groups, security groups, and connection management.
4. Review MSK authentication, KMS key policy, encryption, broker sizing, and Kafka topic/partition strategy.
5. Install External Secrets Operator and configure its ClusterSecretStore to use the Terraform-created IRSA role.
6. Install AWS Load Balancer Controller and configure certificate/DNS management.
7. Configure MWAA networking, execution role, DAG delivery, and S3 publishing permissions if managed Airflow is required.
8. Validate persistent monitoring storage, alert delivery, log retention, and operational dashboards.
9. Review multi-AZ egress, disaster recovery, cost budgets, and alarms for EKS, EC2, NAT Gateway, storage, and data transfer.

## Cost and deployment warning

Terraform configuration does not create AWS resources until an operator runs `terraform apply`. Applying the current foundation creates billable resources, including the EKS control plane, EC2 worker nodes, and NAT Gateway. Review `terraform plan` and the AWS pricing model before deployment. Do not apply or destroy resources in a shared or production account without an approved change plan.

## Related documentation

- [Terraform foundation](../terraform/README.md)
- [Kubernetes deployment](../kubernetes/README.md)
- [Helm chart](../helm/smartgrid-ai/README.md)
- [Power BI integration specification](../../powerbi/dashboards/README.md)

## External Secrets Operator

Terraform creates an IRSA role limited to reading the application's runtime
Secrets Manager object. After the cluster is applied and reachable, install
the pinned External Secrets Operator chart and the ClusterSecretStore:

```bash
export AWS_REGION="$(terraform -chdir=infrastructure/terraform output -raw aws_region)"
export EXTERNAL_SECRETS_ROLE_ARN="$(terraform -chdir=infrastructure/terraform output -raw external_secrets_role_arn)"
bash infrastructure/aws/install-external-secrets.sh
```

The script installs chart 2.14.0, annotates the operator ServiceAccount with
the Terraform role, applies the ClusterSecretStore manifest, and waits for
Ready. The store is limited to namespace `smartgrid`. The application chart
uses `externalSecrets.remoteKey=<name_prefix>-<environment>/runtime`.



## Private EKS deployment from GitHub Actions

The repository includes a manually triggered workflow at
`.github/workflows/deploy-eks.yml`. It deploys the production Helm release
only when an operator explicitly starts it and supplies the full 40-character
commit SHA used by the ECR publishing workflow. It does not provision AWS
resources or create a runner.

### Network requirement

The EKS Kubernetes API endpoint is private. The deployment job therefore
targets a self-hosted GitHub Actions runner labelled
`smartgrid-vpc`, installed on an approved host inside the cluster VPC or
connected to it through an approved private network path. A standard
GitHub-hosted runner cannot reach this private endpoint. Do not make the EKS
API public as a workaround.

Install and register the runner using GitHub's official self-hosted runner
instructions. Apply the labels `linux`, `x64`, and `smartgrid-vpc`.
Keep the runner patched, restrict who can run workflows on it, and do not
use it for untrusted pull-request jobs. The runner's security group and
network ACLs must permit the required HTTPS access to the EKS API and AWS
services. Ensure it can reach ECR and the cluster nodes can pull the images.

### GitHub environment configuration

Create a GitHub Actions environment named `production` and configure
required reviewers if appropriate. Add these environment variables:

- `AWS_REGION`: AWS region containing the cluster and ECR repositories.
- `EKS_CLUSTER_NAME`: exact EKS cluster name.
- `KAFKA_BOOTSTRAP_SERVERS`: exact value of Terraform output `msk_bootstrap_brokers_sasl_scram` (SASL/SCRAM over TLS).
- `KUBECTL_VERSION`: kubectl version compatible with the EKS cluster minor version (for example, `1.37.0` for a 1.37 cluster).
- `BACKEND_IRSA_ROLE_ARN`: role ARN for the backend ServiceAccount.
- `MODEL_ARTIFACTS_BUCKET`: model-artifact S3 bucket name.
- `APP_HOST`: public application DNS hostname.
- `ACM_CERTIFICATE_ARN`: ACM certificate ARN in the ALB's region.

Add `AWS_ROLE_TO_ASSUME` as an environment secret. It must contain the ARN
of a deployment IAM role that is separate from the ECR publishing role. The
publishing workflow reads a repository-level secret with the same name; give
that role only the ECR push permissions documented in
`infrastructure/terraform/README.md`. The production environment secret
takes precedence for the deployment workflow.

Configure the deployment role trust policy for the GitHub OIDC provider
`token.actions.githubusercontent.com`, with the exact production environment
subject and STS audience:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {
      "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com"
    },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        "token.actions.githubusercontent.com:sub": "repo:ishani1813/smartgrid-ai:environment:production"
      }
    }
  }]
}
```

The deployment role's AWS permissions should be limited to
`eks:DescribeCluster` on the target cluster. The workflow obtains Kubernetes
authorization separately: create an EKS access entry for this role.
Provision the `smartgrid` namespace in advance through the cluster
administrator; the deployment workflow deliberately does not create
namespaces. Grant namespace-scoped permissions in `smartgrid` to manage the
Helm release resources and read Deployment rollout and ExternalSecret status.
Also grant read-only cluster-scoped access to the ExternalSecret CRD and
ClusterSecretStore, because the workflow checks those prerequisites before
deployment. Do not grant cluster-admin unless a separately reviewed
requirement genuinely needs it. ECR image-pull permissions belong to the EKS
worker-node role (or the configured image-pull identity), not this deployment
role. The backend IRSA role is also separate and is used by the running
application, not by the deploy job.

### Release procedure

1. Configure the ECR publishing OIDC role and push a version tag to publish
   the four application images.
2. Confirm the ECR publish workflow completed successfully.
3. In Actions, run **Deploy SmartGrid AI to private EKS** manually.
4. Supply the full 40-character commit SHA that was published to ECR.
5. Review the production environment approval, then inspect the deployment
   and rollout results.

The workflow runs `aws eks update-kubeconfig`, checks cluster connectivity,
passes the MSK SASL/SCRAM bootstrap brokers into the Helm ConfigMap, deploys
the production Helm values with immutable image tags, and waits for
the backend, frontend, and db-writer Deployments to roll out. It will fail
until the runner, GitHub environment, IAM/OIDC trust, cluster access, and
application prerequisites have been configured.

Before running it, install the AWS Load Balancer Controller and External
Secrets Operator, create the `aws-secrets-manager` ClusterSecretStore, and
confirm that the store is Ready. The workflow checks the External Secrets CRD
and ClusterSecretStore before installing the chart, then waits for the
`smartgrid-secrets` ExternalSecret to become Ready before checking application
rollouts. The production Secrets Manager object must contain the keys expected
by the backend and Kafka consumer. The deployment role also needs Kubernetes
RBAC/EKS access for the ExternalSecret and application resources in `smartgrid`.

This is deployment automation only. It does not create the EKS cluster,
runner host, ECR repositories, IAM roles, DNS records, ACM certificate,
AWS Load Balancer Controller, External Secrets Operator, or runtime secrets.
No AWS resources are created by committing this workflow.
