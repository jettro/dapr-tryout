"""A tiny in-memory mock mailbox used to simulate inbound support email.

In a real deployment this service would be fronted by a Dapr *input binding*
for an actual mail source (e.g. an IMAP/SMTP binding, an SES/SendGrid webhook,
or a Kafka topic). For the demo we seed a queue of realistic emails and let the
Dapr **cron** input binding drive delivery on a schedule.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass


@dataclass
class Mail:
    sender: str
    subject: str
    body: str


_SEED: list[Mail] = [
    Mail(
        sender="alice@example.com",
        subject="Cannot log in to my account",
        body="Hi, since this morning I get 'invalid credentials' even though my "
        "password is correct. I already tried resetting it twice. Please help, "
        "I need access urgently for a client demo today.",
    ),
    Mail(
        sender="bob@example.com",
        subject="Double charged on invoice #4821",
        body="I was billed twice for my October subscription. Can you refund the "
        "duplicate charge of 49 EUR? My account email is bob@example.com.",
    ),
    Mail(
        sender="carol@example.com",
        subject="Feature request: dark mode",
        body="Love the product! It would be great to have a dark mode in the "
        "dashboard. Not urgent, just a nice-to-have.",
    ),
    Mail(
        sender="dan@example.com",
        subject="Data export not working (500 error)",
        body="When I click 'Export to CSV' I get a 500 error. This worked last "
        "week. Steps: open Reports -> Export. Browser: Chrome 128.",
    ),
    Mail(
        sender="legal@bigcorp.example",
        subject="GDPR data deletion request",
        body="On behalf of our client we formally request deletion of all personal "
        "data associated with account id 99213 under GDPR Article 17.",
    ),
]


class Mailbox:
    """Thread-safe FIFO mailbox seeded with demo mail."""

    def __init__(self) -> None:
        self._queue: deque[Mail] = deque(_SEED)
        self._lock = threading.Lock()

    def poll(self) -> Mail | None:
        """Return the next unread mail, or ``None`` when the mailbox is empty."""
        with self._lock:
            if not self._queue:
                return None
            return self._queue.popleft()

    def add(self, mail: Mail) -> None:
        with self._lock:
            self._queue.append(mail)

    def pending(self) -> int:
        with self._lock:
            return len(self._queue)
