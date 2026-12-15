"""Email sender abstraction for security and workspace notifications."""

import logging
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger("app.email")


@dataclass(frozen=True)
class SentEmailMessage:
    """Captured email metadata/payload for in-memory test assertions."""

    recipient: str
    template: str
    subject: str
    action_url: str


class EmailSender(Protocol):
    """Protocol for outbound transactional security emails."""

    def send_password_reset_email(self, *, to_email: str, reset_url: str) -> None:
        """Dispatch a password-reset email."""
        ...

    def send_workspace_invitation_email(
        self,
        *,
        to_email: str,
        workspace_name: str,
        invitation_url: str,
    ) -> None:
        """Dispatch a workspace invitation email."""
        ...


class DevLogEmailSender:
    """Safe development email sender that logs delivery metadata only."""

    def send_password_reset_email(self, *, to_email: str, reset_url: str) -> None:
        # Never log raw reset tokens or complete reset URLs containing tokens
        _ = reset_url
        logger.info(
            "Simulated password reset email dispatch (recipient_domain=%s).",
            to_email.split("@")[-1] if "@" in to_email else "unknown",
        )

    def send_workspace_invitation_email(
        self,
        *,
        to_email: str,
        workspace_name: str,
        invitation_url: str,
    ) -> None:
        _ = invitation_url
        logger.info(
            "Simulated workspace invitation email dispatch (workspace=%s, recipient_domain=%s).",
            workspace_name,
            to_email.split("@")[-1] if "@" in to_email else "unknown",
        )


@dataclass
class InMemoryEmailSender:
    """Test double capturing outbound emails in memory."""

    sent_messages: list[SentEmailMessage] = field(default_factory=list)

    def send_password_reset_email(self, *, to_email: str, reset_url: str) -> None:
        self.sent_messages.append(
            SentEmailMessage(
                recipient=to_email,
                template="password_reset",
                subject="Reset your RootCause AI password",
                action_url=reset_url,
            )
        )

    def send_workspace_invitation_email(
        self,
        *,
        to_email: str,
        workspace_name: str,
        invitation_url: str,
    ) -> None:
        self.sent_messages.append(
            SentEmailMessage(
                recipient=to_email,
                template="workspace_invitation",
                subject=f"Invitation to {workspace_name} on RootCause AI",
                action_url=invitation_url,
            )
        )
