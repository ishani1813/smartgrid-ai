#!/usr/bin/env bash
set -euo pipefail

: "${CLUSTER_NAME:?Set CLUSTER_NAME to the EKS cluster name}"
: "${AWS_REGION:?Set AWS_REGION to the cluster region}"
: "${VPC_ID:?Set VPC_ID to the cluster VPC ID}"
: "${LOAD_BALANCER_CONTROLLER_ROLE_ARN:?Set LOAD_BALANCER_CONTROLLER_ROLE_ARN from Terraform output}"

command -v aws >/dev/null || { echo "aws CLI is required" >&2; exit 1; }
command -v kubectl >/dev/null || { echo "kubectl is required" >&2; exit 1; }
command -v helm >/dev/null || { echo "helm is required" >&2; exit 1; }

kubectl get namespace kube-system >/dev/null
kubectl create serviceaccount aws-load-balancer-controller \
  --namespace kube-system --dry-run=client -o yaml | kubectl apply -f -
kubectl annotate serviceaccount aws-load-balancer-controller \
  --namespace kube-system \
  eks.amazonaws.com/role-arn="$LOAD_BALANCER_CONTROLLER_ROLE_ARN" \
  --overwrite

helm repo add eks https://aws.github.io/eks-charts
helm repo update
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  --namespace kube-system \
  --version 1.14.1 \
  --set clusterName="$CLUSTER_NAME" \
  --set region="$AWS_REGION" \
  --set vpcId="$VPC_ID" \
  --set serviceAccount.create=false \
  --set serviceAccount.name=aws-load-balancer-controller \
  --wait --timeout 5m

kubectl rollout status deployment/aws-load-balancer-controller \
  --namespace kube-system --timeout=180s
