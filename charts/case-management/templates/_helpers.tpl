{{/* Chart name */}}
{{- define "cm.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Per-service account name, kept within the Kubernetes DNS label limit. */}}
{{- define "cm.serviceAccountName" -}}
{{- $suffix := printf "-%s" .name -}}
{{- $baseLength := sub 63 (len $suffix) -}}
{{- $base := include "cm.fullname" .root | trunc (int $baseLength) | trimSuffix "-" -}}
{{- printf "%s%s" $base $suffix -}}
{{- end -}}

{{/* Fully-qualified release name */}}
{{- define "cm.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "cm.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Common labels */}}
{{- define "cm.labels" -}}
app.kubernetes.io/name: {{ include "cm.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}

{{/* Redis service host:port used by the Dapr components */}}
{{- define "cm.redisHost" -}}
{{- printf "%s-redis:6379" (include "cm.fullname" .) -}}
{{- end -}}

{{/* Name of the Kubernetes secret holding the OpenAI key */}}
{{- define "cm.openaiSecretName" -}}
{{- required "openai.existingSecret must name a pre-created Kubernetes Secret" .Values.openai.existingSecret -}}
{{- end -}}
