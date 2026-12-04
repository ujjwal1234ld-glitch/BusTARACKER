"""
email_service.py — OTP Email Verification Sender
------------------------------------------------
Sends a 6-digit verification OTP to the user's registered email address.
- In Production (Cloud): Uses Gmail SMTP via Python's built-in `smtplib`.
- In Prototype/Demo Mode: If SMTP credentials are not set, prints the OTP
  clearly in the server terminal and flags demo_mode=True so testing is effortless.
"""

import random
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import config


def generate_otp():
    """Generate a random 6-digit numeric OTP string."""
    return str(random.randint(100000, 999999))


def send_otp_email(recipient_email, recipient_name, otp_code):
    """
    Send the OTP to recipient_email.
    Returns a dictionary: {"sent": bool, "demo_mode": bool, "message": str}
    """
    # If SMTP is not configured, run in Demo Mode so the prototype still works smoothly
    if config.DEMO_MODE:
        print("=" * 55)
        print(f"[DEMO OTP] To: {recipient_email} ({recipient_name})")
        print(f"[DEMO OTP] Verification Code: {otp_code}")
        print("=" * 55)
        return {
            "sent": True,
            "demo_mode": True,
            "message": "OTP generated in Demo Mode (SMTP not configured).",
        }

    # Build a clean email message
    subject = "Bus Tracker — Your Email Verification OTP"
    body = (
        f"Hello {recipient_name},\n\n"
        f"Your 6-digit OTP to verify your Bus Tracking System account is:\n\n"
        f"    {otp_code}\n\n"
        f"This code expires in {config.OTP_EXPIRY_MINUTES} minutes.\n"
        f"If you did not request this, please ignore this email.\n"
    )

    msg = MIMEMultipart()
    msg["From"] = config.SMTP_EMAIL
    msg["To"] = recipient_email
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT, timeout=15) as server:
            server.starttls()
            server.login(config.SMTP_EMAIL, config.SMTP_APP_PASSWORD)
            server.sendmail(config.SMTP_EMAIL, recipient_email, msg.as_string())
        return {
            "sent": True,
            "demo_mode": False,
            "message": f"OTP sent to {recipient_email}.",
        }
    except Exception as err:
        # Log the error and fall back gracefully so prototype testing never crashes
        print(f"[EMAIL ERROR] Could not send SMTP email: {err}")
        print(f"[FALLBACK OTP] {recipient_email} -> {otp_code}")
        return {
            "sent": False,
            "demo_mode": True,
            "message": f"SMTP error ({err}); fallback OTP logged in console.",
        }
#code complete
