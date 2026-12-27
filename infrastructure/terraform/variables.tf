variable "aws_region" {
  description = "AWS region for the SmartGrid AI platform."
  type        = string
  default     = "ap-south-1"
}

variable "name_prefix" {
  description = "Lowercase prefix used for AWS resource names."
  type        = string
  default     = "smartgrid-ai"
}

variable "environment" {
  description = "Deployment environment label."
  type        = string
  default     = "dev"
}

variable "cluster_version" {
  description = "EKS Kubernetes version supported in the selected region."
  type        = string
  default     = "1.36"
}

variable "node_instance_types" {
  description = "EC2 instance types for the EKS managed node group."
  type        = list(string)
  default     = ["t3.large"]
}

variable "node_desired_size" {
  type        = number
  description = "Desired EKS worker count."
  default     = 2
}

variable "node_min_size" {
  type        = number
  description = "Minimum EKS worker count."
  default     = 2
}

variable "node_max_size" {
  type        = number
  description = "Maximum EKS worker count."
  default     = 4
}

variable "cluster_endpoint_public_access" {
  description = "Enable the public EKS API endpoint. Keep disabled unless needed."
  type        = bool
  default     = false
}

variable "cluster_endpoint_public_access_cidrs" {
  description = "CIDRs allowed to reach the public EKS API endpoint when enabled."
  type        = list(string)
  default     = []
}

variable "backend_namespace" {
  description = "Kubernetes namespace containing the backend ServiceAccount."
  type        = string
  default     = "smartgrid"
}

variable "backend_service_account" {
  description = "Kubernetes ServiceAccount allowed to read model artifacts."
  type        = string
  default     = "smartgrid-backend"
}

variable "ecr_repositories" {
  description = "Container repositories created in ECR."
  type        = set(string)
  default     = ["smartgrid-backend", "smartgrid-frontend", "smartgrid-kafka-consumer", "smartgrid-kafka-producer"]
}

variable "db_instance_class" {
  description = "RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.micro"
}
variable "db_backup_retention_days" {
  description = "Automated RDS backup retention in days."
  type        = number
  default     = 7
}
variable "msk_instance_type" {
  description = "EC2 broker instance type for provisioned MSK."
  type        = string
  default     = "kafka.t3.small"
}
variable "msk_broker_storage_gib" {
  description = "EBS storage per MSK broker in GiB."
  type        = number
  default     = 20
}