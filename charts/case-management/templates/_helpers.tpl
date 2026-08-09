{{/* Chart name */}}
{{- define "cm.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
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
{{- if .Values.openai.existingSecret -}}
{{- .Values.openai.existingSecret -}}
{{- else -}}
{{- printf "%s-openai" (include "cm.fullname" .) -}}
{{- end -}}
{{- end -}}
