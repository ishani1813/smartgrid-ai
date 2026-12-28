#!/usr/bin/env bash
set -euo pipefail

: "${AWS_REGION:?Set AWS_REGION to the region used by the EKS cluster}"
: "${EXTERNAL_SECRETS_ROLE_ARN:?Set EXTERNAL_SECRETS_ROLE_ARN from Terraform output}"

command -v kubectl >/dev/null || { echo "kubectl is required" >&2; exit 1; }
command -v helm >/dev/null || { echo "helm is required" >&2; exit 1; }
command -v envsubst >/dev/null || { echo "envsubst (gettext) is required" >&2; exit 1; }

kubectl get namespace kube-system >/dev/null
kubectl create namespace external-secrets --dry-run=client -o yaml | kubectl apply -f -

helm repo add external-secrets https://charts.external-secrets.io
helm repo update
helm upgrade --install external-secrets external-secrets/external-secrets \
  --namespace external-secrets \
  --version 2.14.0 \
  --set installCRDs=true \
  --set serviceAccount.create=true \
  --set serviceAccount.name=external-secrets \
  --set-string serviceAccount.annotations.eks\\.amazonaws\\.com/role-arn="$EXTERNAL_SECRETS_ROLE_ARN" \
  --wait --timeout 5m

kubectl rollout status deployment/external-secrets --namespace external-secrets --timeout=180s
kubectl rollout status deployment/external-secrets-webhook --namespace external-secrets --timeout=180s
kubectl rollout status deployment/external-secrets-cert-controller --namespace external-secrets --timeout=180s

envsubst < infrastructure/kubernetes/external-secrets/cluster-secret-store.yaml | kubectl apply -f -
kubectl wait --for=condition=Ready clustersecretstore/aws-secrets-manager --timeout=120s
