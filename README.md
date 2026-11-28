# Python Bus Tracking System (Prototype)

A clean, modular, **100% pure-Python** Bus Tracking System designed for **1 Driver and up to 30 Students per bus**, with an interactive live map UI and 24/7 cloud deployment support.

## Folder & File Arrangement

```text
bus_tracking_system/
├── app.py                # Main Python web server & API routes (easy to read)
├── config.py             # All settings (port, capacity=30, geofence radius, SMTP)
├── validators.py         # Strict Email, Strong Password, and Name rules
├── database.py           # SQLite database tables & simple helper functions
├── email_service.py      # 6-digit OTP email sender (Gmail SMTP + Demo fallback)
├── location_helper.py    # Haversine GPS distance & auto arrival/departure logic
├── seed_demo_data.py     # Optional script to populate 28 approved + 1 pending student
├── render.yaml           # 24/7 Cloud deployment config for Render
├── Procfile              # Cloud start command
├── requirements.txt      # Zero pip dependencies required!
└── static/               # Frontend UI assets
    ├── index.html        # Login, Signup+OTP, Driver Dashboard & Student Dashboard
    ├── css/style.css     # Clean modern styling
    ├── js/app.js         # Live Leaflet Map, GPS tracking, Simulator & Notifications
    └── manifest.json     # Installable Mobile Web App (PWA) manifest
```

## Quick Start (Run on Your Laptop)

1. Open a terminal inside the `bus_tracking_system/` folder.
2. (Optional) Populate demo students so the bus shows 28/30 students immediately:
   ```bash
   python3 seed_demo_data.py
   ```
3. Start the server:
   ```bash
   python3 app.py
   ```
4. Open your browser at: **http://localhost:5000**

### Default Demo Accounts
- **Bus Driver**: `driver@bus.com` / `Driver@123`
- **Sample Student** (after running `seed_demo_data.py`): `student1@college.edu` / `Student@123`

## How to Demo Every Feature to Your Teacher

1. **Strict Validation**: Try signing up with an invalid email (`abc123`) or weak password (`12345`) — `validators.py` blocks it with clear rules.
2. **Email OTP Verification**: Sign up as a new student with a valid email & strong password (e.g., `Test@1234`). In Demo Mode (default when SMTP is not set), the 6-digit OTP appears in the terminal AND in a Demo OTP helper box so you can verify immediately.
3. **Route Selection & Driver Approval**: Log in as the student -> choose Route 1 -> click **Send Request to Driver**. Log in as Driver (in a second browser tab/incognito window) -> click **Approve** -> the Driver's bus student counter increases (out of 30) and the student unlocks the live map!
4. **Live Map, Pickup Point & Destination**: Driver can assign each student's **Pickup Point** and update the bus **Destination**. The Student's map shows the Live Bus marker, Student's own location, Pickup Point pin, and Destination pin.
5. **Live GPS Sharing & Automatic Arrival/Departure Notifications**: On the Driver Dashboard, click **Start Live GPS** (real phone/laptop GPS) OR click **Demo: Simulate Bus Driving** to watch the bus move stop-by-stop on the map. As the bus reaches each stop, Python automatically logs **Arrival Time** & **Departure Time** and sends notifications to all registered students!
6. **Student "WAIT! I'm Late" Button + Driver OK / Deny**: On the Student Dashboard, click **WAIT! I'm Late**, enter an ETA (e.g. `5 mins`), and send. On the Driver Dashboard, click **OK (Will Wait)** or **Deny** — the student immediately receives a notification with the driver's decision.

## Enabling Real Gmail OTP Emails (Optional)

Set two environment variables before starting `app.py` (or in Render's **Environment** tab):
- `SMTP_EMAIL` = your Gmail address
- `SMTP_APP_PASSWORD` = a 16-character [Google App Password](https://myaccount.google.com/apppasswords)

## Deploy 24/7 in the Cloud (Render — Works When Your Laptop Is Off)

1. Push the `bus_tracking_system` folder to a GitHub repository.
2. Go to [Render](https://render.com) -> **New +** -> **Web Service** -> connect your GitHub repo.
3. Render automatically reads `render.yaml` (`Start Command: python3 app.py`).
4. Click **Create Web Service**. Your Bus Tracking System is now live 24/7 on HTTPS (so phone GPS works on Android & iPhone!).
