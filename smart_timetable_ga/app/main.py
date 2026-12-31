"""Flask application factory, authentication, RBAC, CRUD, GA endpoint, and exports."""

from functools import wraps
import json
import os
import secrets
from typing import Any, Callable, Dict, List

from flask import (
    Flask,
    Response,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from app.database import DB_PATH, get_db, init_db, seed_demo_data
from app.exports import generate_timetable_pdf, generate_timetable_xlsx
from app.genetic_algorithm import (
    ClassroomInfo,
    LectureRequirement,
    TimetableGeneticAlgorithm,
)


def create_app(db_path: str = DB_PATH) -> Flask:
    """Create and configure the Flask application."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "templates"),
        static_folder=os.path.join(base_dir, "static"),
    )
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))
    app.config["DB_PATH"] = db_path
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    init_db(db_path)
    seed_demo_data(db_path)

    @app.before_request
    def load_logged_in_user() -> None:
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(16)
        user_id = session.get("user_id")
        if user_id is None:
            g.user = None
        else:
            conn = get_db(app.config["DB_PATH"])
            g.user = conn.execute(
                """
                SELECT u.id, u.username, u.email, u.full_name, r.name AS role
                FROM users u
                JOIN roles r ON u.role_id = r.id
                WHERE u.id = ?
                """,
                (user_id,),
            ).fetchone()
            conn.close()

    @app.context_processor
    def inject_globals() -> Dict[str, Any]:
        return {
            "current_user": g.get("user"),
            "csrf_token": session.get("csrf_token", ""),
        }

    def verify_csrf() -> None:
        token = (
            request.headers.get("X-CSRF-Token")
            or request.form.get("csrf_token")
            or (request.get_json(silent=True) or {}).get("csrf_token")
        )
        if not token or token != session.get("csrf_token"):
            abort(403, description="Invalid CSRF token.")

    def login_required(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            if g.user is None:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Authentication required"}), 401
                return redirect(url_for("login"))
            return fn(*args, **kwargs)

        return wrapper

    def role_required(*roles: str) -> Callable:
        def decorator(fn: Callable) -> Callable:
            @wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                if g.user is None:
                    if request.path.startswith("/api/"):
                        return jsonify({"error": "Authentication required"}), 401
                    return redirect(url_for("login"))
                if g.user["role"] not in roles:
                    if request.path.startswith("/api/"):
                        return jsonify({"error": "Forbidden: insufficient permissions"}), 403
                    abort(403)
                return fn(*args, **kwargs)

            return wrapper

        return decorator

    # ------------------------------------------------------------------
    # Auth Routes
    # ------------------------------------------------------------------
    @app.route("/")
    def index() -> Any:
        if g.user is None:
            return redirect(url_for("login"))
        role = g.user["role"]
        if role == "admin":
            return redirect(url_for("admin_dashboard"))
        if role == "faculty":
            return redirect(url_for("faculty_dashboard"))
        return redirect(url_for("student_dashboard"))

    @app.route("/login", methods=["GET", "POST"])
    def login() -> Any:
        if request.method == "POST":
            verify_csrf()
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            conn = get_db(app.config["DB_PATH"])
            user = conn.execute(
                """
                SELECT u.id, u.username, u.password_hash, u.full_name, r.name AS role
                FROM users u
                JOIN roles r ON u.role_id = r.id
                WHERE u.username = ? OR u.email = ?
                """,
                (username, username),
            ).fetchone()
            conn.close()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["id"]
                session["csrf_token"] = secrets.token_hex(16)
                return redirect(url_for("index"))
            return render_template("login.html", error="Invalid username or password.")
        return render_template("login.html")

    @app.route("/logout", methods=["POST", "GET"])
    def logout() -> Any:
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------------
    # Role Dashboards
    # ------------------------------------------------------------------
    @app.route("/admin")
    @role_required("admin")
    def admin_dashboard() -> Any:
        return render_template("admin_dashboard.html")

    @app.route("/faculty")
    @role_required("faculty")
    def faculty_dashboard() -> Any:
        return render_template("faculty_dashboard.html")

    @app.route("/student")
    @role_required("student")
    def student_dashboard() -> Any:
        return render_template("student_dashboard.html")

    # ------------------------------------------------------------------
    # Admin Dashboard Stats & Overview API
    # ------------------------------------------------------------------
    @app.route("/api/admin/stats", methods=["GET"])
    @role_required("admin")
    def api_admin_stats() -> Any:
        conn = get_db(app.config["DB_PATH"])
        stats = {
            "total_faculty": conn.execute("SELECT COUNT(*) FROM faculty").fetchone()[0],
            "total_subjects": conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
            "total_classrooms": conn.execute("SELECT COUNT(*) FROM classrooms").fetchone()[0],
            "total_batches": conn.execute("SELECT COUNT(*) FROM student_batches").fetchone()[0],
            "total_students": conn.execute("SELECT COUNT(*) FROM students").fetchone()[0],
            "total_lectures": conn.execute("SELECT COUNT(*) FROM timetable_entries").fetchone()[0],
            "total_timetables": conn.execute("SELECT COUNT(*) FROM timetables").fetchone()[0],
            "open_reports": conn.execute("SELECT COUNT(*) FROM conflict_reports WHERE status='Open'").fetchone()[0],
        }
        latest_tt = conn.execute(
            "SELECT * FROM timetables ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.close()
        if latest_tt:
            stats["latest_timetable"] = dict(latest_tt)
            stats["conflicts_count"] = latest_tt["conflicts_count"]
            stats["generation_status"] = latest_tt["status"]
        else:
            stats["latest_timetable"] = None
            stats["conflicts_count"] = 0
            stats["generation_status"] = "Not Generated"
        return jsonify(stats)

    # ------------------------------------------------------------------
    # CRUD: Departments
    # ------------------------------------------------------------------
    @app.route("/api/departments", methods=["GET", "POST"])
    @login_required
    def api_departments() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [dict(r) for r in conn.execute("SELECT * FROM departments ORDER BY code").fetchall()]
            conn.close()
            return jsonify(rows)
        if g.user["role"] != "admin":
            conn.close()
            return jsonify({"error": "Forbidden"}), 403
        verify_csrf()
        data = request.get_json(force=True)
        code = (data.get("code") or "").strip().upper()
        name = (data.get("name") or "").strip()
        if not code or not name:
            conn.close()
            return jsonify({"error": "Code and name are required"}), 400
        try:
            cur = conn.execute("INSERT INTO departments (code, name) VALUES (?, ?)", (code, name))
            conn.commit()
            new_id = cur.lastrowid
        except Exception as exc:
            conn.close()
            return jsonify({"error": str(exc)}), 400
        conn.close()
        return jsonify({"id": new_id, "code": code, "name": name}), 201

    @app.route("/api/departments/<int:dept_id>", methods=["DELETE"])
    @role_required("admin")
    def api_delete_department(dept_id: int) -> Any:
        verify_csrf()
        conn = get_db(app.config["DB_PATH"])
        conn.execute("DELETE FROM departments WHERE id = ?", (dept_id,))
        conn.commit()
        conn.close()
        return jsonify({"deleted": dept_id})

    # ------------------------------------------------------------------
    # CRUD: Faculty
    # ------------------------------------------------------------------
    @app.route("/api/faculty", methods=["GET", "POST"])
    @login_required
    def api_faculty() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT f.id, f.employee_id, f.designation, f.max_hours_per_week,
                           f.department_id, d.code AS department_code,
                           u.full_name, u.email, u.username
                    FROM faculty f
                    JOIN departments d ON f.department_id = d.id
                    LEFT JOIN users u ON f.user_id = u.id
                    ORDER BY f.employee_id
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        if g.user["role"] != "admin":
            conn.close()
            return jsonify({"error": "Forbidden"}), 403
        verify_csrf()
        data = request.get_json(force=True)
        full_name = (data.get("full_name") or "").strip()
        email = (data.get("email") or "").strip()
        username = (data.get("username") or "").strip() or email.split("@")[0]
        password = data.get("password") or "faculty123"
        emp_id = (data.get("employee_id") or "").strip()
        dept_id = int(data.get("department_id") or 1)
        designation = (data.get("designation") or "Assistant Professor").strip()
        max_hours = int(data.get("max_hours_per_week") or 18)

        if not full_name or not email or not emp_id:
            conn.close()
            return jsonify({"error": "Full name, email, and employee ID are required"}), 400
        try:
            role_id = conn.execute("SELECT id FROM roles WHERE name='faculty'").fetchone()["id"]
            u_cur = conn.execute(
                "INSERT INTO users (username, email, password_hash, role_id, full_name) VALUES (?, ?, ?, ?, ?)",
                (username, email, generate_password_hash(password, method="pbkdf2:sha256"), role_id, full_name),
            )
            f_cur = conn.execute(
                "INSERT INTO faculty (user_id, department_id, employee_id, designation, max_hours_per_week) VALUES (?, ?, ?, ?, ?)",
                (u_cur.lastrowid, dept_id, emp_id, designation, max_hours),
            )
            conn.commit()
            new_id = f_cur.lastrowid
        except Exception as exc:
            conn.close()
            return jsonify({"error": str(exc)}), 400
        conn.close()
        return jsonify({"id": new_id, "employee_id": emp_id, "full_name": full_name}), 201

    @app.route("/api/faculty/<int:fac_id>", methods=["DELETE"])
    @role_required("admin")
    def api_delete_faculty(fac_id: int) -> Any:
        verify_csrf()
        conn = get_db(app.config["DB_PATH"])
        conn.execute("DELETE FROM faculty WHERE id = ?", (fac_id,))
        conn.commit()
        conn.close()
        return jsonify({"deleted": fac_id})

    # ------------------------------------------------------------------
    # CRUD: Subjects
    # ------------------------------------------------------------------
    @app.route("/api/subjects", methods=["GET", "POST"])
    @login_required
    def api_subjects() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT s.*, d.code AS department_code, u.full_name AS faculty_name
                    FROM subjects s
                    JOIN departments d ON s.department_id = d.id
                    LEFT JOIN faculty f ON s.faculty_id = f.id
                    LEFT JOIN users u ON f.user_id = u.id
                    ORDER BY s.semester, s.code
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        if g.user["role"] != "admin":
            conn.close()
            return jsonify({"error": "Forbidden"}), 403
        verify_csrf()
        data = request.get_json(force=True)
        code = (data.get("code") or "").strip().upper()
        name = (data.get("name") or "").strip()
        dept_id = int(data.get("department_id") or 1)
        semester = int(data.get("semester") or 5)
        lectures = int(data.get("lectures_per_week") or 3)
        is_lab = 1 if data.get("is_lab") else 0
        faculty_id = int(data["faculty_id"]) if data.get("faculty_id") else None
        if not code or not name:
            conn.close()
            return jsonify({"error": "Subject code and name are required"}), 400
        try:
            cur = conn.execute(
                """
                INSERT INTO subjects (code, name, department_id, semester, lectures_per_week, is_lab, faculty_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (code, name, dept_id, semester, lectures, is_lab, faculty_id),
            )
            conn.commit()
            new_id = cur.lastrowid
        except Exception as exc:
            conn.close()
            return jsonify({"error": str(exc)}), 400
        conn.close()
        return jsonify({"id": new_id, "code": code, "name": name}), 201

    @app.route("/api/subjects/<int:sub_id>", methods=["DELETE"])
    @role_required("admin")
    def api_delete_subject(sub_id: int) -> Any:
        verify_csrf()
        conn = get_db(app.config["DB_PATH"])
        conn.execute("DELETE FROM subjects WHERE id = ?", (sub_id,))
        conn.commit()
        conn.close()
        return jsonify({"deleted": sub_id})

    # ------------------------------------------------------------------
    # CRUD: Classrooms
    # ------------------------------------------------------------------
    @app.route("/api/classrooms", methods=["GET", "POST"])
    @login_required
    def api_classrooms() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT c.*, d.code AS department_code
                    FROM classrooms c
                    LEFT JOIN departments d ON c.department_id = d.id
                    ORDER BY c.room_number
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        if g.user["role"] != "admin":
            conn.close()
            return jsonify({"error": "Forbidden"}), 403
        verify_csrf()
        data = request.get_json(force=True)
        room_number = (data.get("room_number") or "").strip().upper()
        building = (data.get("building") or "Main Block").strip()
        capacity = int(data.get("capacity") or 60)
        is_lab = 1 if data.get("is_lab") else 0
        dept_id = int(data["department_id"]) if data.get("department_id") else None
        if not room_number:
            conn.close()
            return jsonify({"error": "Room number is required"}), 400
        try:
            cur = conn.execute(
                "INSERT INTO classrooms (room_number, building, capacity, is_lab, department_id) VALUES (?, ?, ?, ?, ?)",
                (room_number, building, capacity, is_lab, dept_id),
            )
            conn.commit()
            new_id = cur.lastrowid
        except Exception as exc:
            conn.close()
            return jsonify({"error": str(exc)}), 400
        conn.close()
        return jsonify({"id": new_id, "room_number": room_number}), 201

    @app.route("/api/classrooms/<int:room_id>", methods=["DELETE"])
    @role_required("admin")
    def api_delete_classroom(room_id: int) -> Any:
        verify_csrf()
        conn = get_db(app.config["DB_PATH"])
        conn.execute("DELETE FROM classrooms WHERE id = ?", (room_id,))
        conn.commit()
        conn.close()
        return jsonify({"deleted": room_id})

    # ------------------------------------------------------------------
    # CRUD: Student Batches & Students
    # ------------------------------------------------------------------
    @app.route("/api/batches", methods=["GET", "POST"])
    @login_required
    def api_batches() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT b.*, d.code AS department_code
                    FROM student_batches b
                    JOIN departments d ON b.department_id = d.id
                    ORDER BY b.semester, b.division
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        if g.user["role"] != "admin":
            conn.close()
            return jsonify({"error": "Forbidden"}), 403
        verify_csrf()
        data = request.get_json(force=True)
        dept_id = int(data.get("department_id") or 1)
        semester = int(data.get("semester") or 5)
        division = (data.get("division") or "A").strip().upper()
        academic_year = (data.get("academic_year") or "2026-27").strip()
        student_count = int(data.get("student_count") or 60)
        dept_code = conn.execute("SELECT code FROM departments WHERE id=?", (dept_id,)).fetchone()["code"]
        name = f"{dept_code} Sem {semester} - Div {division}"
        try:
            cur = conn.execute(
                """
                INSERT INTO student_batches (department_id, semester, division, academic_year, student_count, name)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (dept_id, semester, division, academic_year, student_count, name),
            )
            conn.commit()
            new_id = cur.lastrowid
        except Exception as exc:
            conn.close()
            return jsonify({"error": str(exc)}), 400
        conn.close()
        return jsonify({"id": new_id, "name": name}), 201

    @app.route("/api/batches/<int:batch_id>", methods=["DELETE"])
    @role_required("admin")
    def api_delete_batch(batch_id: int) -> Any:
        verify_csrf()
        conn = get_db(app.config["DB_PATH"])
        conn.execute("DELETE FROM student_batches WHERE id = ?", (batch_id,))
        conn.commit()
        conn.close()
        return jsonify({"deleted": batch_id})

    @app.route("/api/students", methods=["GET", "POST"])
    @role_required("admin")
    def api_students() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT st.id, st.roll_number, st.batch_id, b.name AS batch_name,
                           u.full_name, u.email, u.username
                    FROM students st
                    JOIN student_batches b ON st.batch_id = b.id
                    JOIN users u ON st.user_id = u.id
                    ORDER BY st.roll_number
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        verify_csrf()
        data = request.get_json(force=True)
        full_name = (data.get("full_name") or "").strip()
        email = (data.get("email") or "").strip()
        username = (data.get("username") or "").strip() or email.split("@")[0]
        password = data.get("password") or "student123"
        roll_number = (data.get("roll_number") or "").strip().upper()
        batch_id = int(data.get("batch_id") or 1)
        if not full_name or not email or not roll_number:
            conn.close()
            return jsonify({"error": "Full name, email, and roll number are required"}), 400
        try:
            role_id = conn.execute("SELECT id FROM roles WHERE name='student'").fetchone()["id"]
            u_cur = conn.execute(
                "INSERT INTO users (username, email, password_hash, role_id, full_name) VALUES (?, ?, ?, ?, ?)",
                (username, email, generate_password_hash(password, method="pbkdf2:sha256"), role_id, full_name),
            )
            s_cur = conn.execute(
                "INSERT INTO students (user_id, batch_id, roll_number) VALUES (?, ?, ?)",
                (u_cur.lastrowid, batch_id, roll_number),
            )
            conn.commit()
            new_id = s_cur.lastrowid
        except Exception as exc:
            conn.close()
            return jsonify({"error": str(exc)}), 400
        conn.close()
        return jsonify({"id": new_id, "roll_number": roll_number}), 201

    @app.route("/api/students/<int:student_id>", methods=["DELETE"])
    @role_required("admin")
    def api_delete_student(student_id: int) -> Any:
        verify_csrf()
        conn = get_db(app.config["DB_PATH"])
        conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
        conn.commit()
        conn.close()
        return jsonify({"deleted": student_id})

    # ------------------------------------------------------------------
    # Timings & Conflict Reports
    # ------------------------------------------------------------------
    @app.route("/api/timings", methods=["GET"])
    @login_required
    def api_timings() -> Any:
        conn = get_db(app.config["DB_PATH"])
        rows = [dict(r) for r in conn.execute("SELECT * FROM timings ORDER BY period_number").fetchall()]
        conn.close()
        return jsonify(rows)

    @app.route("/api/conflict-reports", methods=["GET", "POST"])
    @login_required
    def api_conflict_reports() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT cr.*, u.full_name AS reporter_name, t.name AS timetable_name
                    FROM conflict_reports cr
                    JOIN users u ON cr.reported_by = u.id
                    JOIN timetables t ON cr.timetable_id = t.id
                    ORDER BY cr.created_at DESC
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        verify_csrf()
        data = request.get_json(force=True)
        timetable_id = int(data.get("timetable_id") or 0)
        description = (data.get("description") or "").strip()
        if not timetable_id or not description:
            conn.close()
            return jsonify({"error": "Timetable and description are required"}), 400
        cur = conn.execute(
            "INSERT INTO conflict_reports (timetable_id, reported_by, description) VALUES (?, ?, ?)",
            (timetable_id, g.user["id"], description),
        )
        conn.commit()
        new_id = cur.lastrowid
        conn.close()
        return jsonify({"id": new_id, "status": "Open"}), 201

    @app.route("/api/conflict-reports/<int:report_id>", methods=["PATCH"])
    @role_required("admin")
    def api_resolve_conflict_report(report_id: int) -> Any:
        verify_csrf()
        data = request.get_json(force=True)
        status = data.get("status", "Resolved")
        conn = get_db(app.config["DB_PATH"])
        conn.execute("UPDATE conflict_reports SET status = ? WHERE id = ?", (status, report_id))
        conn.commit()
        conn.close()
        return jsonify({"id": report_id, "status": status})

    @app.route("/api/faculty-availability", methods=["GET", "POST"])
    @login_required
    def api_faculty_availability() -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "GET":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT fa.*, u.full_name AS faculty_name
                    FROM faculty_availability fa
                    JOIN faculty f ON fa.faculty_id = f.id
                    JOIN users u ON f.user_id = u.id
                    ORDER BY fa.faculty_id, fa.day_of_week, fa.period_number
                    """
                ).fetchall()
            ]
            conn.close()
            return jsonify(rows)
        if g.user["role"] != "admin":
            conn.close()
            return jsonify({"error": "Forbidden"}), 403
        verify_csrf()
        data = request.get_json(force=True)
        faculty_id = int(data["faculty_id"])
        day = data["day_of_week"]
        period = int(data["period_number"])
        is_avail = 1 if data.get("is_available") else 0
        conn.execute(
            """
            INSERT INTO faculty_availability (faculty_id, day_of_week, period_number, is_available)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(faculty_id, day_of_week, period_number)
            DO UPDATE SET is_available = excluded.is_available
            """,
            (faculty_id, day, period, is_avail),
        )
        conn.commit()
        conn.close()
        return jsonify({"faculty_id": faculty_id, "day_of_week": day, "period_number": period, "is_available": is_avail})

    @app.route("/api/timetable-entries/<int:entry_id>", methods=["PUT"])
    @role_required("admin")
    def api_edit_timetable_entry(entry_id: int) -> Any:
        verify_csrf()
        data = request.get_json(force=True)
        day = data.get("day_of_week")
        period = int(data.get("period_number"))
        classroom_id = int(data.get("classroom_id"))
        conn = get_db(app.config["DB_PATH"])
        conn.execute(
            "UPDATE timetable_entries SET day_of_week = ?, period_number = ?, classroom_id = ? WHERE id = ?",
            (day, period, classroom_id, entry_id),
        )
        conn.commit()
        conn.close()
        return jsonify({"id": entry_id, "day_of_week": day, "period_number": period, "classroom_id": classroom_id})

    # ------------------------------------------------------------------
    # Genetic Algorithm Timetable Generation
    # ------------------------------------------------------------------
    @app.route("/api/timetables/generate", methods=["POST"])
    @role_required("admin")
    def api_generate_timetable() -> Any:
        verify_csrf()
        data = request.get_json(force=True)
        dept_id = int(data.get("department_id") or 1)
        semester = int(data.get("semester") or 5)
        division = (data.get("division") or "A").strip().upper()
        academic_year = (data.get("academic_year") or "2026-27").strip()
        working_days = data.get("working_days") or ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        periods_per_day = int(data.get("periods_per_day") or 7)
        lunch_period = int(data.get("lunch_period") or 4)
        population_size = int(data.get("population_size") or 60)
        generations = int(data.get("generations") or 120)

        conn = get_db(app.config["DB_PATH"])
        batch = conn.execute(
            "SELECT * FROM student_batches WHERE department_id=? AND semester=? AND division=?",
            (dept_id, semester, division),
        ).fetchone()
        if not batch:
            conn.close()
            return jsonify({"error": f"No student batch found for Sem {semester} Div {division}"}), 400

        subjects = conn.execute(
            "SELECT * FROM subjects WHERE department_id=? AND semester=? AND faculty_id IS NOT NULL",
            (dept_id, semester),
        ).fetchall()
        if not subjects:
            conn.close()
            return jsonify({"error": "No subjects with assigned faculty found for this department/semester"}), 400

        classrooms = conn.execute("SELECT * FROM classrooms").fetchall()
        if not classrooms:
            conn.close()
            return jsonify({"error": "No classrooms available"}), 400

        unavail_rows = conn.execute(
            "SELECT faculty_id, day_of_week, period_number FROM faculty_availability WHERE is_available=0"
        ).fetchall()
        unavail_set = {(r["faculty_id"], r["day_of_week"], r["period_number"]) for r in unavail_rows}

        requirements: List[LectureRequirement] = []
        for sub in subjects:
            for _ in range(sub["lectures_per_week"]):
                requirements.append(
                    LectureRequirement(
                        subject_id=sub["id"],
                        subject_code=sub["code"],
                        subject_name=sub["name"],
                        faculty_id=sub["faculty_id"],
                        batch_id=batch["id"],
                        batch_size=batch["student_count"],
                        is_lab=bool(sub["is_lab"]),
                    )
                )

        room_infos = [
            ClassroomInfo(
                id=r["id"],
                room_number=r["room_number"],
                capacity=r["capacity"],
                is_lab=bool(r["is_lab"]),
            )
            for r in classrooms
        ]

        ga = TimetableGeneticAlgorithm(
            requirements=requirements,
            classrooms=room_infos,
            working_days=working_days,
            periods_per_day=periods_per_day,
            lunch_period=lunch_period,
            unavailable_slots=unavail_set,
            population_size=population_size,
            generations=generations,
        )
        result = ga.run()

        status = "Optimal (Conflict-Free)" if result.hard_violations == 0 else "Generated with Conflicts"
        tt_name = f"{batch['name']} ({academic_year})"
        cur = conn.execute(
            """
            INSERT INTO timetables (
                name, department_id, semester, division, academic_year,
                working_days, periods_per_day, lunch_period,
                initial_fitness, final_fitness, generations_run,
                conflicts_count, hard_violations, soft_penalties,
                status, fitness_history_json, created_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tt_name,
                dept_id,
                semester,
                division,
                academic_year,
                ",".join(working_days),
                periods_per_day,
                lunch_period,
                result.initial_fitness,
                result.final_fitness,
                result.generations_run,
                result.hard_violations,
                result.hard_violations,
                result.soft_penalties,
                status,
                json.dumps(result.fitness_history),
                g.user["id"],
            ),
        )
        tt_id = cur.lastrowid

        for gene in result.best_chromosome:
            conn.execute(
                """
                INSERT INTO timetable_entries (
                    timetable_id, day_of_week, period_number,
                    subject_id, faculty_id, classroom_id, batch_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tt_id,
                    gene.day,
                    gene.period,
                    gene.subject_id,
                    gene.faculty_id,
                    gene.classroom_id,
                    gene.batch_id,
                ),
            )

        conn.commit()
        conn.close()

        return jsonify(
            {
                "timetable_id": tt_id,
                "name": tt_name,
                "initial_fitness": result.initial_fitness,
                "final_fitness": result.final_fitness,
                "generations_run": result.generations_run,
                "hard_violations": result.hard_violations,
                "soft_penalties": result.soft_penalties,
                "status": status,
                "fitness_history": result.fitness_history,
                "conflict_details": result.conflict_details,
            }
        ), 201

    # ------------------------------------------------------------------
    # View & Filter Timetables
    # ------------------------------------------------------------------
    @app.route("/api/timetables", methods=["GET"])
    @login_required
    def api_list_timetables() -> Any:
        conn = get_db(app.config["DB_PATH"])
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT t.*, d.code AS department_code
                FROM timetables t
                JOIN departments d ON t.department_id = d.id
                ORDER BY t.id DESC
                """
            ).fetchall()
        ]
        conn.close()
        return jsonify(rows)

    @app.route("/api/timetables/<int:tt_id>", methods=["GET", "DELETE"])
    @login_required
    def api_timetable_detail(tt_id: int) -> Any:
        conn = get_db(app.config["DB_PATH"])
        if request.method == "DELETE":
            if g.user["role"] != "admin":
                conn.close()
                return jsonify({"error": "Forbidden"}), 403
            verify_csrf()
            conn.execute("DELETE FROM timetables WHERE id = ?", (tt_id,))
            conn.commit()
            conn.close()
            return jsonify({"deleted": tt_id})

        tt = conn.execute("SELECT * FROM timetables WHERE id = ?", (tt_id,)).fetchone()
        if not tt:
            conn.close()
            return jsonify({"error": "Timetable not found"}), 404

        entries = [
            dict(r)
            for r in conn.execute(
                """
                SELECT te.*, s.code AS subject_code, s.name AS subject_name, s.is_lab,
                       u.full_name AS faculty_name, c.room_number, b.name AS batch_name
                FROM timetable_entries te
                JOIN subjects s ON te.subject_id = s.id
                JOIN faculty f ON te.faculty_id = f.id
                JOIN users u ON f.user_id = u.id
                JOIN classrooms c ON te.classroom_id = c.id
                JOIN student_batches b ON te.batch_id = b.id
                WHERE te.timetable_id = ?
                ORDER BY te.day_of_week, te.period_number
                """,
                (tt_id,),
            ).fetchall()
        ]
        conn.close()
        res = dict(tt)
        res["entries"] = entries
        return jsonify(res)

    @app.route("/api/my-schedule", methods=["GET"])
    @login_required
    def api_my_schedule() -> Any:
        """Return personalized schedule for logged-in Faculty or Student."""
        conn = get_db(app.config["DB_PATH"])
        role = g.user["role"]
        if role == "faculty":
            fac = conn.execute("SELECT id FROM faculty WHERE user_id = ?", (g.user["id"],)).fetchone()
            if not fac:
                conn.close()
                return jsonify({"entries": [], "timetable": None})
            entries = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT te.*, s.code AS subject_code, s.name AS subject_name, s.is_lab,
                           u.full_name AS faculty_name, c.room_number, b.name AS batch_name,
                           t.name AS timetable_name, t.working_days, t.periods_per_day, t.lunch_period
                    FROM timetable_entries te
                    JOIN timetables t ON te.timetable_id = t.id
                    JOIN subjects s ON te.subject_id = s.id
                    JOIN faculty f ON te.faculty_id = f.id
                    JOIN users u ON f.user_id = u.id
                    JOIN classrooms c ON te.classroom_id = c.id
                    JOIN student_batches b ON te.batch_id = b.id
                    WHERE te.faculty_id = ?
                    ORDER BY te.day_of_week, te.period_number
                    """,
                    (fac["id"],),
                ).fetchall()
            ]
            conn.close()
            return jsonify({"entries": entries})

        if role == "student":
            st = conn.execute("SELECT batch_id FROM students WHERE user_id = ?", (g.user["id"],)).fetchone()
            if not st:
                conn.close()
                return jsonify({"entries": []})
            entries = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT te.*, s.code AS subject_code, s.name AS subject_name, s.is_lab,
                           u.full_name AS faculty_name, c.room_number, b.name AS batch_name,
                           t.id AS timetable_id, t.name AS timetable_name, t.working_days, t.periods_per_day, t.lunch_period
                    FROM timetable_entries te
                    JOIN timetables t ON te.timetable_id = t.id
                    JOIN subjects s ON te.subject_id = s.id
                    JOIN faculty f ON te.faculty_id = f.id
                    JOIN users u ON f.user_id = u.id
                    JOIN classrooms c ON te.classroom_id = c.id
                    JOIN student_batches b ON te.batch_id = b.id
                    WHERE te.batch_id = ?
                    ORDER BY te.day_of_week, te.period_number
                    """,
                    (st["batch_id"],),
                ).fetchall()
            ]
            conn.close()
            return jsonify({"entries": entries})

        conn.close()
        return jsonify({"entries": []})

    # ------------------------------------------------------------------
    # Export Routes (PDF & Excel)
    # ------------------------------------------------------------------
    @app.route("/api/timetables/<int:tt_id>/export/<fmt>", methods=["GET"])
    @login_required
    def api_export_timetable(tt_id: int, fmt: str) -> Any:
        conn = get_db(app.config["DB_PATH"])
        tt = conn.execute("SELECT * FROM timetables WHERE id = ?", (tt_id,)).fetchone()
        if not tt:
            conn.close()
            return jsonify({"error": "Timetable not found"}), 404

        entries = conn.execute(
            """
            SELECT te.day_of_week, te.period_number, s.code AS subject_code,
                   s.name AS subject_name, u.full_name AS faculty_name, c.room_number
            FROM timetable_entries te
            JOIN subjects s ON te.subject_id = s.id
            JOIN faculty f ON te.faculty_id = f.id
            JOIN users u ON f.user_id = u.id
            JOIN classrooms c ON te.classroom_id = c.id
            WHERE te.timetable_id = ?
            ORDER BY te.day_of_week, te.period_number
            """,
            (tt_id,),
        ).fetchall()
        conn.close()

        days = tt["working_days"].split(",")
        grid: Dict[tuple, str] = {}
        for e in entries:
            grid[(e["day_of_week"], e["period_number"])] = f"{e['subject_code']} ({e['room_number']})"

        headers = ["Period"] + days
        rows: List[List[str]] = []
        for p in range(1, tt["periods_per_day"] + 1):
            if p == tt["lunch_period"]:
                rows.append([f"P{p} (Lunch)"] + ["LUNCH BREAK"] * len(days))
            else:
                rows.append([f"Period {p}"] + [grid.get((d, p), "-") for d in days])

        if fmt == "pdf":
            pdf_bytes = generate_timetable_pdf(
                title=tt["name"],
                subtitle=f"Fitness: {tt['final_fitness']}% | Conflicts: {tt['hard_violations']} | Status: {tt['status']}",
                headers=headers,
                rows=rows,
            )
            return Response(
                pdf_bytes,
                mimetype="application/pdf",
                headers={"Content-Disposition": f"attachment; filename=timetable_{tt_id}.pdf"},
            )
        if fmt == "xlsx":
            xlsx_bytes = generate_timetable_xlsx(
                title=tt["name"],
                headers=headers,
                rows=rows,
            )
            return Response(
                xlsx_bytes,
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": f"attachment; filename=timetable_{tt_id}.xlsx"},
            )
        return jsonify({"error": "Unsupported export format. Use pdf or xlsx."}), 400

    return app
