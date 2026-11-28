"""
database.py — SQLite Database Setup & Simple Helper Functions
-------------------------------------------------------------
Stores all users, OTPs, bus routes, stops, student approval requests,
live bus GPS locations, wait requests, and notifications.
Uses Python's built-in `sqlite3` module (no external database server needed).
"""

import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta

import config


def get_connection():
    """Open a connection to the SQLite database with dictionary-style rows."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def hash_password(password):
    """Hash a password securely using SHA-256 with a random salt."""
    salt = secrets.token_hex(8)
    hashed = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return f"{salt}${hashed}"


def verify_password(password, stored_hash):
    """Verify a plain password against the stored 'salt$hash' string."""
    if "$" not in stored_hash:
        return False
    salt, expected_hash = stored_hash.split("$", 1)
    actual_hash = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return secrets.compare_digest(actual_hash, expected_hash)


def current_time_str():
    """Return a clean human-readable timestamp like '08:15:30 AM'."""
    return datetime.now().strftime("%I:%M:%S %p")


def init_db():
    """Create all database tables if they do not exist yet, and seed default routes."""
    conn = get_connection()
    cur = conn.cursor()

    # 1. Users table (both students and drivers)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student', 'driver')),
            is_verified INTEGER DEFAULT 0,
            auth_token TEXT,
            student_lat REAL,
            student_lng REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 2. OTP Verification Codes table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS otp_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            otp_code TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
    """)

    # 3. Bus Routes table (each bus route has 1 driver and max 30 students)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_name TEXT NOT NULL,
            bus_number TEXT NOT NULL,
            driver_id INTEGER NOT NULL,
            destination_name TEXT NOT NULL,
            destination_lat REAL NOT NULL,
            destination_lng REAL NOT NULL,
            max_capacity INTEGER DEFAULT 30,
            is_sharing_location INTEGER DEFAULT 0,
            bus_lat REAL,
            bus_lng REAL,
            last_updated TEXT,
            FOREIGN KEY (driver_id) REFERENCES users(id)
        )
    """)

    # 4. Bus Stops table (stores arrival_time and departure_time per stop)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS stops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL,
            stop_order INTEGER NOT NULL,
            stop_name TEXT NOT NULL,
            lat REAL NOT NULL,
            lng REAL NOT NULL,
            status TEXT DEFAULT 'upcoming',
            arrival_time TEXT,
            departure_time TEXT,
            FOREIGN KEY (route_id) REFERENCES routes(id)
        )
    """)

    # 5. Student Bus Route Requests & Enrollments (Pending -> Approved / Rejected)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bus_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER UNIQUE NOT NULL,
            route_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'rejected')),
            pickup_point_name TEXT,
            pickup_lat REAL,
            pickup_lng REAL,
            requested_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (student_id) REFERENCES users(id),
            FOREIGN KEY (route_id) REFERENCES routes(id)
        )
    """)

    # 6. Student "WAIT! I'm Late" Requests (Pending -> OK / Denied)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wait_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            route_id INTEGER NOT NULL,
            expected_time TEXT NOT NULL,
            message TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'approved', 'denied')),
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            responded_at TEXT,
            FOREIGN KEY (student_id) REFERENCES users(id),
            FOREIGN KEY (route_id) REFERENCES routes(id)
        )
    """)

    # 7. Notifications table (for automatic bus arrival/departure & wait responses)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            category TEXT DEFAULT 'info',
            is_read INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    conn.commit()
    _seed_default_data(conn)
    conn.close()


def _seed_default_data(conn):
    """
    Create a default demo driver and bus route with realistic stops
    so the prototype works immediately on first launch.
    Default Driver Login: driver@bus.com / Driver@123
    """
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) AS cnt FROM routes")
    if cur.fetchone()["cnt"] > 0:
        return  # Already seeded

    # Create default verified driver
    cur.execute(
        """
        INSERT OR IGNORE INTO users (name, email, password_hash, role, is_verified)
        VALUES (?, ?, ?, 'driver', 1)
        """,
        ("Rajesh Kumar", "driver@bus.com", hash_password("Driver@123")),
    )
    driver_row = cur.execute("SELECT id FROM users WHERE email = 'driver@bus.com'").fetchone()
    driver_id = driver_row["id"]

    # Create Route 1 (Ghaziabad / NCR sample route with real map coordinates)
    cur.execute(
        """
        INSERT INTO routes (
            route_name, bus_number, driver_id,
            destination_name, destination_lat, destination_lng,
            max_capacity, is_sharing_location, bus_lat, bus_lng, last_updated
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        """,
        (
            "Route 1 — Indirapuram to College Campus",
            "UP-14-BT-1024",
            driver_id,
            "Main College Campus Gate",
            28.6758,
            77.4452,
            config.MAX_STUDENTS_PER_BUS,
            28.6415,
            77.3714,
            current_time_str(),
        ),
    )
    route_id = cur.lastrowid

    # Add 5 realistic stops along Route 1
    default_stops = [
        (1, "Indirapuram Habitat Centre", 28.6415, 77.3714),
        (2, "Vaishali Metro Station", 28.6499, 77.3398),
        (3, "Vasundhara Sector 10", 28.6612, 77.3765),
        (4, "Raj Nagar District Centre", 28.6710, 77.4310),
        (5, "Main College Campus Gate", 28.6758, 77.4452),
    ]
    for order, name, lat, lng in default_stops:
        cur.execute(
            """
            INSERT INTO stops (route_id, stop_order, stop_name, lat, lng)
            VALUES (?, ?, ?, ?, ?)
            """,
            (route_id, order, name, lat, lng),
        )

    conn.commit()


# ---------------------------------------------------------------------------
# Simple Reusable Database Helpers
# ---------------------------------------------------------------------------

def save_otp(email, otp_code):
    """Store a fresh OTP for the given email address."""
    expires_at = (datetime.now() + timedelta(minutes=config.OTP_EXPIRY_MINUTES)).isoformat()
    conn = get_connection()
    conn.execute("DELETE FROM otp_codes WHERE email = ?", (email,))
    conn.execute(
        "INSERT INTO otp_codes (email, otp_code, expires_at) VALUES (?, ?, ?)",
        (email, otp_code, expires_at),
    )
    conn.commit()
    conn.close()


def check_and_consume_otp(email, otp_code):
    """Verify the OTP matches and has not expired. Marks the user as verified."""
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM otp_codes WHERE email = ? AND otp_code = ?",
        (email, otp_code),
    ).fetchone()

    if not row:
        conn.close()
        return False, "Invalid OTP code. Please check your email and try again."

    if datetime.now() > datetime.fromisoformat(row["expires_at"]):
        conn.execute("DELETE FROM otp_codes WHERE email = ?", (email,))
        conn.commit()
        conn.close()
        return False, "OTP has expired. Please request a new OTP."

    conn.execute("UPDATE users SET is_verified = 1 WHERE email = ?", (email,))
    conn.execute("DELETE FROM otp_codes WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    return True, "Email verified successfully! You can now log in."


def add_notification(conn, user_id, title, message, category="info"):
    """Insert a notification for a specific user."""
    conn.execute(
        """
        INSERT INTO notifications (user_id, title, message, category, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, title, message, category, current_time_str()),
    )


def notify_all_bus_students(conn, route_id, title, message, category="bus"):
    """Automatically notify ALL approved students registered on this bus route."""
    students = conn.execute(
        "SELECT student_id FROM bus_requests WHERE route_id = ? AND status = 'approved'",
        (route_id,),
    ).fetchall()
    for row in students:
        add_notification(conn, row["student_id"], title, message, category)
    return len(students)
