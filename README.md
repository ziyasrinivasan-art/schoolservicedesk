# School Service Desk (Flask + PostgreSQL)

The app uses PostgreSQL for facility and booking records.

## Setup
1. Install Python 3.10+ and PostgreSQL.
2. Create an application role and database (replace the example password):
   ```sql
   CREATE ROLE school_service_desk_app LOGIN PASSWORD 'choose_a_password';
   CREATE DATABASE school_service_desk OWNER school_service_desk_app;
   ```
3. Apply the schema and seed the facilities:
   ```powershell
   psql -h 127.0.0.1 -U school_service_desk_app -d school_service_desk -f schema.sql
   ```
4. In the project directory: `python -m venv .venv`, activate it, and run `pip install -r requirements.txt`.
5. Copy `.env.example` to `.env` and set the PostgreSQL password and a random `SECRET_KEY`.
6. Run `python app.py`; open `http://127.0.0.1:5000`.

## Features
- Create, read, update and cancel bookings in PostgreSQL.
- Live availability indicator and server-side validation.
- Same lab/date overlapping slots are blocked, including partial overlaps and exact duplicates. Adjacent slots are allowed.
- Pending and Approved bookings reserve the time. Cancelled/Rejected do not.
- PostgreSQL facility row locks serialize simultaneous booking requests for the same lab.
- Demo edit/cancel buttons are **not authenticated**. Add user login, ownership checks, CSRF protection and permissions before publishing online.
- Four distinct labs: Biology, Chemistry, Physics, Computer. Computer is used as the fourth lab.

## Test scenarios
Book Biology 10:00-12:00 on a future date. Try 10:00-12:00, 11:00-11:30, 09:00-11:00, and 11:30-13:00: all must fail. 12:00-13:00 succeeds. Chemistry at 10:00-12:00 succeeds. Cancel the first booking, then its slot becomes free.
