# SmartGrid AI — AWS Terraform foundation

This Terraform root creates the first deployable AWS foundation for the
SmartGrid AI project:

- VPC across two Availability Zones, public/private subnets, and one NAT
  gateway.
- Private EKS cluster with an on-demand managed node group and IRSA enabled.
- Immutable, scan-on-push ECR repositories for the application containers.
- Private, versioned, AES-256-encrypted S3 bucket for forecasting artifacts.
- Least-privilege IRSA role allowing the backend ServiceAccount to read only
  `smartgrid/model-artifacts/*` from that bucket.

RDS PostgreSQL, MSK, MWAA, External Secrets Operator, ALB Controller, and
CloudWatch integration are intentionally separate follow-up modules. They
are not silently provisioned by this foundation.

## Prerequisites

- Terraform 1.6+.
- AWS CLI configured with an identity permitted to create VPC, EKS, EC2,
  IAM, ECR, S3, and related resources.
- AWS account quota for EKS and the selected EC2 instance type.

## Configure

```bash
cd infrastructure/terraform
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform fmt -recursive
terraform validate
terraform plan
```

Review the plan and estimated AWS costs carefully before applying. This
configuration creates billable resources, including EKS worker instances and
a NAT Gateway. It does not run `terraform apply` automatically.

The EKS Kubernetes API endpoint is private by default. Run kubectl from a
network with access to the VPC (for example, a VPN/bastion or an approved
runner). If you temporarily enable public endpoint access, restrict
`cluster_endpoint_public_access_cidrs` to your trusted public IP range; do
not use `0.0.0.0/0`.

## State

The example uses Terraform's local state for a first review only. For team
or production use, configure a dedicated encrypted S3 state bucket and
locking before the first apply. Do not commit `terraform.tfstate`,
`.terraform/`, or real `terraform.tfvars` files.

## Connect application workloads

After applying, configure the Kubernetes ServiceAccount
`smartgrid-backend` in namespace `smartgrid` with the
`backend_irsa_role_arn` output as the annotation
`eks.amazonaws.com/role-arn`. Set the backend Helm values:

- `backend.env.MODEL_ARTIFACTS_S3_BUCKET`: the `model_artifacts_bucket`
  output.
- `backend.env.MODEL_ARTIFACTS_S3_PREFIX`: `smartgrid/model-artifacts`.
- `serviceAccount.name`: `smartgrid-backend`.

The ECR URLs are exposed as `ecr_repository_urls`; build and push the
matching Docker images before installing the Helm chart.

## Cost and lifecycle warning

EKS control plane, EC2 worker nodes, NAT Gateway, EBS volumes, and data
transfer incur charges. Destroying this stack deletes infrastructure; the
model-artifact bucket is protected from force deletion and may need manual
emptying before destroy. Never run `terraform destroy` against a shared or
production workspace without an approved change plan.
