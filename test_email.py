"""
Standalone SMTP test script.
Run this directly to test your email configuration without going through
the login flow. Prints the *real* underlying error if something's wrong.

Usage:
    py test_email.py your-actual-email@example.com
"""
import os
import sys
import smtplib
import ssl
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv()

SMTP_HOST = os.environ.get("SMTP_HOST")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD")
SMTP_FROM_EMAIL = os.environ.get("SMTP_FROM_EMAIL", SMTP_USERNAME)

print("--- Loaded SMTP configuration ---")
print(f"SMTP_HOST:      {SMTP_HOST!r}")
print(f"SMTP_PORT:      {SMTP_PORT!r}")
print(f"SMTP_USERNAME:  {SMTP_USERNAME!r}")
print(f"SMTP_PASSWORD:  {'set (' + str(len(SMTP_PASSWORD)) + ' chars)' if SMTP_PASSWORD else 'NOT SET'}")
print(f"SMTP_FROM_EMAIL:{SMTP_FROM_EMAIL!r}")
print("----------------------------------")

if not SMTP_HOST or not SMTP_USERNAME or not SMTP_PASSWORD:
    print("\nERROR: One or more SMTP_* variables are missing from your .env file.")
    print("Check that .env is in the same folder you're running this script from,")
    print("and that it contains SMTP_HOST, SMTP_USERNAME, and SMTP_PASSWORD.")
    sys.exit(1)

if len(sys.argv) < 2:
    print("\nUsage: py test_email.py your-actual-email@example.com")
    sys.exit(1)

to_email = sys.argv[1]

msg = EmailMessage()
msg["Subject"] = "FinBee SMTP test"
msg["From"] = SMTP_FROM_EMAIL
msg["To"] = to_email
msg.set_content("This is a test email from the FinBee SMTP test script. If you received this, your SMTP configuration works.")

print(f"\nAttempting to send a test email to {to_email} via {SMTP_HOST}:{SMTP_PORT} ...\n")

try:
    context = ssl.create_default_context()
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
        server.set_debuglevel(1)  # prints the full SMTP conversation
        server.starttls(context=context)
        server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.send_message(msg)
    print("\nSUCCESS: email sent without errors. Check your inbox (and spam folder).")
except Exception as e:
    print(f"\nFAILED: {type(e).__name__}: {e}")
    print("\nThis is the real underlying error — see the troubleshooting guide for what it usually means.")
    sys.exit(1)