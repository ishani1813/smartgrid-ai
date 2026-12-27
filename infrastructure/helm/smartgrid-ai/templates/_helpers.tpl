{{- define "smartgrid-ai.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- define "smartgrid-ai.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name (include "smartgrid-ai.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- define "smartgrid-ai.labels" -}}
app.kubernetes.io/name: {{ include "smartgrid-ai.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{- end -}}
{{- define "smartgrid-ai.backendConfigMap" -}}
{{- default (printf "%s-config" (include "smartgrid-ai.fullname" .)) .Values.backend.configMapName -}}
{{- end -}}

{{- define "smartgrid-ai.validateProductionValues" -}}
{{- if eq .Values.environment "production" -}}
  {{- range $name, $image := dict "backend" .Values.backend.image "frontend" .Values.frontend.image "dbWriter" .Values.dbWriter.image -}}
    {{- if or (empty $image.tag) (eq (toString $image.tag) "latest") (hasPrefix "REPLACE_WITH_" (toString $image.tag)) -}}
      {{- fail (printf "production requires an immutable, explicit %s.image.tag (not latest or a placeholder)" $name) -}}
    {{- end -}}
  {{- end -}}
  {{- if or (empty .Values.backend.env.MODEL_ARTIFACTS_S3_BUCKET) (hasPrefix "REPLACE_WITH_" .Values.backend.env.MODEL_ARTIFACTS_S3_BUCKET) -}}
    {{- fail "production requires backend.env.MODEL_ARTIFACTS_S3_BUCKET" -}}
  {{- end -}}
  {{- if or (empty (index .Values.serviceAccount.annotations "eks.amazonaws.com/role-arn" | default "")) (hasPrefix "REPLACE_WITH_" (index .Values.serviceAccount.annotations "eks.amazonaws.com/role-arn")) -}}
    {{- fail "production requires serviceAccount.annotations.eks.amazonaws.com/role-arn" -}}
  {{- end -}}
  {{- if or (empty .Values.ingress.host) (hasPrefix "REPLACE_WITH_" .Values.ingress.host) -}}
    {{- fail "production requires a real ingress.host" -}}
  {{- end -}}
  {{- if or (empty .Values.ingress.certificateArn) (hasPrefix "REPLACE_WITH_" .Values.ingress.certificateArn) -}}
    {{- fail "production requires a real ingress.certificateArn for HTTPS" -}}
  {{- end -}}
{{- end -}}
{{- end -}}
