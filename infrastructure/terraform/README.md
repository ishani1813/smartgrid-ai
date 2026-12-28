# SmartGrid AI — AWS Terraform foundation

This Terraform root creates the first deployable AWS foundation for the
SmartGrid AI project:

- VPC across two Availability Zones, public/private subnets, and one NAT
  gateway.
- Private EKS cluster with an on-demand managed node group and IRSA enabled.
- Immutable, scan-on-push ECR repositories for the application containers.
- Private, versioned, AES-256-encrypted S3 bucket for forecasting artifacts.
- Private RDS PostgreSQL and two-broker Amazon MSK with TLS/SCRAM authentication.
- EBS CSI managed add-on with IRSA for Kubernetes persistent volumes.
- A least-privilege IRSA role for External Secrets Operator to read the runtime secret.
- Secrets Manager runtime connection secret and MSK-associated SCRAM credentials.
- Least-privilege IRSA role allowing the backend ServiceAccount to read only
  `smartgrid/model-artifacts/*` from that bucket.

MWAA, the External Secrets Operator installation and ClusterSecretStore, AWS Load Balancer Controller installation, and CloudWatch integration remain external follow-up components. Terraform creates dedicated IRSA roles and IAM policies for External Secrets Operator and AWS Load Balancer Controller, plus the EBS CSI managed add-on. RDS and MSK are provisioned here.

## Prerequisites

- Terraform 1.10+ (S3 native state locking via `use_lockfile`).
- AWS CLI configured with an identity permitted to create VPC, EKS, EC2,
  IAM, ECR, S3, and related resources.
- AWS account quota for EKS and the selected EC2 instance type.

## Configure

```bash
cd infrastructure/terraform
cp terraform.tfvars.example terraform.tfvars
cp backend.hcl.example backend.hcl
# Edit backend.hcl with your unique, pre-created state bucket name.
terraform init -backend-config=backend.hcl
terraform fmt -recursive
terraform validate
terraform plan
```

Review the plan and estimated AWS costs carefully before applying. This
configuration creates billable resources, including EKS worker instances and
a NAT Gateway. It does not run `terraform apply` automatically.

For the production Helm release, set `environment = "prod"` in
`terraform.tfvars` before planning and applying. The runtime secret name is
derived from `<name_prefix>-<environment>/runtime`; the production chart
expects `smartgrid-ai-prod/runtime` with the default name prefix. The example
`terraform.tfvars.example` intentionally starts in `dev`, so applying it
unchanged will not create the secret key expected by `values-prod.yaml`.

The EKS Kubernetes API endpoint is private by default. Run kubectl from a
network with access to the VPC (for example, a VPN/bastion or an approved
runner). If you temporarily enable public endpoint access, restrict
`cluster_endpoint_public_access_cidrs` to your trusted public IP range; do
not use `0.0.0.0/0`.

## Remote Terraform state and locking

This root uses the S3 backend with native state locking. Before the first
`terraform init`, create a dedicated S3 bucket in the deployment region. Enable
bucket versioning, default server-side encryption, and all S3 Block Public
Access settings. Restrict bucket access to the Terraform operators and deny
requests that do not use TLS. The bucket is a separate bootstrap resource and
is not created by this Terraform root.

Copy `backend.hcl.example` to `backend.hcl`, set its bucket to the exact
pre-created bucket name, and initialize with `terraform init
-backend-config=backend.hcl`. The backend uses `use_lockfile = true`; no
DynamoDB lock table is required. Keep `backend.hcl`, `terraform.tfvars`, state
files, and `.terraform/` out of Git. Retain bucket version history so state
can be recovered. Do not use local state for a shared or production deployment.

## Publish application images to ECR

The workflow at `.github/workflows/publish-ecr.yml` builds and pushes the
backend, frontend, Kafka consumer, and Kafka producer images when a version
tag matching `v*` is pushed. It tags each image with the full source commit
SHA, matching the immutable ECR repositories created by this Terraform root.
It does not deploy to EKS.

Before using it, configure GitHub repository settings:

- Add the Actions secret `AWS_ROLE_TO_ASSUME` with the ARN of a dedicated
  IAM role allowed to push images to these four ECR repositories.
- Optionally add the Actions variable `AWS_REGION`; it defaults to
  `ap-south-1`.
- Configure the IAM role trust policy for the GitHub OIDC provider
  `token.actions.githubusercontent.com` and audience
  `sts.amazonaws.com`. The AWS account must have that OIDC identity
  provider registered. Use `StringLike` (not `StringEquals`) for the
  wildcard release-tag subject:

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
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com"
        },
        "StringLike": {
          "token.actions.githubusercontent.com:sub": "repo:ishani1813/smartgrid-ai:ref:refs/tags/v*"
        }
      }
    }]
  }
  ```
- Attach a permissions policy scoped to the four repository ARNs. It needs
  `ecr:GetAuthorizationToken` on `*`, plus
  `ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`,
  `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, and
  `ecr:PutImage` on those repository ARNs. Do not grant broad ECR
  administration and do not store long-lived AWS access keys in GitHub
  secrets.

After the IAM role and repository settings are ready, create and push a
version tag from the commit you intend to release:

```bash
git tag v1.0.0
git push origin v1.0.0
```

Check the **Publish images to Amazon ECR** workflow before using its SHA tag
in Helm. The workflow publishes images; it does not create AWS resources or
perform a cluster deployment.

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

## Managed database and Kafka services

Terraform provisions private PostgreSQL and a two-broker provisioned Amazon MSK
cluster in the VPC private subnets. Security groups allow PostgreSQL (5432) and
MSK SASL/SCRAM TLS (9096) only from the EKS managed node security group. MSK
uses SCRAM-SHA-512 over TLS because the current kafka-python producer and
consumer support it; MSK IAM authentication is not configured.

The `external_secrets_role_arn` output identifies the IRSA role to annotate on the External Secrets Operator ServiceAccount `external-secrets` in namespace `external-secrets`. The role can read only the Terraform-created runtime secret. Configure the ClusterSecretStore to use this role.

The `runtime_secret_arn` output identifies a Secrets Manager JSON secret
containing `DATABASE_URL`, `KAFKA_SASL_USERNAME`, and
`KAFKA_SASL_PASSWORD`. Configure External Secrets Operator to read this
secret, set Helm `externalSecrets.remoteKey` to
`<name_prefix>-<environment>/runtime`, enable external secret syncing, and
set Kafka bootstrap servers to the `msk_bootstrap_brokers_sasl_scram` output
with `KAFKA_SECURITY_PROTOCOL: SASL_SSL` and
`KAFKA_SASL_MECHANISM: SCRAM-SHA-512`.

Terraform state contains generated database and Kafka credentials. Protect
state with encryption and strict access controls; never commit state files.
The MSK SCRAM secret is stored separately under the required `AmazonMSK_`
prefix and associated with the cluster.

RDS and MSK incur ongoing charges even when idle. The defaults use a small
RDS instance and two small MSK brokers; review the plan and AWS pricing before
applying. No AWS resources are created by CI or by these code changes.

## AWS Load Balancer Controller

Terraform creates a dedicated IRSA role and attaches the upstream AWS Load Balancer
Controller v2.14.1 IAM policy from
`aws-load-balancer-controller-iam-policy.json`. The policy file is pinned to
the controller release and should be reviewed when upgrading the controller.

After the cluster exists and your kubectl context can reach its private API,
install the controller with the pinned Helm chart:

```bash
cd ../aws
export CLUSTER_NAME="$(terraform -chdir=../terraform output -raw eks_cluster_name)"
export AWS_REGION="$(terraform -chdir=../terraform output -raw aws_region)"
export VPC_ID="$(terraform -chdir=../terraform output -raw vpc_id)"
export LOAD_BALANCER_CONTROLLER_ROLE_ARN="$(terraform -chdir=../terraform output -raw load_balancer_controller_role_arn)"
./install-load-balancer-controller.sh
```

The script installs chart version 1.14.1 (controller v2.14.1), creates the
`kube-system/aws-load-balancer-controller` ServiceAccount, annotates it with
the Terraform IRSA role, and waits for the Deployment rollout. It does not
create the EKS cluster or deploy the application chart. An enabled
internet-facing Ingress will create an AWS Application Load Balancer and
incur AWS charges; review DNS, ACM certificate, subnet tags, and cost before
enabling it.

After Terraform is applied and kubectl can reach the private EKS API, install
External Secrets Operator and apply the IRSA-backed ClusterSecretStore:

```bash
export AWS_REGION="$(terraform -chdir=infrastructure/terraform output -raw aws_region)"
export EXTERNAL_SECRETS_ROLE_ARN="$(terraform -chdir=infrastructure/terraform output -raw external_secrets_role_arn)"
bash infrastructure/aws/install-external-secrets.sh
```

The script installs Helm chart 2.14.0, creates the `external-secrets`
namespace and ServiceAccount, annotates it with the Terraform IRSA role,
applies `infrastructure/kubernetes/external-secrets/cluster-secret-store.yaml`,
and waits for the ClusterSecretStore to become Ready. The store is restricted
to namespace `smartgrid`. The application Helm release can then enable
`externalSecrets` and use the Terraform runtime secret key
`<name_prefix>-<environment>/runtime`. No credentials are placed in Git.

