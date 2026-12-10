import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "hostelite-secret-key"

DATABASE = "hostelite.db"

# ---------------- DATABASE ---------------- #

def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(error):
    db = g.pop('db', None)
    if db:
        db.close()


def init_db():
    db = get_db()

    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE,
        email TEXT,
        password TEXT,
        role TEXT
    );

    CREATE TABLE IF NOT EXISTS rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        room_no TEXT UNIQUE,
        capacity INTEGER,
        status TEXT
    );

    CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        room_no TEXT,
        contact TEXT,
        fees_status TEXT,
        user_id INTEGER
    );

    CREATE TABLE IF NOT EXISTS complaints (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_name TEXT,
        complaint TEXT,
        status TEXT
    );

    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_name TEXT,
        amount REAL,
        status TEXT,
        month TEXT
    );

    CREATE TABLE IF NOT EXISTS notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        content TEXT,
        date TEXT
    );
    """)

    # DEFAULT ADMIN
    admin = db.execute("SELECT * FROM users WHERE role='admin'").fetchone()
    if not admin:
        db.execute(
            "INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)",
            ("admin", "admin@hostelite.com", generate_password_hash("admin123"), "admin")
        )

    db.commit()

# ---------------- AUTH ---------------- #

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Access denied!", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return wrapper

# ---------------- ROUTES ---------------- #

@app.route("/")
def index():
    return render_template("index.html")


# -------- REGISTER (STUDENT ONLY) -------- #

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        db = get_db()

        username = request.form["username"]
        email = request.form["email"]
        password = request.form["password"]

        # CHECK DUPLICATE USERNAME
        existing_user = db.execute(
            "SELECT * FROM users WHERE username=?",
            (username,)
        ).fetchone()

        if existing_user:
            flash("⚠️ Username already exists!", "danger")
            return redirect(url_for("register"))

        db.execute(
            "INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)",
            (username, email, generate_password_hash(password), "student")
        )
        db.commit()

        flash("✅ Account created successfully!", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


# -------- LOGIN -------- #

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        db = get_db()

        user = db.execute(
            "SELECT * FROM users WHERE username=?",
            (request.form["username"],)
        ).fetchone()

        if user and check_password_hash(user["password"], request.form["password"]):
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["username"] = user["username"]

            return redirect(url_for("dashboard"))
        else:
            flash("❌ Invalid username or password", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ---------------- DASHBOARD ---------------- #

@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()

    if session["role"] == "admin":
        total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        available_rooms = db.execute("SELECT COUNT(*) FROM rooms WHERE status='Available'").fetchone()[0]
        pending_complaints = db.execute("SELECT COUNT(*) FROM complaints WHERE status='Pending'").fetchone()[0]
        fees_due = db.execute("SELECT COUNT(*) FROM payments WHERE status='Unpaid'").fetchone()[0]

        notices = db.execute("SELECT * FROM notices ORDER BY id DESC LIMIT 5").fetchall()

        return render_template("dashboard_admin.html",
                               total_students=total_students,
                               available_rooms=available_rooms,
                               pending_complaints=pending_complaints,
                               fees_due=fees_due,
                               recent_notices=notices)
    else:
        complaints = db.execute(
            "SELECT * FROM complaints WHERE student_name=?",
            (session["username"],)
        ).fetchall()

        notices = db.execute("SELECT * FROM notices ORDER BY id DESC").fetchall()

        return render_template("dashboard_student.html",
                               my_complaints=complaints,
                               notices=notices)


# ---------------- ROOMS ---------------- #

@app.route("/rooms", methods=["GET", "POST"])
@login_required
def rooms():
    db = get_db()

    if request.method == "POST" and session.get("role") == "admin":
        db.execute(
            "INSERT INTO rooms (room_no, capacity, status) VALUES (?, ?, ?)",
            (request.form["room_no"], request.form["capacity"], request.form["status"])
        )
        db.commit()

    rooms = db.execute("SELECT * FROM rooms").fetchall()
    return render_template("rooms.html", rooms=rooms)


@app.route("/toggle_room/<int:room_id>")
@admin_required
def toggle_room(room_id):
    db = get_db()

    room = db.execute("SELECT * FROM rooms WHERE id=?", (room_id,)).fetchone()

    new_status = "Available" if room["status"] == "Occupied" else "Occupied"

    db.execute("UPDATE rooms SET status=? WHERE id=?", (new_status, room_id))
    db.commit()

    return redirect(url_for("rooms"))


@app.route("/delete_room/<int:room_id>")
@admin_required
def delete_room(room_id):
    db = get_db()
    db.execute("DELETE FROM rooms WHERE id=?", (room_id,))
    db.commit()
    return redirect(url_for("rooms"))


# ---------------- STUDENTS ---------------- #

@app.route("/students", methods=["GET", "POST"])
@admin_required
def students():
    db = get_db()

    if request.method == "POST":
        db.execute(
            "INSERT INTO students (name, room_no, contact, fees_status) VALUES (?, ?, ?, ?)",
            (request.form["name"], request.form["room_no"], request.form["contact"], request.form["fees_status"])
        )
        db.commit()

    students = db.execute("SELECT * FROM students").fetchall()
    rooms = db.execute("SELECT * FROM rooms").fetchall()

    return render_template("students.html", students=students, rooms=rooms)


@app.route("/delete_student/<int:student_id>")
@admin_required
def delete_student(student_id):
    db = get_db()
    db.execute("DELETE FROM students WHERE id=?", (student_id,))
    db.commit()
    return redirect(url_for("students"))


# ---------------- COMPLAINTS ---------------- #

@app.route("/complaints", methods=["GET", "POST"])
@login_required
def complaints():
    db = get_db()

    if request.method == "POST":
        db.execute(
            "INSERT INTO complaints (student_name, complaint, status) VALUES (?, ?, 'Pending')",
            (session["username"], request.form["complaint"])
        )
        db.commit()

    if session.get("role") == "admin":
        data = db.execute("SELECT * FROM complaints").fetchall()
    else:
        data = db.execute(
            "SELECT * FROM complaints WHERE student_name=?",
            (session["username"],)
        ).fetchall()

    return render_template("complaints.html", complaints=data)


@app.route("/resolve_complaint/<int:complaint_id>")
@admin_required
def resolve_complaint(complaint_id):
    db = get_db()
    db.execute("UPDATE complaints SET status='Resolved' WHERE id=?", (complaint_id,))
    db.commit()
    return redirect(url_for("complaints"))


@app.route("/delete_complaint/<int:complaint_id>")
@admin_required
def delete_complaint(complaint_id):
    db = get_db()
    db.execute("DELETE FROM complaints WHERE id=?", (complaint_id,))
    db.commit()
    return redirect(url_for("complaints"))


# ---------------- PAYMENTS ---------------- #

@app.route("/payments", methods=["GET", "POST"])
@login_required
def payments():
    db = get_db()

    if request.method == "POST" and session.get("role") == "admin":
        db.execute(
            "INSERT INTO payments (student_name, amount, status, month) VALUES (?, ?, 'Unpaid', ?)",
            (request.form["student_name"], request.form["amount"], request.form["month"])
        )
        db.commit()

    if session.get("role") == "admin":
        data = db.execute("SELECT * FROM payments").fetchall()
    else:
        data = db.execute(
            "SELECT * FROM payments WHERE student_name=?",
            (session["username"],)
        ).fetchall()

    students = db.execute("SELECT * FROM students").fetchall()

    return render_template("payments.html", payments=data, students=students)


@app.route("/toggle_payment/<int:payment_id>")
@admin_required
def toggle_payment(payment_id):
    db = get_db()

    payment = db.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()

    new_status = "Paid" if payment["status"] == "Unpaid" else "Unpaid"

    db.execute("UPDATE payments SET status=? WHERE id=?", (new_status, payment_id))
    db.commit()

    return redirect(url_for("payments"))


# ---------------- NOTICES ---------------- #

@app.route("/notices", methods=["GET", "POST"])
@login_required
def notices():
    db = get_db()

    if request.method == "POST" and session.get("role") == "admin":
        db.execute(
            "INSERT INTO notices (title, content, date) VALUES (?, ?, ?)",
            (request.form["title"], request.form["content"], datetime.now().strftime("%Y-%m-%d"))
        )
        db.commit()

    data = db.execute("SELECT * FROM notices ORDER BY id DESC").fetchall()
    return render_template("notices.html", notices=data)


@app.route("/delete_notice/<int:notice_id>")
@admin_required
def delete_notice(notice_id):
    db = get_db()
    db.execute("DELETE FROM notices WHERE id=?", (notice_id,))
    db.commit()
    return redirect(url_for("notices"))


# ---------------- RUN ---------------- #

if __name__ == "__main__":
    with app.app_context():
        init_db()

    app.run(debug=True)