"""
config.py — Central Configuration for the Bus Tracking System
-------------------------------------------------------------
All settings are kept in one place so the code is easy to read and modify.
Environment variables are used automatically when deployed to the Cloud (Render).
"""

import os

# Server Settings (Render sets the PORT environment variable automatically)
HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 5000))

# Database file path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE_DIR, "bus_tracker.db"))
STATIC_DIR = os.path.join(BASE_DIR, "static")

# Bus Capacity Rule (Max students allowed per bus)
MAX_STUDENTS_PER_BUS = 30

# OTP Verification Settings
OTP_EXPIRY_MINUTES = 10

# Geofence Distances (in meters) for Automatic Arrival & Departure Detection
STOP_ARRIVAL_RADIUS_METERS = 150    # Bus within 150m of stop -> "Arrived"
STOP_DEPARTURE_RADIUS_METERS = 220  # Bus moves > 220m away   -> "Departed"

# Optional Real Email (Gmail SMTP) Settings for OTP Delivery
# To send real emails, set SMTP_EMAIL and SMTP_APP_PASSWORD in your environment
# (or in Render -> Environment Variables).
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))
SMTP_EMAIL = os.environ.get("SMTP_EMAIL", "")
SMTP_APP_PASSWORD = os.environ.get("SMTP_APP_PASSWORD", "")

# Demo Mode: If SMTP_EMAIL is not configured, OTP is printed in the server console
# AND returned to the UI banner so you can easily demonstrate signup to your teacher.
DEMO_MODE = (SMTP_EMAIL == "" or SMTP_APP_PASSWORD == "")
