"""Mail ingestion FastAPI app.

The Dapr **cron input binding** named ``mail-poll`` invokes ``POST /mail-poll``
on a schedule. On each tick we read one mail from the mock mailbox and publish
it as an :class:`IntakeEvent` on the intake topic, so it flows through the exact
same pipeline as API/frontend intake.
"""

from __future__ import annotations

from ccm_common import constants
from ccm_common.dapr_client import publish
from ccm_common.logging import get_logger
from ccm_common.models import CaseChannel, IntakeEvent
from ccm_common.web import add_health_routes
from fastapi import FastAPI

from ccm_mail_ingestion.mailbox import Mail, Mailbox

logger = get_logger("ccm.mail")

app = FastAPI(title="Case Management - Mail Ingestion")
add_health_routes(app)

_mailbox = Mailbox()


def _publish_mail(mail: Mail) -> str:
    event = IntakeEvent(
        subject=mail.subject,
        body=mail.body,
        channel=CaseChannel.MAIL,
        reporter=mail.sender,
        metadata={"source": "mailbox"},
    )
    publish(constants.TOPIC_INTAKE, event)
    logger.info("Ingested mail from %s as case %s", mail.sender, event.case_id)
    return event.case_id


@app.post("/mail-poll")
def mail_poll() -> dict[str, str | int]:
    """Invoked by the Dapr cron input binding named ``mail-poll``."""
    mail = _mailbox.poll()
    if mail is None:
        return {"status": "empty", "pending": _mailbox.pending()}
    case_id = _publish_mail(mail)
    return {"status": "ingested", "case_id": case_id, "pending": _mailbox.pending()}


@app.post("/mailhook")
def mailhook(mail: Mail) -> dict[str, str]:
    """Webhook-style endpoint to inject a mail on demand (alternative to cron)."""
    case_id = _publish_mail(mail)
    return {"status": "ingested", "case_id": case_id}
