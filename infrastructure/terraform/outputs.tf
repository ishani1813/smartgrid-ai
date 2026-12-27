output "aws_region" {
  value       = data.aws_region.current.region
  description = "AWS region hosting the platform."
}

output "vpc_id" {
  value       = module.vpc.vpc_id
  description = "VPC identifier."
}

output "private_subnet_ids" {
  value       = module.vpc.private_subnets
  description = "Private subnet identifiers used by EKS."
}

output "eks_cluster_name" {
  value       = module.eks.cluster_name
  description = "EKS cluster name."
}

output "eks_cluster_endpoint" {
  value       = module.eks.cluster_endpoint
  description = "Private EKS Kubernetes API endpoint."
}

output "ecr_repository_urls" {
  value       = { for name, repo in aws_ecr_repository.application : name => repo.repository_url }
  description = "ECR image repository URLs."
}

output "model_artifacts_bucket" {
  value       = aws_s3_bucket.model_artifacts.bucket
  description = "Versioned, encrypted, private S3 bucket for model artifacts."
}

output "backend_irsa_role_arn" {
  value       = aws_iam_role.backend_artifact_reader.arn
  description = "Annotate the backend Kubernetes ServiceAccount with this IAM role ARN."
}

output "backend_service_account_name" {
  value       = var.backend_service_account
  description = "Kubernetes ServiceAccount name trusted by the backend IRSA role."
}

output "backend_namespace" {
  value       = var.backend_namespace
  description = "Kubernetes namespace trusted by the backend IRSA role."
}
