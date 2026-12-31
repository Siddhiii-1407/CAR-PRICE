"""SQLite database schema, connection management, and demo data seeding."""

import json
import os
import sqlite3
from werkzeug.security import generate_password_hash

DB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "timetable.db",
)


def get_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Return a SQLite connection with row_factory and foreign keys enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str = DB_PATH) -> None:
    """Create all database tables if they do not exist."""
    conn = get_db(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role_id INTEGER NOT NULL,
            full_name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE RESTRICT
        );

        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS faculty (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            department_id INTEGER NOT NULL,
            employee_id TEXT UNIQUE NOT NULL,
            designation TEXT NOT NULL DEFAULT 'Assistant Professor',
            max_hours_per_week INTEGER NOT NULL DEFAULT 18,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS student_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            department_id INTEGER NOT NULL,
            semester INTEGER NOT NULL,
            division TEXT NOT NULL,
            academic_year TEXT NOT NULL,
            student_count INTEGER NOT NULL DEFAULT 60,
            name TEXT NOT NULL,
            UNIQUE(department_id, semester, division, academic_year),
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE NOT NULL,
            batch_id INTEGER NOT NULL,
            roll_number TEXT UNIQUE NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (batch_id) REFERENCES student_batches(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            department_id INTEGER NOT NULL,
            semester INTEGER NOT NULL,
            lectures_per_week INTEGER NOT NULL DEFAULT 3,
            is_lab INTEGER NOT NULL DEFAULT 0,
            faculty_id INTEGER,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE,
            FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS classrooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_number TEXT UNIQUE NOT NULL,
            building TEXT NOT NULL DEFAULT 'Main Block',
            capacity INTEGER NOT NULL DEFAULT 60,
            is_lab INTEGER NOT NULL DEFAULT 0,
            department_id INTEGER,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS timings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period_number INTEGER UNIQUE NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            is_lunch_break INTEGER NOT NULL DEFAULT 0,
            label TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS faculty_availability (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            faculty_id INTEGER NOT NULL,
            day_of_week TEXT NOT NULL,
            period_number INTEGER NOT NULL,
            is_available INTEGER NOT NULL DEFAULT 1,
            UNIQUE(faculty_id, day_of_week, period_number),
            FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS timetables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            department_id INTEGER NOT NULL,
            semester INTEGER NOT NULL,
            division TEXT NOT NULL,
            academic_year TEXT NOT NULL,
            working_days TEXT NOT NULL,
            periods_per_day INTEGER NOT NULL,
            lunch_period INTEGER NOT NULL DEFAULT 4,
            initial_fitness REAL NOT NULL DEFAULT 0.0,
            final_fitness REAL NOT NULL DEFAULT 0.0,
            generations_run INTEGER NOT NULL DEFAULT 0,
            conflicts_count INTEGER NOT NULL DEFAULT 0,
            hard_violations INTEGER NOT NULL DEFAULT 0,
            soft_penalties REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'Generated',
            fitness_history_json TEXT DEFAULT '[]',
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS timetable_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timetable_id INTEGER NOT NULL,
            day_of_week TEXT NOT NULL,
            period_number INTEGER NOT NULL,
            subject_id INTEGER NOT NULL,
            faculty_id INTEGER NOT NULL,
            classroom_id INTEGER NOT NULL,
            batch_id INTEGER NOT NULL,
            FOREIGN KEY (timetable_id) REFERENCES timetables(id) ON DELETE CASCADE,
            FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
            FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE,
            FOREIGN KEY (classroom_id) REFERENCES classrooms(id) ON DELETE CASCADE,
            FOREIGN KEY (batch_id) REFERENCES student_batches(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS conflict_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timetable_id INTEGER NOT NULL,
            reported_by INTEGER NOT NULL,
            entry_id INTEGER,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (timetable_id) REFERENCES timetables(id) ON DELETE CASCADE,
            FOREIGN KEY (reported_by) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (entry_id) REFERENCES timetable_entries(id) ON DELETE SET NULL
        );
        """
    )
    conn.commit()
    conn.close()


def _hash_pw(pw: str) -> str:
    return generate_password_hash(pw, method="pbkdf2:sha256")


def seed_demo_data(db_path: str = DB_PATH) -> None:
    """Populate initial roles, users, departments, faculty, subjects, rooms, batches, and timings."""
    conn = get_db(db_path)
    cur = conn.cursor()

    existing_roles = cur.execute("SELECT COUNT(*) FROM roles").fetchone()[0]
    if existing_roles > 0:
        conn.close()
        return

    # 1. Roles
    cur.executemany(
        "INSERT INTO roles (name) VALUES (?)",
        [("admin",), ("faculty",), ("student",)],
    )
    role_map = {
        row["name"]: row["id"]
        for row in cur.execute("SELECT id, name FROM roles").fetchall()
    }

    # 2. Departments
    cur.executemany(
        "INSERT INTO departments (code, name) VALUES (?, ?)",
        [
            ("CSE", "Computer Science & Engineering"),
            ("ECE", "Electronics & Communication Engineering"),
            ("IT", "Information Technology"),
        ],
    )
    dept_map = {
        row["code"]: row["id"]
        for row in cur.execute("SELECT id, code FROM departments").fetchall()
    }

    # 3. Users (Admin, Faculty, Student)
    demo_users = [
        ("admin", "admin@college.edu", _hash_pw("admin123"), role_map["admin"], "Dr. A. Sharma (Admin)"),
        ("prof.verma", "verma@college.edu", _hash_pw("faculty123"), role_map["faculty"], "Prof. R. Verma"),
        ("prof.iyer", "iyer@college.edu", _hash_pw("faculty123"), role_map["faculty"], "Dr. S. Iyer"),
        ("prof.patel", "patel@college.edu", _hash_pw("faculty123"), role_map["faculty"], "Prof. K. Patel"),
        ("prof.nair", "nair@college.edu", _hash_pw("faculty123"), role_map["faculty"], "Dr. M. Nair"),
        ("prof.gupta", "gupta@college.edu", _hash_pw("faculty123"), role_map["faculty"], "Prof. N. Gupta"),
        ("student1", "student1@college.edu", _hash_pw("student123"), role_map["student"], "Aarav Mehta"),
        ("student2", "student2@college.edu", _hash_pw("student123"), role_map["student"], "Priya Deshmukh"),
    ]
    cur.executemany(
        "INSERT INTO users (username, email, password_hash, role_id, full_name) VALUES (?, ?, ?, ?, ?)",
        demo_users,
    )
    user_map = {
        row["username"]: row["id"]
        for row in cur.execute("SELECT id, username FROM users").fetchall()
    }

    # 4. Faculty
    faculty_rows = [
        (user_map["prof.verma"], dept_map["CSE"], "FAC-101", "Associate Professor", 18),
        (user_map["prof.iyer"], dept_map["CSE"], "FAC-102", "Professor", 16),
        (user_map["prof.patel"], dept_map["CSE"], "FAC-103", "Assistant Professor", 20),
        (user_map["prof.nair"], dept_map["CSE"], "FAC-104", "Professor", 16),
        (user_map["prof.gupta"], dept_map["CSE"], "FAC-105", "Assistant Professor", 18),
    ]
    cur.executemany(
        "INSERT INTO faculty (user_id, department_id, employee_id, designation, max_hours_per_week) VALUES (?, ?, ?, ?, ?)",
        faculty_rows,
    )
    fac_map = {
        row["employee_id"]: row["id"]
        for row in cur.execute("SELECT id, employee_id FROM faculty").fetchall()
    }

    # 5. Student Batches
    batches = [
        (dept_map["CSE"], 5, "A", "2026-27", 60, "CSE Sem 5 - Div A"),
        (dept_map["CSE"], 5, "B", "2026-27", 58, "CSE Sem 5 - Div B"),
        (dept_map["CSE"], 3, "A", "2026-27", 62, "CSE Sem 3 - Div A"),
    ]
    cur.executemany(
        "INSERT INTO student_batches (department_id, semester, division, academic_year, student_count, name) VALUES (?, ?, ?, ?, ?, ?)",
        batches,
    )
    batch_5a = cur.execute(
        "SELECT id FROM student_batches WHERE department_id=? AND semester=5 AND division='A'",
        (dept_map["CSE"],),
    ).fetchone()["id"]
    batch_5b = cur.execute(
        "SELECT id FROM student_batches WHERE department_id=? AND semester=5 AND division='B'",
        (dept_map["CSE"],),
    ).fetchone()["id"]

    # 6. Students
    cur.executemany(
        "INSERT INTO students (user_id, batch_id, roll_number) VALUES (?, ?, ?)",
        [
            (user_map["student1"], batch_5a, "CSE2024-001"),
            (user_map["student2"], batch_5b, "CSE2024-061"),
        ],
    )

    # 7. Subjects (CSE Sem 5)
    subjects = [
        ("CS501", "Soft Computing & Genetic Algorithms", dept_map["CSE"], 5, 4, 0, fac_map["FAC-101"]),
        ("CS502", "Database Management Systems", dept_map["CSE"], 5, 4, 0, fac_map["FAC-102"]),
        ("CS503", "Operating Systems", dept_map["CSE"], 5, 3, 0, fac_map["FAC-103"]),
        ("CS504", "Computer Networks", dept_map["CSE"], 5, 3, 0, fac_map["FAC-104"]),
        ("CS505", "Software Engineering", dept_map["CSE"], 5, 3, 0, fac_map["FAC-105"]),
        ("CS506L", "DBMS & SQL Lab", dept_map["CSE"], 5, 2, 1, fac_map["FAC-102"]),
        ("CS507L", "Soft Computing Lab", dept_map["CSE"], 5, 2, 1, fac_map["FAC-101"]),
    ]
    cur.executemany(
        "INSERT INTO subjects (code, name, department_id, semester, lectures_per_week, is_lab, faculty_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        subjects,
    )

    # 8. Classrooms & Labs
    classrooms = [
        ("LH-101", "Academic Block A", 70, 0, dept_map["CSE"]),
        ("LH-102", "Academic Block A", 70, 0, dept_map["CSE"]),
        ("LH-103", "Academic Block A", 65, 0, dept_map["CSE"]),
        ("LAB-201", "Computing Center", 65, 1, dept_map["CSE"]),
        ("LAB-202", "Computing Center", 65, 1, dept_map["CSE"]),
    ]
    cur.executemany(
        "INSERT INTO classrooms (room_number, building, capacity, is_lab, department_id) VALUES (?, ?, ?, ?, ?)",
        classrooms,
    )

    # 9. Timings (7 periods, Period 4 is Lunch Break)
    timings = [
        (1, "09:00", "10:00", 0, "Period 1"),
        (2, "10:00", "11:00", 0, "Period 2"),
        (3, "11:00", "12:00", 0, "Period 3"),
        (4, "12:00", "13:00", 1, "Lunch Break"),
        (5, "13:00", "14:00", 0, "Period 4"),
        (6, "14:00", "15:00", 0, "Period 5"),
        (7, "15:00", "16:00", 0, "Period 6"),
    ]
    cur.executemany(
        "INSERT INTO timings (period_number, start_time, end_time, is_lunch_break, label) VALUES (?, ?, ?, ?, ?)",
        timings,
    )

    conn.commit()
    conn.close()
