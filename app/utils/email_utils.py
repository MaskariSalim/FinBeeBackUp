import os
import smtplib
import ssl
from email.message import EmailMessage

SMTP_HOST = os.environ.get("SMTP_HOST")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")
SMTP_FROM_EMAIL = os.environ.get("SMTP_FROM_EMAIL", SMTP_USERNAME)


def send_otp_email(to_email: str, code: str) -> None:
    """Send a one-time 2FA code by email. Raises if SMTP isn't configured or sending fails,
    so a login attempt fails loudly rather than silently 'succeeding' with no email sent."""
    if not SMTP_HOST or not SMTP_USERNAME or not SMTP_PASSWORD:
        raise RuntimeError(
            "Email is not configured. Set SMTP_HOST, SMTP_USERNAME, and SMTP_PASSWORD "
            "environment variables (see setup instructions)."
        )

    msg = EmailMessage()
    msg["Subject"] = "Your FinBee verification code"
    msg["From"] = SMTP_FROM_EMAIL
    msg["To"] = to_email
    msg.set_content(
        f"Your FinBee verification code is: {code}\n\n"
        "This code expires in 10 minutes. If you didn't try to log in, you can ignore this email."
    )

    context = ssl.create_default_context()
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls(context=context)
        server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.send_message(msg)