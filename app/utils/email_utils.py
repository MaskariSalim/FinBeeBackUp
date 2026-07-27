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
    """Send a one-time login verification code by email. If SMTP is not configured,
    falls back to printing the code to the terminal console for local development."""
    if not SMTP_HOST or not SMTP_USERNAME or not SMTP_PASSWORD:
        print("\n" + "="*60)
        print(f"📧 [LOCAL DEV] EMAIL VERIFICATION CODE")
        print(f"To: {to_email}")
        print(f"Verification Code: {code}")
        print("="*60 + "\n")
        return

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
