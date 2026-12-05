"""
seed_demo_data.py — Populate Sample Bus Roster (Up to 30 Students + 1 Driver)
-----------------------------------------------------------------------------
Run this script once before presenting to your teacher if you want the bus
to already have students enrolled (default: 28 approved students + 1 pending
request so 2 seats stay open for live signup demo!).

Usage:
    python3 seed_demo_data.py
"""

import database as db

SAMPLE_NAMES = [
    "Aarav Sharma", "Ananya Verma", "Rohan Gupta", "Priya Singh", "Kabir Mehta",
    "Ishita Nair", "Vivaan Joshi", "Diya Patel", "Aditya Rao", "Sneha Kulkarni",
    "Arjun Malhotra", "Kavya Reddy", "Siddharth Jain", "Meera Iyer", "Devansh Tiwari",
    "Riya Chauhan", "Pranav Saxena", "Nisha Agarwal", "Harsh Vardhan", "Pooja Mishra",
    "Karan Kapoor", "Tanya Bhatia", "Nikhil Yadav", "Shreya Pandey", "Manav Sinha",
    "Aisha Khan", "Varun Dubey", "Simran Kaur", "Yash Thakur",
]


def seed():
    db.init_db()
    conn = db.get_connection()
    route = conn.execute("SELECT * FROM routes ORDER BY id LIMIT 1").fetchone()
    stops = conn.execute(
        "SELECT * FROM stops WHERE route_id = ? ORDER BY stop_order", (route["id"],)
    ).fetchall()

    pw_hash = db.hash_password("Student@123")
    added = 0

    for idx, full_name in enumerate(SAMPLE_NAMES, start=1):
        email = f"student{idx}@college.edu"
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            continue

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO users (name, email, password_hash, role, is_verified, student_lat, student_lng)
            VALUES (?, ?, ?, 'student', 1, ?, ?)
            """,
            (
                full_name,
                email,
                pw_hash,
                stops[idx % (len(stops) - 1)]["lat"] + 0.0012,
                stops[idx % (len(stops) - 1)]["lng"] - 0.0010,
            ),
        )
        student_id = cur.lastrowid
        assigned_stop = stops[idx % (len(stops) - 1)]

        # First 28 students are approved; student 29 is left as 'pending' for demo!
        status = "approved" if idx <= 28 else "pending"
        cur.execute(
            """
            INSERT INTO bus_requests (student_id, route_id, status, pickup_point_name, pickup_lat, pickup_lng)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (student_id, route["id"], status, assigned_stop["stop_name"], assigned_stop["lat"], assigned_stop["lng"]),
        )
        added += 1

    conn.commit()
    conn.close()
    print(f"Done! Added {added} demo students (28 approved + 1 pending request).")
    print("You can log in as any demo student using: student1@college.edu / Student@123")
    print("Default Driver Login: driver@bus.com / Driver@123")


if __name__ == "__main__":
    seed()
