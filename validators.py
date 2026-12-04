"""
validators.py — Strict Input Validation Rules
---------------------------------------------
Ensures every user enters valid, clean data during signup and login.
No one can upload junk text in the Email, Password, or Name fields.
"""

import re

# Standard strict email pattern (example: student.name@college.edu)
EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

# Name pattern: only English letters and spaces (2 to 50 characters)
NAME_PATTERN = re.compile(r"^[a-zA-Z ]{2,50}$")

# Special characters allowed for strong passwords
SPECIAL_CHARS = "!@#$%^&*()-_=+[]{}|;:,.<>?/"


def validate_name(name):
    """Check that full name has only letters and spaces (2-50 chars)."""
    if not isinstance(name, str):
        return False, "Full name is required."
    name = name.strip()
    if len(name) < 2 or len(name) > 50:
        return False, "Full name must be between 2 and 50 characters."
    if not NAME_PATTERN.match(name):
        return False, "Full name can only contain letters and spaces (no numbers or symbols)."
    return True, ""


def validate_email(email):
    """Check that email is a valid email address with no spaces or invalid characters."""
    if not isinstance(email, str):
        return False, "Email address is required."
    email = email.strip().lower()
    if not email:
        return False, "Email address cannot be empty."
    if " " in email:
        return False, "Email address cannot contain spaces."
    if not EMAIL_PATTERN.match(email):
        return False, "Please enter a valid email address (e.g., rahul@gmail.com)."
    return True, ""


def validate_password(password):
    """
    Enforce a strong password policy:
      - At least 8 characters long
      - No spaces
      - At least 1 uppercase letter (A-Z)
      - At least 1 lowercase letter (a-z)
      - At least 1 number (0-9)
      - At least 1 special character (!@#$%^&*...)
    """
    if not isinstance(password, str) or not password:
        return False, "Password is required."
    if " " in password:
        return False, "Password cannot contain spaces."
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not any(ch.isupper() for ch in password):
        return False, "Password must include at least one uppercase letter (A-Z)."
    if not any(ch.islower() for ch in password):
        return False, "Password must include at least one lowercase letter (a-z)."
    if not any(ch.isdigit() for ch in password):
        return False, "Password must include at least one number (0-9)."
    if not any(ch in SPECIAL_CHARS for ch in password):
        return False, "Password must include at least one special character (e.g., @, #, $, !)."
    return True, ""


def validate_role(role):
    """Role must strictly be 'student' or 'driver'."""
    if role not in ("student", "driver"):
        return False, "Role must be either 'student' or 'driver'."
    return True, ""


def validate_signup_data(data):
    """Run all signup checks together and return (is_valid, error_message)."""
    checks = [
        validate_name(data.get("name", "")),
        validate_email(data.get("email", "")),
        validate_password(data.get("password", "")),
        validate_role(data.get("role", "")),
    ]
    for is_valid, error_msg in checks:
        if not is_valid:
            return False, error_msg
    return True, ""
#This is the complete code
