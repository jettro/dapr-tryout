"""Well-known Dapr component and topic names.

These names are shared between the Python services and the Dapr component
manifests (dapr/components for local dev, Helm templates for Kubernetes).
Keep them in sync with those YAML files.
"""

# Dapr component names (metadata.name in the component manifests).
PUBSUB_NAME = "casemgmt-pubsub"
STATESTORE_NAME = "casemgmt-statestore"
SECRETSTORE_NAME = "casemgmt-secrets"

# Cron input binding used by the mail-ingestion service.
MAIL_CRON_BINDING = "mail-poll"

# Pub/sub topics.
TOPIC_INTAKE = "case.intake"
TOPIC_UPDATED = "case.updated"

# Dapr app-ids (used for service invocation).
APPID_FRONTEND = "frontend"
APPID_INTAKE_API = "intake-api"
APPID_MAIL_INGESTION = "mail-ingestion"
APPID_CASE_SERVICE = "case-service"
APPID_AGENT = "agent"

# State store keys.
CASE_INDEX_KEY = "case-index"


def case_state_key(case_id: str) -> str:
    """Return the state store key for a single case."""
    return f"case:{case_id}"
