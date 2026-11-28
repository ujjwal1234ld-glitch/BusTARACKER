"""
app.py — Main Python Server for the Bus Tracking System
-------------------------------------------------------
Pure Python standard library web server (zero pip dependencies required!).
Serves:
  1. The interactive Web UI & Live Map from the `static/` folder
  2. Clean JSON API endpoints for Students and Bus Drivers

Run locally:
    python3 app.py

Run 24/7 in the Cloud (Render):
    Render automatically sets the PORT environment variable and runs `python3 app.py`.
"""

import json
import mimetypes
import os
import secrets
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import config
import database as db
import email_service
import location_helper
import validators

# Simple in-memory cache for place searches (avoids repeating identical Nominatim calls)
PLACE_SEARCH_CACHE = {}


class BusTrackerHandler(BaseHTTPRequestHandler):
    """Handles all HTTP GET and POST requests for the Bus Tracking System."""

    def log_message(self, format_str, *args):
        print(f"[SERVER] {self.address_string()} - {format_str % args}")

    # ------------------------------------------------------------------
    # Small Helper Methods for JSON Responses & Authentication
    # ------------------------------------------------------------------
    def send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def get_current_user(self):
        """Read Bearer token from Authorization header and return the logged-in user."""
        auth_header = self.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return None
        token = auth_header.replace("Bearer ", "", 1).strip()
        if not token:
            return None

        conn = db.get_connection()
        user = conn.execute("SELECT * FROM users WHERE auth_token = ?", (token,)).fetchone()
        conn.close()
        return dict(user) if user else None

    def serve_static_file(self, rel_path):
        """Serve HTML, CSS, JS, and manifest files from the `static/` folder."""
        if rel_path in ("", "/"):
            rel_path = "index.html"
        else:
            rel_path = rel_path.lstrip("/")

        safe_path = os.path.normpath(os.path.join(config.STATIC_DIR, rel_path))
        if not safe_path.startswith(os.path.abspath(config.STATIC_DIR)) or not os.path.isfile(safe_path):
            self.send_json({"error": "File not found."}, status=404)
            return

        mime_type, _ = mimetypes.guess_type(safe_path)
        with open(safe_path, "rb") as f:
            content = f.read()

        self.send_response(200)
        self.send_header("Content-Type", mime_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    # ------------------------------------------------------------------
    # HTTP Method Routers
    # ------------------------------------------------------------------
    def do_OPTIONS(self):
        self.send_json({"ok": True}, status=200)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            return self.send_json({"status": "running", "demo_mode": config.DEMO_MODE})
        if path == "/api/me":
            return self.handle_me()
        if path == "/api/routes":
            return self.handle_list_routes()
        if path == "/api/search-place":
            query = parse_qs(parsed.query).get("q", [""])[0].strip()
            return self.handle_search_place(query)
        if path == "/api/student/dashboard":
            return self.handle_student_dashboard()
        if path == "/api/driver/dashboard":
            return self.handle_driver_dashboard()

        return self.serve_static_file(path)

    def do_POST(self):
        path = urlparse(self.path).path
        data = self.read_json_body()

        routes = {
            "/api/signup": self.handle_signup,
            "/api/verify-otp": self.handle_verify_otp,
            "/api/resend-otp": self.handle_resend_otp,
            "/api/login": self.handle_login,
            "/api/student/select-route": self.handle_student_select_route,
            "/api/student/location": self.handle_student_location,
            "/api/student/wait-request": self.handle_student_wait_request,
            "/api/driver/review-student": self.handle_driver_review_student,
            "/api/driver/set-pickup": self.handle_driver_set_pickup,
            "/api/driver/set-destination": self.handle_driver_set_destination,
            "/api/driver/add-stop": self.handle_driver_add_stop,
            "/api/driver/delete-stop": self.handle_driver_delete_stop,
            "/api/driver/location": self.handle_driver_location,
            "/api/driver/stop-sharing": self.handle_driver_stop_sharing,
            "/api/driver/mark-stop": self.handle_driver_mark_stop,
            "/api/driver/reset-trip": self.handle_driver_reset_trip,
            "/api/driver/respond-wait": self.handle_driver_respond_wait,
            "/api/notifications/mark-read": self.handle_mark_notifications_read,
        }

        handler_fn = routes.get(path)
        if handler_fn:
            return handler_fn(data)
        return self.send_json({"error": f"Unknown API endpoint: {path}"}, status=404)

    # ------------------------------------------------------------------
    # Free OpenStreetMap Place Search (Nominatim Proxy with Caching)
    # ------------------------------------------------------------------
    def handle_search_place(self, query):
        """Search a place name using OpenStreetMap Nominatim (free, no API key)."""
        if len(query) < 2:
            return self.send_json({"error": "Please enter at least 2 characters to search."}, status=400)

        cache_key = query.lower()
        if cache_key in PLACE_SEARCH_CACHE:
            return self.send_json({"results": PLACE_SEARCH_CACHE[cache_key]})

        encoded_q = urllib.parse.quote(query)
        url = f"https://nominatim.openstreetmap.org/search?format=json&limit=5&q={encoded_q}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "BusTrackingSystemStudentProject/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw_items = json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            return self.send_json({"error": f"Place search unavailable right now: {err}"}, status=502)

        results = []
        for item in raw_items:
            display = item.get("display_name", "")
            short_name = display.split(",")[0].strip() if display else query
            results.append({
                "name": short_name,
                "display_name": display,
                "lat": float(item["lat"]),
                "lng": float(item["lon"]),
            })

        PLACE_SEARCH_CACHE[cache_key] = results
        return self.send_json({"results": results})

    # ------------------------------------------------------------------
    # 1. Authentication & Email OTP Verification
    # ------------------------------------------------------------------
    def handle_signup(self, data):
        is_valid, err_msg = validators.validate_signup_data(data)
        if not is_valid:
            return self.send_json({"error": err_msg}, status=400)

        name = data["name"].strip()
        email = data["email"].strip().lower()
        password = data["password"]
        role = data["role"]

        conn = db.get_connection()
        existing = conn.execute("SELECT id, is_verified FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            conn.close()
            return self.send_json({"error": "An account with this email already exists."}, status=409)

        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO users (name, email, password_hash, role, is_verified)
            VALUES (?, ?, ?, ?, 0)
            """,
            (name, email, db.hash_password(password), role),
        )
        new_user_id = cur.lastrowid

        if role == "driver":
            cur.execute(
                """
                INSERT INTO routes (
                    route_name, bus_number, driver_id,
                    destination_name, destination_lat, destination_lng,
                    max_capacity, bus_lat, bus_lng, last_updated
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"Route — {name}'s Bus",
                    f"UP-14-BT-{1024 + new_user_id}",
                    new_user_id,
                    "Main College Campus Gate",
                    28.6758,
                    77.4452,
                    config.MAX_STUDENTS_PER_BUS,
                    28.6415,
                    77.3714,
                    db.current_time_str(),
                ),
            )
            route_id = cur.lastrowid
            default_stops = [
                (1, "City Centre Stop", 28.6415, 77.3714),
                (2, "Metro Junction Stop", 28.6550, 77.3920),
                (3, "Main College Campus Gate", 28.6758, 77.4452),
            ]
            for order, sname, slat, slng in default_stops:
                cur.execute(
                    "INSERT INTO stops (route_id, stop_order, stop_name, lat, lng) VALUES (?, ?, ?, ?, ?)",
                    (route_id, order, sname, slat, slng),
                )

        conn.commit()
        conn.close()

        otp_code = email_service.generate_otp()
        db.save_otp(email, otp_code)
        mail_result = email_service.send_otp_email(email, name, otp_code)

        response = {
            "message": f"Account created! Please enter the 6-digit OTP sent to {email}.",
            "email": email,
            "demo_mode": mail_result["demo_mode"],
        }
        if mail_result["demo_mode"]:
            response["demo_otp"] = otp_code

        return self.send_json(response, status=201)

    def handle_verify_otp(self, data):
        email = str(data.get("email", "")).strip().lower()
        otp_code = str(data.get("otp", "")).strip()

        if not email or not otp_code:
            return self.send_json({"error": "Email and 6-digit OTP are required."}, status=400)

        ok, msg = db.check_and_consume_otp(email, otp_code)
        if not ok:
            return self.send_json({"error": msg}, status=400)
        return self.send_json({"message": msg})

    def handle_resend_otp(self, data):
        email = str(data.get("email", "")).strip().lower()
        conn = db.get_connection()
        user = conn.execute("SELECT name, is_verified FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()

        if not user:
            return self.send_json({"error": "No account found with this email."}, status=404)
        if user["is_verified"]:
            return self.send_json({"error": "This account is already verified. Please log in."}, status=400)

        otp_code = email_service.generate_otp()
        db.save_otp(email, otp_code)
        mail_result = email_service.send_otp_email(email, user["name"], otp_code)

        response = {"message": f"New OTP sent to {email}.", "demo_mode": mail_result["demo_mode"]}
        if mail_result["demo_mode"]:
            response["demo_otp"] = otp_code
        return self.send_json(response)

    def handle_login(self, data):
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))

        valid_email, err = validators.validate_email(email)
        if not valid_email:
            return self.send_json({"error": err}, status=400)

        conn = db.get_connection()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not user or not db.verify_password(password, user["password_hash"]):
            conn.close()
            return self.send_json({"error": "Invalid email or password."}, status=401)

        if not user["is_verified"]:
            conn.close()
            return self.send_json(
                {"error": "Email not verified yet. Please verify your OTP first.", "needs_otp": True},
                status=403,
            )

        token = secrets.token_hex(24)
        conn.execute("UPDATE users SET auth_token = ? WHERE id = ?", (token, user["id"]))
        conn.commit()
        conn.close()

        return self.send_json({
            "token": token,
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
            },
        })

    def handle_me(self):
        user = self.get_current_user()
        if not user:
            return self.send_json({"error": "Unauthorized"}, status=401)
        return self.send_json({
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
            }
        })

    # ------------------------------------------------------------------
    # 2. Public Bus Routes Listing
    # ------------------------------------------------------------------
    def handle_list_routes(self):
        conn = db.get_connection()
        rows = conn.execute("""
            SELECT r.*, u.name AS driver_name, u.email AS driver_email,
                   (SELECT COUNT(*) FROM bus_requests br
                    WHERE br.route_id = r.id AND br.status = 'approved') AS enrolled_count
            FROM routes r
            JOIN users u ON u.id = r.driver_id
            ORDER BY r.id
        """).fetchall()

        result = []
        for r in rows:
            stops = conn.execute(
                "SELECT id, stop_order, stop_name, lat, lng FROM stops WHERE route_id = ? ORDER BY stop_order",
                (r["id"],),
            ).fetchall()
            item = dict(r)
            item["stops"] = [dict(s) for s in stops]
            result.append(item)

        conn.close()
        return self.send_json({"routes": result})

    # ------------------------------------------------------------------
    # 3. Student Endpoints
    # ------------------------------------------------------------------
    def handle_student_select_route(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "student":
            return self.send_json({"error": "Student login required."}, status=403)

        route_id = data.get("route_id")
        if not route_id:
            return self.send_json({"error": "Please select a bus route."}, status=400)

        conn = db.get_connection()
        route = conn.execute("SELECT * FROM routes WHERE id = ?", (route_id,)).fetchone()
        if not route:
            conn.close()
            return self.send_json({"error": "Selected bus route not found."}, status=404)

        enrolled = conn.execute(
            "SELECT COUNT(*) AS cnt FROM bus_requests WHERE route_id = ? AND status = 'approved'",
            (route_id,),
        ).fetchone()["cnt"]
        if enrolled >= route["max_capacity"]:
            conn.close()
            return self.send_json({"error": "This bus is already full (30/30 students)."}, status=400)

        existing = conn.execute("SELECT id FROM bus_requests WHERE student_id = ?", (user["id"],)).fetchone()
        if existing:
            conn.execute(
                "UPDATE bus_requests SET route_id = ?, status = 'pending', requested_at = CURRENT_TIMESTAMP WHERE student_id = ?",
                (route_id, user["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO bus_requests (student_id, route_id, status) VALUES (?, ?, 'pending')",
                (user["id"], route_id),
            )

        db.add_notification(
            conn,
            route["driver_id"],
            "New Student Route Request",
            f"{user['name']} ({user['email']}) requested to join {route['route_name']}.",
            category="request",
        )
        conn.commit()
        conn.close()
        return self.send_json({"message": "Request sent to the bus driver for approval!"})

    def handle_student_dashboard(self):
        user = self.get_current_user()
        if not user or user["role"] != "student":
            return self.send_json({"error": "Student login required."}, status=403)

        conn = db.get_connection()
        req = conn.execute("SELECT * FROM bus_requests WHERE student_id = ?", (user["id"],)).fetchone()

        notifications = [
            dict(n)
            for n in conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 25",
                (user["id"],),
            ).fetchall()
        ]

        if not req:
            conn.close()
            return self.send_json({
                "enrollment": None,
                "student_location": {"lat": user["student_lat"], "lng": user["student_lng"]},
                "notifications": notifications,
            })

        route = conn.execute(
            """
            SELECT r.*, u.name AS driver_name, u.email AS driver_email
            FROM routes r
            JOIN users u ON u.id = r.driver_id
            WHERE r.id = ?
            """,
            (req["route_id"],),
        ).fetchone()

        enrollment = dict(req)
        if req["status"] != "approved":
            conn.close()
            return self.send_json({
                "enrollment": enrollment,
                "route_summary": {"route_name": route["route_name"], "bus_number": route["bus_number"]},
                "student_location": {"lat": user["student_lat"], "lng": user["student_lng"]},
                "notifications": notifications,
            })

        stops = [
            dict(s)
            for s in conn.execute(
                "SELECT * FROM stops WHERE route_id = ? ORDER BY stop_order",
                (route["id"],),
            ).fetchall()
        ]
        wait_history = [
            dict(w)
            for w in conn.execute(
                "SELECT * FROM wait_requests WHERE student_id = ? ORDER BY id DESC LIMIT 10",
                (user["id"],),
            ).fetchall()
        ]
        conn.close()

        return self.send_json({
            "enrollment": enrollment,
            "route": dict(route),
            "stops": stops,
            "student_location": {"lat": user["student_lat"], "lng": user["student_lng"]},
            "wait_requests": wait_history,
            "notifications": notifications,
        })

    def handle_student_location(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "student":
            return self.send_json({"error": "Student login required."}, status=403)

        try:
            lat = float(data.get("lat"))
            lng = float(data.get("lng"))
        except (TypeError, ValueError):
            return self.send_json({"error": "Valid latitude and longitude are required."}, status=400)

        conn = db.get_connection()
        conn.execute("UPDATE users SET student_lat = ?, student_lng = ? WHERE id = ?", (lat, lng, user["id"]))
        conn.commit()
        conn.close()
        return self.send_json({"message": "Your location updated."})

    def handle_student_wait_request(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "student":
            return self.send_json({"error": "Student login required."}, status=403)

        expected_time = str(data.get("expected_time", "")).strip()
        message = str(data.get("message", "")).strip()
        if not expected_time:
            return self.send_json({"error": "Please mention what time you will reach the bus."}, status=400)

        conn = db.get_connection()
        req = conn.execute(
            "SELECT * FROM bus_requests WHERE student_id = ? AND status = 'approved'",
            (user["id"],),
        ).fetchone()
        if not req:
            conn.close()
            return self.send_json({"error": "You must be approved on a bus route first."}, status=403)

        route = conn.execute("SELECT * FROM routes WHERE id = ?", (req["route_id"],)).fetchone()
        conn.execute(
            """
            INSERT INTO wait_requests (student_id, route_id, expected_time, message, status)
            VALUES (?, ?, ?, ?, 'pending')
            """,
            (user["id"], route["id"], expected_time, message),
        )
        db.add_notification(
            conn,
            route["driver_id"],
            "WAIT Request from Late Student",
            f"{user['name']} is running late and will arrive by {expected_time}. {message}".strip(),
            category="wait",
        )
        conn.commit()
        conn.close()
        return self.send_json({"message": f"Wait request sent to driver ({expected_time})!"})

    # ------------------------------------------------------------------
    # 4. Driver Endpoints
    # ------------------------------------------------------------------
    def _get_driver_route(self, conn, driver_id):
        return conn.execute("SELECT * FROM routes WHERE driver_id = ? LIMIT 1", (driver_id,)).fetchone()

    def handle_driver_dashboard(self):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        if not route:
            conn.close()
            return self.send_json({"error": "No bus route assigned to this driver."}, status=404)

        pending_students = [
            dict(r)
            for r in conn.execute(
                """
                SELECT br.id AS request_id, br.student_id, u.name, u.email, br.requested_at
                FROM bus_requests br
                JOIN users u ON u.id = br.student_id
                WHERE br.route_id = ? AND br.status = 'pending'
                ORDER BY br.id DESC
                """,
                (route["id"],),
            ).fetchall()
        ]

        approved_students = [
            dict(r)
            for r in conn.execute(
                """
                SELECT br.id AS request_id, br.student_id, u.name, u.email,
                       br.pickup_point_name, br.pickup_lat, br.pickup_lng
                FROM bus_requests br
                JOIN users u ON u.id = br.student_id
                WHERE br.route_id = ? AND br.status = 'approved'
                ORDER BY u.name
                """,
                (route["id"],),
            ).fetchall()
        ]

        stops = [
            dict(s)
            for s in conn.execute(
                "SELECT * FROM stops WHERE route_id = ? ORDER BY stop_order",
                (route["id"],),
            ).fetchall()
        ]

        wait_requests = [
            dict(w)
            for w in conn.execute(
                """
                SELECT w.*, u.name AS student_name, u.email AS student_email
                FROM wait_requests w
                JOIN users u ON u.id = w.student_id
                WHERE w.route_id = ?
                ORDER BY CASE WHEN w.status = 'pending' THEN 0 ELSE 1 END, w.id DESC
                LIMIT 20
                """,
                (route["id"],),
            ).fetchall()
        ]

        notifications = [
            dict(n)
            for n in conn.execute(
                "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 20",
                (user["id"],),
            ).fetchall()
        ]

        conn.close()
        return self.send_json({
            "route": dict(route),
            "student_count": len(approved_students),
            "max_capacity": route["max_capacity"],
            "pending_students": pending_students,
            "approved_students": approved_students,
            "stops": stops,
            "wait_requests": wait_requests,
            "notifications": notifications,
        })

    def handle_driver_review_student(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        request_id = data.get("request_id")
        decision = data.get("decision")
        if decision not in ("approved", "rejected"):
            return self.send_json({"error": "Decision must be 'approved' or 'rejected'."}, status=400)

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        req = conn.execute(
            "SELECT * FROM bus_requests WHERE id = ? AND route_id = ?",
            (request_id, route["id"]),
        ).fetchone()
        if not req:
            conn.close()
            return self.send_json({"error": "Student request not found."}, status=404)

        if decision == "approved":
            enrolled = conn.execute(
                "SELECT COUNT(*) AS cnt FROM bus_requests WHERE route_id = ? AND status = 'approved'",
                (route["id"],),
            ).fetchone()["cnt"]
            if enrolled >= route["max_capacity"]:
                conn.close()
                return self.send_json({"error": "Bus is full (30/30 students)."}, status=400)

            first_stop = conn.execute(
                "SELECT stop_name, lat, lng FROM stops WHERE route_id = ? ORDER BY stop_order LIMIT 1",
                (route["id"],),
            ).fetchone()
            pickup_name = first_stop["stop_name"] if first_stop else "Assigned Stop"
            pickup_lat = first_stop["lat"] if first_stop else route["bus_lat"]
            pickup_lng = first_stop["lng"] if first_stop else route["bus_lng"]

            conn.execute(
                """
                UPDATE bus_requests
                SET status = 'approved', pickup_point_name = ?, pickup_lat = ?, pickup_lng = ?
                WHERE id = ?
                """,
                (pickup_name, pickup_lat, pickup_lng, request_id),
            )
            db.add_notification(
                conn,
                req["student_id"],
                "Bus Route Approved!",
                f"Driver {user['name']} approved you for {route['route_name']}. Pickup point: {pickup_name}.",
                category="success",
            )
        else:
            conn.execute("UPDATE bus_requests SET status = 'rejected' WHERE id = ?", (request_id,))
            db.add_notification(
                conn,
                req["student_id"],
                "Bus Route Request Rejected",
                f"Driver {user['name']} declined your request for {route['route_name']}.",
                category="danger",
            )

        conn.commit()
        conn.close()
        return self.send_json({"message": f"Student request marked as {decision}."})

    def handle_driver_set_pickup(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        student_id = data.get("student_id")
        stop_id = data.get("stop_id")

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        stop = conn.execute(
            "SELECT * FROM stops WHERE id = ? AND route_id = ?",
            (stop_id, route["id"]),
        ).fetchone()
        if not stop:
            conn.close()
            return self.send_json({"error": "Invalid stop selected."}, status=400)

        conn.execute(
            """
            UPDATE bus_requests
            SET pickup_point_name = ?, pickup_lat = ?, pickup_lng = ?
            WHERE student_id = ? AND route_id = ? AND status = 'approved'
            """,
            (stop["stop_name"], stop["lat"], stop["lng"], student_id, route["id"]),
        )
        db.add_notification(
            conn,
            student_id,
            "Pickup Point Updated",
            f"Your bus driver set your pickup point to: {stop['stop_name']}.",
            category="info",
        )
        conn.commit()
        conn.close()
        return self.send_json({"message": f"Pickup point updated to {stop['stop_name']}."})

    def handle_driver_set_destination(self, data):
        """Driver sets/updates the Destination point (via map search, click, or drag)."""
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        dest_name = str(data.get("destination_name", "")).strip() or "Custom Destination"
        try:
            dest_lat = float(data.get("destination_lat"))
            dest_lng = float(data.get("destination_lng"))
        except (TypeError, ValueError):
            return self.send_json({"error": "Valid destination coordinates are required."}, status=400)

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        conn.execute(
            """
            UPDATE routes
            SET destination_name = ?, destination_lat = ?, destination_lng = ?
            WHERE id = ?
            """,
            (dest_name, dest_lat, dest_lng, route["id"]),
        )
        db.notify_all_bus_students(
            conn,
            route["id"],
            "Destination Updated",
            f"Driver updated today's bus destination to: {dest_name}.",
            category="info",
        )
        conn.commit()
        conn.close()
        return self.send_json({"message": f"Destination updated to {dest_name}."})

    def handle_driver_add_stop(self, data):
        """Driver adds a new Bus Stop point (via map search or map click)."""
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        stop_name = str(data.get("stop_name", "")).strip()
        try:
            lat = float(data.get("lat"))
            lng = float(data.get("lng"))
        except (TypeError, ValueError):
            return self.send_json({"error": "Valid stop coordinates are required."}, status=400)

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        max_order_row = conn.execute(
            "SELECT COALESCE(MAX(stop_order), 0) AS max_ord FROM stops WHERE route_id = ?",
            (route["id"],),
        ).fetchone()
        next_order = max_order_row["max_ord"] + 1
        if not stop_name:
            stop_name = f"Bus Stop {next_order}"

        conn.execute(
            "INSERT INTO stops (route_id, stop_order, stop_name, lat, lng) VALUES (?, ?, ?, ?, ?)",
            (route["id"], next_order, stop_name, lat, lng),
        )
        conn.commit()
        conn.close()
        return self.send_json({"message": f"Added bus stop '{stop_name}' on the map!"}, status=201)

    def handle_driver_delete_stop(self, data):
        """Driver removes a Bus Stop from the route and re-numbers remaining stops."""
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        stop_id = data.get("stop_id")
        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        conn.execute("DELETE FROM stops WHERE id = ? AND route_id = ?", (stop_id, route["id"]))

        remaining = conn.execute(
            "SELECT id FROM stops WHERE route_id = ? ORDER BY stop_order, id",
            (route["id"],),
        ).fetchall()
        for idx, row in enumerate(remaining, start=1):
            conn.execute("UPDATE stops SET stop_order = ? WHERE id = ?", (idx, row["id"]))

        conn.commit()
        conn.close()
        return self.send_json({"message": "Bus stop removed."})

    def handle_driver_location(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        try:
            lat = float(data.get("lat"))
            lng = float(data.get("lng"))
        except (TypeError, ValueError):
            return self.send_json({"error": "Valid latitude and longitude are required."}, status=400)

        now_str = db.current_time_str()
        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])

        conn.execute(
            """
            UPDATE routes
            SET is_sharing_location = 1, bus_lat = ?, bus_lng = ?, last_updated = ?
            WHERE id = ?
            """,
            (lat, lng, now_str, route["id"]),
        )

        stops = [
            dict(s)
            for s in conn.execute(
                "SELECT * FROM stops WHERE route_id = ? ORDER BY stop_order",
                (route["id"],),
            ).fetchall()
        ]
        events = location_helper.check_stop_events(lat, lng, stops)
        triggered = []

        for ev in events:
            stop = ev["stop"]
            if ev["type"] == "arrived":
                conn.execute(
                    "UPDATE stops SET status = 'arrived', arrival_time = ? WHERE id = ?",
                    (now_str, stop["id"]),
                )
                count = db.notify_all_bus_students(
                    conn,
                    route["id"],
                    f"Bus Arrived at {stop['stop_name']}",
                    f"Bus {route['bus_number']} has arrived at {stop['stop_name']} at {now_str}.",
                    category="arrival",
                )
                triggered.append(f"Arrived at {stop['stop_name']} (notified {count} students)")

            elif ev["type"] == "departed":
                conn.execute(
                    "UPDATE stops SET status = 'departed', departure_time = ? WHERE id = ?",
                    (now_str, stop["id"]),
                )
                count = db.notify_all_bus_students(
                    conn,
                    route["id"],
                    f"Bus Departed from {stop['stop_name']}",
                    f"Bus {route['bus_number']} departed from {stop['stop_name']} at {now_str}.",
                    category="departure",
                )
                triggered.append(f"Departed from {stop['stop_name']} (notified {count} students)")

        conn.commit()
        conn.close()
        return self.send_json({
            "message": "Live location updated.",
            "last_updated": now_str,
            "auto_events": triggered,
        })

    def handle_driver_stop_sharing(self, _data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        conn.execute("UPDATE routes SET is_sharing_location = 0 WHERE id = ?", (route["id"],))
        conn.commit()
        conn.close()
        return self.send_json({"message": "Live location sharing paused."})

    def handle_driver_mark_stop(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        stop_id = data.get("stop_id")
        action = data.get("action")
        if action not in ("arrived", "departed"):
            return self.send_json({"error": "Action must be 'arrived' or 'departed'."}, status=400)

        now_str = db.current_time_str()
        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        stop = conn.execute(
            "SELECT * FROM stops WHERE id = ? AND route_id = ?",
            (stop_id, route["id"]),
        ).fetchone()
        if not stop:
            conn.close()
            return self.send_json({"error": "Stop not found."}, status=404)

        if action == "arrived":
            conn.execute(
                "UPDATE stops SET status = 'arrived', arrival_time = ? WHERE id = ?",
                (now_str, stop_id),
            )
            conn.execute(
                "UPDATE routes SET is_sharing_location = 1, bus_lat = ?, bus_lng = ?, last_updated = ? WHERE id = ?",
                (stop["lat"], stop["lng"], now_str, route["id"]),
            )
            count = db.notify_all_bus_students(
                conn,
                route["id"],
                f"Bus Arrived at {stop['stop_name']}",
                f"Bus {route['bus_number']} has arrived at {stop['stop_name']} at {now_str}.",
                category="arrival",
            )
        else:
            conn.execute(
                "UPDATE stops SET status = 'departed', departure_time = ? WHERE id = ?",
                (now_str, stop_id),
            )
            count = db.notify_all_bus_students(
                conn,
                route["id"],
                f"Bus Departed from {stop['stop_name']}",
                f"Bus {route['bus_number']} departed from {stop['stop_name']} at {now_str}.",
                category="departure",
            )

        conn.commit()
        conn.close()
        return self.send_json({"message": f"Stop marked {action} at {now_str} (notified {count} students)."})

    def handle_driver_reset_trip(self, _data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        conn.execute(
            "UPDATE stops SET status = 'upcoming', arrival_time = NULL, departure_time = NULL WHERE route_id = ?",
            (route["id"],),
        )
        conn.commit()
        conn.close()
        return self.send_json({"message": "Trip stop timings reset for a new run."})

    def handle_driver_respond_wait(self, data):
        user = self.get_current_user()
        if not user or user["role"] != "driver":
            return self.send_json({"error": "Driver login required."}, status=403)

        wait_id = data.get("wait_id")
        decision = data.get("decision")
        if decision not in ("approved", "denied"):
            return self.send_json({"error": "Decision must be 'approved' or 'denied'."}, status=400)

        now_str = db.current_time_str()
        conn = db.get_connection()
        route = self._get_driver_route(conn, user["id"])
        wreq = conn.execute(
            "SELECT * FROM wait_requests WHERE id = ? AND route_id = ?",
            (wait_id, route["id"]),
        ).fetchone()
        if not wreq:
            conn.close()
            return self.send_json({"error": "Wait request not found."}, status=404)

        conn.execute(
            "UPDATE wait_requests SET status = ?, responded_at = ? WHERE id = ?",
            (decision, now_str, wait_id),
        )

        if decision == "approved":
            db.add_notification(
                conn,
                wreq["student_id"],
                "Driver Said OK — Bus Will Wait!",
                f"Your wait request (ETA {wreq['expected_time']}) was APPROVED by driver {user['name']} at {now_str}. Please hurry!",
                category="success",
            )
        else:
            db.add_notification(
                conn,
                wreq["student_id"],
                "Wait Request Denied",
                f"Your wait request (ETA {wreq['expected_time']}) was DENIED by driver {user['name']} at {now_str}. The bus cannot wait.",
                category="danger",
            )

        conn.commit()
        conn.close()
        return self.send_json({"message": f"Student notified that wait request was {decision}."})

    def handle_mark_notifications_read(self, _data):
        user = self.get_current_user()
        if not user:
            return self.send_json({"error": "Unauthorized"}, status=401)
        conn = db.get_connection()
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
        conn.commit()
        conn.close()
        return self.send_json({"message": "Notifications marked as read."})


def main():
    db.init_db()
    server = ThreadingHTTPServer((config.HOST, config.PORT), BusTrackerHandler)
    print("=" * 60)
    print(f"  Bus Tracking System running at http://localhost:{config.PORT}")
    print(f"  Demo Mode (Console/UI OTP): {'ON' if config.DEMO_MODE else 'OFF (Real SMTP)'}")
    print("  Default Driver Login: driver@bus.com / Driver@123")
    print("=" * 60)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()


if __name__ == "__main__":
    main()
