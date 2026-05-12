# =============================================================================
# database.py — SQLite database layer
#
# Creates and manages all tables defined in the data model (Step 2).
# Provides simple functions to insert and query data.
# The database file is created automatically on first run.
# =============================================================================

import sqlite3
import hashlib
import os
from datetime import datetime

DB_FILE = "attendance_system.db"   # SQLite database file (created in project folder)


# =============================================================================
# CONNECTION HELPER
# =============================================================================

def get_connection():
    """Opens a connection to the SQLite database. Creates the file if missing."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row   # Allows accessing columns by name (dict-like)
    conn.execute("PRAGMA foreign_keys = ON")  # Enforce foreign key constraints
    return conn


# =============================================================================
# SCHEMA CREATION — run once on startup
# =============================================================================

def create_tables():
    """Creates all tables if they do not already exist."""
    conn = get_connection()
    cursor = conn.cursor()

    # --- Departments ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS departments (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT    UNIQUE NOT NULL,
            total_semesters INTEGER NOT NULL DEFAULT 4,
            is_active       INTEGER DEFAULT 1,
            created_at      TEXT    DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # --- Semesters ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS semesters (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            department_id   INTEGER REFERENCES departments(id),
            semester_number INTEGER NOT NULL,
            cycle           TEXT    NOT NULL,
            start_date      TEXT,
            end_date        TEXT,
            is_active       INTEGER DEFAULT 1,
            created_at      TEXT    DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(department_id, semester_number, cycle)
        )
    """)

    # --- Divisions ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS divisions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            semester_id INTEGER REFERENCES semesters(id),
            name        TEXT    NOT NULL,
            is_active   INTEGER DEFAULT 1,
            created_at  TEXT    DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(semester_id, name)
        )
    """)

    # --- Users ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT    UNIQUE NOT NULL,
            password_hash TEXT    NOT NULL,
            full_name     TEXT    NOT NULL,
            email         TEXT    UNIQUE NOT NULL,
            role          TEXT    NOT NULL CHECK(role IN ('admin','faculty','coordinator')),
            department    TEXT    DEFAULT 'MCA',
            is_active     INTEGER DEFAULT 1,
            created_at    TEXT    DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # --- Uploads log ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS uploads (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            uploaded_by     INTEGER REFERENCES users(id),
            department      TEXT    NOT NULL,
            division        TEXT    NOT NULL,
            semester        TEXT    NOT NULL,
            file_name       TEXT    NOT NULL,
            total_students  INTEGER DEFAULT 0,
            total_subjects  INTEGER DEFAULT 0,
            uploaded_at     TEXT    DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # --- Student master ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            adm_no      TEXT    UNIQUE NOT NULL,
            full_name   TEXT    NOT NULL,
            department  TEXT    NOT NULL,
            division    TEXT    NOT NULL,
            semester    TEXT    NOT NULL,
            is_active   INTEGER DEFAULT 1,
            created_at  TEXT    DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # --- Attendance summary (one row per student per upload) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS attendance_summary (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            upload_id       INTEGER REFERENCES uploads(id),
            adm_no          TEXT    NOT NULL,
            student_name    TEXT    NOT NULL,
            total_present   INTEGER DEFAULT 0,
            total_absent    INTEGER DEFAULT 0,
            total_pct       REAL    DEFAULT 0,
            recorded_at     TEXT    DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # --- Subject-wise attendance (one row per student per subject per upload) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS subject_attendance (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            upload_id    INTEGER REFERENCES uploads(id),
            adm_no       TEXT    NOT NULL,
            subject_name TEXT    NOT NULL,
            present      INTEGER DEFAULT 0,
            absent       INTEGER DEFAULT 0,
            pct          REAL    DEFAULT 0
        )
    """)

    # --- Risk reports ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risk_reports (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            upload_id       INTEGER REFERENCES uploads(id),
            adm_no          TEXT    NOT NULL,
            student_name    TEXT    NOT NULL,
            total_pct       REAL    NOT NULL,
            risk_score      INTEGER NOT NULL,
            risk_level      TEXT    NOT NULL,
            absence_pattern TEXT,
            worst_subject   TEXT,
            worst_pct       REAL,
            reasons         TEXT,        -- pipe-separated string
            recommendation  TEXT,
            report_date     TEXT    DEFAULT CURRENT_DATE,
            created_at      TEXT    DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # --- Communication logs ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS communication_logs (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            risk_report_id INTEGER REFERENCES risk_reports(id),
            adm_no         TEXT    NOT NULL,
            student_name   TEXT    NOT NULL,
            channel        TEXT    NOT NULL CHECK(channel IN ('email','whatsapp','sms')),
            message_text   TEXT    NOT NULL,
            status         TEXT    DEFAULT 'pending' CHECK(status IN ('pending','sent','failed')),
            sent_by        INTEGER REFERENCES users(id),
            sent_at        TEXT
        )
    """)

    # --- Subjects master ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS subjects (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_code TEXT    NOT NULL,
            subject_name TEXT    NOT NULL,
            department   TEXT    NOT NULL,
            semester     TEXT    NOT NULL,
            is_active    INTEGER DEFAULT 1,
            created_at   TEXT    DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(subject_code, department, semester)
        )
    """)

    # --- Faculty subject assignments ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS faculty_subjects (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            faculty_id   INTEGER REFERENCES users(id),
            subject_name TEXT    NOT NULL,
            department   TEXT    NOT NULL,
            semester     TEXT    NOT NULL,
            division     TEXT    NOT NULL,
            is_active    INTEGER DEFAULT 1,
            created_at   TEXT    DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(faculty_id, subject_name, department, semester, division)
        )
    """)

    # --- Weekly attendance snapshots ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS weekly_reports (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            department      TEXT    NOT NULL,
            division        TEXT    NOT NULL,
            semester        TEXT    NOT NULL,
            week_label      TEXT    NOT NULL,
            week_start_date TEXT,
            week_end_date   TEXT,
            upload_id       INTEGER REFERENCES uploads(id),
            generated_by    INTEGER REFERENCES users(id),
            generated_at    TEXT    DEFAULT CURRENT_TIMESTAMP,
            total_students  INTEGER DEFAULT 0,
            high_risk_count INTEGER DEFAULT 0,
            warning_count   INTEGER DEFAULT 0,
            safe_count      INTEGER DEFAULT 0,
            avg_attendance  REAL    DEFAULT 0,
            notes           TEXT
        )
    """)

    # --- End-semester reports ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS semester_reports (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            report_title     TEXT    NOT NULL,
            department       TEXT    NOT NULL,
            division         TEXT    NOT NULL,
            semester         TEXT    NOT NULL,
            academic_year    TEXT,
            generated_by     INTEGER REFERENCES users(id),
            generated_at     TEXT    DEFAULT CURRENT_TIMESTAMP,
            total_students   INTEGER DEFAULT 0,
            eligible_count   INTEGER DEFAULT 0,
            detained_count   INTEGER DEFAULT 0,
            borderline_count INTEGER DEFAULT 0,
            avg_attendance   REAL    DEFAULT 0,
            notes            TEXT
        )
    """)

    # --- Attendance Threshold Configuration ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS attendance_thresholds (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            department    TEXT    NOT NULL DEFAULT 'ALL',
            critical_pct  REAL    DEFAULT 30,
            blacklist_pct REAL    DEFAULT 50,
            warning_pct   REAL    DEFAULT 75,
            updated_by    INTEGER REFERENCES users(id),
            updated_at    TEXT    DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(department)
        )
    """)

    # --- Blacklist Snapshots (historical audit trail) ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS blacklist_snapshots (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            department      TEXT    NOT NULL,
            division        TEXT    NOT NULL DEFAULT 'All',
            semester        TEXT    NOT NULL DEFAULT 'All',
            threshold_pct   REAL    NOT NULL DEFAULT 50,
            total_students  INTEGER DEFAULT 0,
            critical_count  INTEGER DEFAULT 0,
            blacklist_count INTEGER DEFAULT 0,
            warning_count   INTEGER DEFAULT 0,
            safe_count      INTEGER DEFAULT 0,
            generated_by    INTEGER REFERENCES users(id),
            generated_at    TEXT    DEFAULT CURRENT_TIMESTAMP,
            notes           TEXT
        )
    """)

    # --- Migrate existing tables: add new columns if missing ---
    for col_def in [
        "ALTER TABLE uploads  ADD COLUMN period_start   TEXT",
        "ALTER TABLE uploads  ADD COLUMN period_end     TEXT",
        "ALTER TABLE uploads  ADD COLUMN academic_cycle TEXT",
        "ALTER TABLE students ADD COLUMN phone_number   TEXT DEFAULT ''",
        "ALTER TABLE students ADD COLUMN parent_phone   TEXT DEFAULT ''",
        "ALTER TABLE students ADD COLUMN email          TEXT DEFAULT ''",
    ]:
        try:
            cursor.execute(col_def)
        except Exception:
            pass   # column already exists — ignore

    conn.commit()
    conn.close()
    print(f"[DATABASE] Tables ready in '{DB_FILE}'")


# =============================================================================
# USER MANAGEMENT
# =============================================================================

def hash_password(password):
    """Converts a plain password to SHA-256 hash for safe storage."""
    return hashlib.sha256(password.encode()).hexdigest()


def create_default_admin():
    """Creates a default admin account if no users exist yet."""
    conn = get_connection()
    count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if count == 0:
        conn.execute("""
            INSERT INTO users (username, password_hash, full_name, email, role, department)
            VALUES (?, ?, ?, ?, ?, ?)
        """, ('admin', hash_password('admin123'), 'HOD Admin',
              'admin@ljuniversity.ac.in', 'admin', 'MCA'))
        conn.commit()
        print("[DATABASE] Default admin created — username: admin, password: admin123")
    conn.close()


def verify_login(username, password):
    """
    Checks username and password.
    Returns the user row if valid, None if invalid.
    """
    conn   = get_connection()
    phash  = hash_password(password)
    user   = conn.execute(
        "SELECT * FROM users WHERE username=? AND password_hash=? AND is_active=1",
        (username, phash)
    ).fetchone()
    conn.close()
    return dict(user) if user else None


def get_all_users():
    conn  = get_connection()
    rows  = conn.execute("SELECT id, username, full_name, email, role, department, is_active FROM users").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_user(username, password, full_name, email, role, department):
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO users (username, password_hash, full_name, email, role, department)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (username, hash_password(password), full_name, email, role, department))
        conn.commit()
        return True, "User created successfully."
    except sqlite3.IntegrityError as e:
        return False, f"Error: {e}"
    finally:
        conn.close()


def reset_user_password(user_id, new_password):
    """Admin resets a user's password."""
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE users SET password_hash=? WHERE id=?",
            (hash_password(new_password), user_id)
        )
        conn.commit()
        return True, "Password reset successfully."
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


def toggle_user_active(user_id, active):
    """Enable or disable a user account."""
    conn = get_connection()
    conn.execute("UPDATE users SET is_active=? WHERE id=?", (int(active), user_id))
    conn.commit()
    conn.close()


def get_user_by_id(user_id):
    conn = get_connection()
    row  = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# =============================================================================
# UPLOAD + DATA STORAGE
# =============================================================================

def save_upload(department, division, semester, file_name,
                total_students, total_subjects, uploaded_by=1,
                period_start='', period_end='', academic_cycle=''):
    """Logs a new file upload and returns the upload_id."""
    conn = get_connection()
    cursor = conn.execute("""
        INSERT INTO uploads (uploaded_by, department, division, semester,
                             file_name, total_students, total_subjects,
                             period_start, period_end, academic_cycle)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (uploaded_by, department, division, semester,
          file_name, total_students, total_subjects,
          period_start or '', period_end or '', academic_cycle or ''))
    upload_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return upload_id


def save_students_and_attendance(upload_id, students, subject_names,
                                  department, division, semester):
    """
    Saves all student records, attendance summaries, and subject-wise data
    for one upload. Uses INSERT OR IGNORE to avoid duplicate students.
    """
    conn = get_connection()

    for s in students:
        # Upsert student master (ignore if adm_no already exists)
        conn.execute("""
            INSERT OR IGNORE INTO students (adm_no, full_name, department, division, semester)
            VALUES (?, ?, ?, ?, ?)
        """, (s['adm_no'], s['name'], department, division, semester))

        # Attendance summary
        conn.execute("""
            INSERT INTO attendance_summary
                (upload_id, adm_no, student_name, total_present, total_absent, total_pct)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (upload_id, s['adm_no'], s['name'],
              s['total_present'], s['total_absent'], s['total_pct']))

        # Subject-wise attendance
        for subj_name, data in s['subjects'].items():
            conn.execute("""
                INSERT INTO subject_attendance
                    (upload_id, adm_no, subject_name, present, absent, pct)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (upload_id, s['adm_no'], subj_name,
                  data['present'], data['absent'], data['pct']))

    conn.commit()
    conn.close()


def save_risk_reports(upload_id, analyzed_students):
    """Saves risk analysis results for each student."""
    conn = get_connection()
    report_ids = {}

    for s in analyzed_students:
        reasons_str = ' | '.join(s.get('reasons', []))
        cursor = conn.execute("""
            INSERT INTO risk_reports
                (upload_id, adm_no, student_name, total_pct, risk_score,
                 risk_level, absence_pattern, worst_subject, worst_pct,
                 reasons, recommendation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (upload_id, s['adm_no'], s['name'], s['total_pct'],
              s['risk_score'], s['risk_level'],
              s.get('absence_pattern', ''),
              s.get('worst_subject', ''),
              s.get('worst_pct', 0),
              reasons_str,
              s.get('recommendation', '')))
        report_ids[s['adm_no']] = cursor.lastrowid

    conn.commit()
    conn.close()
    return report_ids


# =============================================================================
# QUERY FUNCTIONS
# =============================================================================

def get_all_uploads():
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT u.*, us.full_name as uploader_name
        FROM uploads u
        LEFT JOIN users us ON u.uploaded_by = us.id
        ORDER BY u.uploaded_at DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_risk_report_for_upload(upload_id):
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT * FROM risk_reports
        WHERE upload_id = ?
        ORDER BY risk_score DESC
    """, (upload_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_communication_logs(upload_id=None):
    conn = get_connection()
    if upload_id:
        rows = conn.execute("""
            SELECT cl.*, rr.upload_id
            FROM communication_logs cl
            JOIN risk_reports rr ON cl.risk_report_id = rr.id
            WHERE rr.upload_id = ?
            ORDER BY cl.id DESC
        """, (upload_id,)).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM communication_logs ORDER BY id DESC"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def log_communication(risk_report_id, adm_no, student_name,
                       channel, message_text, sent_by=1):
    """Saves a communication record as 'sent'."""
    conn = get_connection()
    conn.execute("""
        INSERT INTO communication_logs
            (risk_report_id, adm_no, student_name, channel,
             message_text, status, sent_by, sent_at)
        VALUES (?, ?, ?, ?, ?, 'sent', ?, ?)
    """, (risk_report_id, adm_no, student_name, channel,
          message_text, sent_by, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_subject_averages_history():
    """Returns subject averages across all uploads — for trend tracking."""
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT sa.subject_name,
               AVG(sa.pct) as avg_pct,
               u.uploaded_at,
               u.division,
               u.department
        FROM subject_attendance sa
        JOIN uploads u ON sa.upload_id = u.id
        GROUP BY sa.subject_name, u.id
        ORDER BY u.uploaded_at
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# =============================================================================
# MASTER DATA — DEPARTMENT CRUD
# =============================================================================

def get_all_departments():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM departments ORDER BY name"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_department(name, total_semesters):
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO departments (name, total_semesters) VALUES (?,?)",
            (name.strip(), int(total_semesters))
        )
        conn.commit()
        return True, f"Department '{name}' added successfully."
    except sqlite3.IntegrityError:
        return False, f"Department '{name}' already exists."
    finally:
        conn.close()

def toggle_department(dept_id, active):
    conn = get_connection()
    conn.execute("UPDATE departments SET is_active=? WHERE id=?", (active, dept_id))
    conn.commit()
    conn.close()

def delete_department(dept_id):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM departments WHERE id=?", (dept_id,))
        conn.commit()
        return True, "Deleted."
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


# =============================================================================
# MASTER DATA — SEMESTER CRUD
# =============================================================================

def get_semesters(dept_id=None):
    conn = get_connection()
    if dept_id:
        rows = conn.execute("""
            SELECT s.*, d.name as dept_name
            FROM semesters s JOIN departments d ON s.department_id=d.id
            WHERE s.department_id=? ORDER BY s.semester_number
        """, (dept_id,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT s.*, d.name as dept_name
            FROM semesters s JOIN departments d ON s.department_id=d.id
            ORDER BY d.name, s.semester_number
        """).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_semester(dept_id, semester_number, cycle, start_date='', end_date=''):
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO semesters
                (department_id, semester_number, cycle, start_date, end_date)
            VALUES (?,?,?,?,?)
        """, (dept_id, int(semester_number), cycle.strip(),
              start_date or '', end_date or ''))
        conn.commit()
        return True, f"Semester {semester_number} ({cycle}) added."
    except sqlite3.IntegrityError:
        return False, "This semester+cycle combination already exists."
    finally:
        conn.close()

def delete_semester(sem_id):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM semesters WHERE id=?", (sem_id,))
        conn.commit()
        return True, "Deleted."
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


# =============================================================================
# MASTER DATA — DIVISION CRUD
# =============================================================================

def get_divisions(sem_id=None):
    conn = get_connection()
    if sem_id:
        rows = conn.execute("""
            SELECT dv.*, s.semester_number, s.cycle, d.name as dept_name
            FROM divisions dv
            JOIN semesters s ON dv.semester_id=s.id
            JOIN departments d ON s.department_id=d.id
            WHERE dv.semester_id=? ORDER BY dv.name
        """, (sem_id,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT dv.*, s.semester_number, s.cycle, d.name as dept_name
            FROM divisions dv
            JOIN semesters s ON dv.semester_id=s.id
            JOIN departments d ON s.department_id=d.id
            ORDER BY d.name, s.semester_number, dv.name
        """).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_division(sem_id, name):
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO divisions (semester_id, name) VALUES (?,?)",
            (sem_id, name.strip().upper())
        )
        conn.commit()
        return True, f"Division '{name}' added."
    except sqlite3.IntegrityError:
        return False, f"Division '{name}' already exists for this semester."
    finally:
        conn.close()

def delete_division(div_id):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM divisions WHERE id=?", (div_id,))
        conn.commit()
        return True, "Deleted."
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()


# =============================================================================
# MASTER DATA — STUDENT CRUD
# =============================================================================

def get_all_students(dept=None, div=None, sem=None):
    conn  = get_connection()
    query = "SELECT * FROM students WHERE 1=1"
    args  = []
    if dept:
        query += " AND department=?"; args.append(dept)
    if div:
        query += " AND division=?";   args.append(div)
    if sem:
        query += " AND semester=?";   args.append(sem)
    query += " ORDER BY full_name"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_student_manual(adm_no, full_name, department, division, semester):
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO students (adm_no, full_name, department, division, semester)
            VALUES (?,?,?,?,?)
        """, (adm_no.strip(), full_name.strip().upper(),
              department, division, semester))
        conn.commit()
        return True, f"Student '{full_name}' added."
    except sqlite3.IntegrityError:
        return False, f"Admission number '{adm_no}' already exists."
    finally:
        conn.close()

def delete_student(student_id):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM students WHERE id=?", (student_id,))
        conn.commit()
        return True, "Student deleted."
    except Exception as e:
        return False, str(e)
    finally:
        conn.close()

def toggle_student(student_id, active):
    conn = get_connection()
    conn.execute("UPDATE students SET is_active=? WHERE id=?", (active, student_id))
    conn.commit()
    conn.close()


# =============================================================================
# FACULTY SUBJECT ASSIGNMENTS
# =============================================================================

def assign_subject_to_faculty(faculty_id, subject_name, department, semester, division):
    """Admin assigns a subject to a faculty member."""
    conn = get_connection()
    try:
        conn.execute("""
            INSERT INTO faculty_subjects
                (faculty_id, subject_name, department, semester, division)
            VALUES (?,?,?,?,?)
        """, (faculty_id, subject_name.strip(), department, semester, division))
        conn.commit()
        return True, "Subject assigned successfully."
    except sqlite3.IntegrityError:
        return False, "This assignment already exists."
    finally:
        conn.close()

def get_faculty_subjects(faculty_id):
    """Returns all subjects assigned to a faculty member."""
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT * FROM faculty_subjects
        WHERE faculty_id=? AND is_active=1
        ORDER BY department, semester, division, subject_name
    """, (faculty_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_all_faculty_assignments():
    """Returns all faculty-subject assignments with faculty names."""
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT fs.*, u.full_name as faculty_name, u.username
        FROM faculty_subjects fs
        JOIN users u ON fs.faculty_id = u.id
        ORDER BY u.full_name, fs.department, fs.semester
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def remove_faculty_subject(assignment_id):
    conn = get_connection()
    conn.execute("DELETE FROM faculty_subjects WHERE id=?", (assignment_id,))
    conn.commit()
    conn.close()

def get_faculty_at_risk_students(faculty_id):
    """
    Returns at-risk students for all subjects assigned to this faculty.
    Joins risk_reports + subject_attendance filtered by faculty's subjects.
    """
    conn = get_connection()
    assignments = conn.execute(
        "SELECT * FROM faculty_subjects WHERE faculty_id=? AND is_active=1",
        (faculty_id,)
    ).fetchall()
    assignments = [dict(a) for a in assignments]

    results = []
    for a in assignments:
        rows = conn.execute("""
            SELECT
                rr.student_name, rr.adm_no, rr.total_pct, rr.risk_score,
                rr.risk_level, rr.recommendation, rr.created_at,
                sa.present, sa.absent, sa.pct as subject_pct,
                ? as subject_name, ? as department, ? as semester, ? as division
            FROM risk_reports rr
            JOIN subject_attendance sa
                ON  rr.adm_no    = sa.adm_no
                AND rr.upload_id = sa.upload_id
                AND sa.subject_name LIKE ?
            JOIN uploads u ON rr.upload_id = u.id
            WHERE u.department = ?
              AND u.division   = ?
            ORDER BY sa.pct ASC
        """, (
            a['subject_name'], a['department'], a['semester'], a['division'],
            f"%{a['subject_name'][:20]}%",
            a['department'], a['division']
        )).fetchall()

        for r in rows:
            d = dict(r)
            d['assignment'] = a
            results.append(d)

    conn.close()
    return results, assignments

def get_subjects_for_upload(upload_id):
    """Returns distinct subjects from an upload's subject_attendance."""
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT DISTINCT subject_name FROM subject_attendance
        WHERE upload_id=? ORDER BY subject_name
    """, (upload_id,)).fetchall()
    conn.close()
    return [r['subject_name'] for r in rows]

def get_students_for_subject(subject_name, department, division):
    """Returns student attendance for a specific subject."""
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT sa.adm_no, sa.present, sa.absent, sa.pct,
               rr.student_name, rr.risk_level, rr.risk_score,
               rr.total_pct as overall_pct
        FROM subject_attendance sa
        JOIN uploads u ON sa.upload_id = u.id
        LEFT JOIN risk_reports rr
            ON sa.adm_no = rr.adm_no AND sa.upload_id = rr.upload_id
        WHERE sa.subject_name LIKE ?
          AND u.department = ?
          AND u.division   = ?
        ORDER BY sa.pct ASC
    """, (f"%{subject_name[:20]}%", department, division)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_faculty_list():
    """Returns all users with faculty or coordinator role."""
    conn  = get_connection()
    rows  = conn.execute("""
        SELECT id, username, full_name, email, department
        FROM users WHERE role IN ('faculty','coordinator') AND is_active=1
        ORDER BY full_name
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_student_latest_report(adm_no):
    """Returns the most recent full report for a student (for student portal)."""
    conn    = get_connection()
    student = conn.execute(
        "SELECT * FROM students WHERE adm_no=?", (adm_no,)
    ).fetchone()
    report  = conn.execute(
        "SELECT * FROM risk_reports WHERE adm_no=? ORDER BY created_at DESC LIMIT 1",
        (adm_no,)
    ).fetchone()

    subjects = []
    if report:
        subjects = conn.execute(
            """SELECT sa.* FROM subject_attendance sa
               WHERE sa.upload_id=? AND sa.adm_no=?
               ORDER BY sa.pct ASC""",
            (dict(report)['upload_id'], adm_no)
        ).fetchall()

    comms = conn.execute(
        "SELECT * FROM communication_logs WHERE adm_no=? ORDER BY id DESC",
        (adm_no,)
    ).fetchall()

    uploads = conn.execute(
        """SELECT u.department, u.division, u.semester, u.uploaded_at
           FROM uploads u
           JOIN attendance_summary s ON u.id=s.upload_id
           WHERE s.adm_no=? ORDER BY u.uploaded_at DESC LIMIT 5""",
        (adm_no,)
    ).fetchall()

    conn.close()
    return (
        dict(student)            if student  else None,
        dict(report)             if report   else None,
        [dict(r) for r in subjects],
        [dict(r) for r in comms],
        [dict(r) for r in uploads],
    )


# =============================================================================
# WEEKLY REPORTS
# =============================================================================

def save_weekly_report(department, division, semester, week_label,
                        week_start, week_end, upload_id,
                        total_students, high_risk, warning, safe, avg_pct,
                        generated_by, notes=''):
    """Save a weekly attendance snapshot."""
    conn = get_connection()
    cursor = conn.execute("""
        INSERT INTO weekly_reports
            (department, division, semester, week_label,
             week_start_date, week_end_date, upload_id, generated_by,
             total_students, high_risk_count, warning_count, safe_count,
             avg_attendance, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (department, division, semester, week_label,
          week_start, week_end, upload_id, generated_by,
          total_students, high_risk, warning, safe, avg_pct, notes))
    rid = cursor.lastrowid
    conn.commit()
    conn.close()
    return rid


def get_weekly_reports(department=None, division=None, semester=None):
    """Fetch weekly reports, optionally filtered."""
    conn  = get_connection()
    query = """
        SELECT wr.*, u.full_name as generated_by_name
        FROM weekly_reports wr
        LEFT JOIN users u ON wr.generated_by = u.id
        WHERE 1=1
    """
    args = []
    if department:
        query += " AND wr.department=?"; args.append(department)
    if division:
        query += " AND wr.division=?";   args.append(division)
    if semester:
        query += " AND wr.semester=?";   args.append(semester)
    query += " ORDER BY wr.generated_at DESC"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_attendance_trend(department, division, semester):
    """
    Returns weekly trend data for a dept+div+sem combination.
    Used for trend charts (improving vs worsening).
    """
    conn = get_connection()
    rows = conn.execute("""
        SELECT week_label, week_start_date, avg_attendance,
               high_risk_count, warning_count, safe_count, total_students
        FROM weekly_reports
        WHERE department=? AND division=? AND semester=?
        ORDER BY generated_at ASC
    """, (department, division, semester)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_student_weekly_trend(adm_no):
    """
    Returns per-upload attendance history for a student — useful for
    showing their trend across weeks.
    """
    conn = get_connection()
    rows = conn.execute("""
        SELECT rr.total_pct, rr.risk_level, rr.risk_score,
               u.uploaded_at, u.department, u.division, u.semester
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id = u.id
        WHERE rr.adm_no = ?
        ORDER BY u.uploaded_at ASC
    """, (adm_no,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# =============================================================================
# END-SEMESTER REPORTS
# =============================================================================

def get_final_student_list(department, division, semester):
    """
    For end-sem report: returns the LATEST risk report per student
    for a given dept+div+sem, along with all their subject attendance
    from the same upload.
    """
    conn = get_connection()

    # Latest upload for this dept+div+sem
    latest_upload = conn.execute("""
        SELECT id FROM uploads
        WHERE department=? AND division=? AND semester=?
        ORDER BY uploaded_at DESC LIMIT 1
    """, (department, division, semester)).fetchone()

    if not latest_upload:
        conn.close()
        return [], []

    uid = latest_upload['id']

    # All risk reports from latest upload
    students = conn.execute("""
        SELECT rr.*,
               s.full_name as reg_name
        FROM risk_reports rr
        LEFT JOIN students s ON rr.adm_no = s.adm_no
        WHERE rr.upload_id = ?
        ORDER BY rr.total_pct DESC
    """, (uid,)).fetchall()

    # Subject averages for this upload
    subject_avgs = conn.execute("""
        SELECT subject_name, AVG(pct) as avg_pct,
               COUNT(*) as student_count,
               SUM(CASE WHEN pct < 75 THEN 1 ELSE 0 END) as below_threshold
        FROM subject_attendance
        WHERE upload_id = ?
        GROUP BY subject_name
        ORDER BY avg_pct ASC
    """, (uid,)).fetchall()

    conn.close()
    return [dict(r) for r in students], [dict(r) for r in subject_avgs]


def save_semester_report(report_title, department, division, semester,
                          academic_year, total, eligible, detained,
                          borderline, avg_pct, generated_by, notes=''):
    """Save end-semester report metadata."""
    conn = get_connection()
    cursor = conn.execute("""
        INSERT INTO semester_reports
            (report_title, department, division, semester, academic_year,
             generated_by, total_students, eligible_count, detained_count,
             borderline_count, avg_attendance, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
    """, (report_title, department, division, semester, academic_year,
          generated_by, total, eligible, detained, borderline, avg_pct, notes))
    rid = cursor.lastrowid
    conn.commit()
    conn.close()
    return rid


def get_semester_reports(department=None):
    """Fetch all saved end-sem reports."""
    conn  = get_connection()
    query = """
        SELECT sr.*, u.full_name as generated_by_name
        FROM semester_reports sr
        LEFT JOIN users u ON sr.generated_by = u.id
        WHERE 1=1
    """
    args = []
    if department:
        query += " AND sr.department=?"; args.append(department)
    query += " ORDER BY sr.generated_at DESC"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_dept_summary(department):
    """
    Returns high-level stats for one department across ALL uploads.
    Used in department-scoped admin dashboard.
    """
    conn = get_connection()
    result = {}

    result['total_students'] = conn.execute(
        "SELECT COUNT(DISTINCT adm_no) FROM students WHERE department=?",
        (department,)
    ).fetchone()[0]

    result['total_uploads'] = conn.execute(
        "SELECT COUNT(*) FROM uploads WHERE department=?",
        (department,)
    ).fetchone()[0]

    result['high_risk'] = conn.execute("""
        SELECT COUNT(DISTINCT rr.adm_no)
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id=u.id
        WHERE u.department=? AND rr.risk_level='High Risk'
    """, (department,)).fetchone()[0]

    result['warning'] = conn.execute("""
        SELECT COUNT(DISTINCT rr.adm_no)
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id=u.id
        WHERE u.department=? AND rr.risk_level='Warning'
    """, (department,)).fetchone()[0]

    result['faculty_count'] = conn.execute(
        "SELECT COUNT(*) FROM users WHERE department=? AND role IN ('faculty','coordinator') AND is_active=1",
        (department,)
    ).fetchone()[0]

    result['weekly_reports'] = conn.execute(
        "SELECT COUNT(*) FROM weekly_reports WHERE department=?",
        (department,)
    ).fetchone()[0]

    result['sem_reports'] = conn.execute(
        "SELECT COUNT(*) FROM semester_reports WHERE department=?",
        (department,)
    ).fetchone()[0]

    conn.close()
    return result


def get_all_departments_with_stats():
    """Returns all departments from the departments table + live stats."""
    conn  = get_connection()
    depts = conn.execute("SELECT name FROM departments WHERE is_active=1").fetchall()
    conn.close()
    return [d['name'] for d in depts]


def get_divisions_by_dept(dept_name):
    """Return sorted distinct division names for a department (from master data)."""
    if not dept_name:
        return []
    conn = get_connection()
    rows = conn.execute("""
        SELECT DISTINCT dv.name
        FROM divisions dv
        JOIN semesters s  ON dv.semester_id  = s.id
        JOIN departments d ON s.department_id = d.id
        WHERE d.name = ? AND dv.is_active = 1
        ORDER BY dv.name
    """, (dept_name,)).fetchall()
    conn.close()
    return [r['name'] for r in rows]


def get_semesters_by_dept(dept_name):
    """Return sorted distinct semester numbers for a department (from master data)."""
    if not dept_name:
        return []
    conn = get_connection()
    rows = conn.execute("""
        SELECT DISTINCT s.semester_number
        FROM semesters s
        JOIN departments d ON s.department_id = d.id
        WHERE d.name = ? AND s.is_active = 1
        ORDER BY s.semester_number
    """, (dept_name,)).fetchall()
    conn.close()
    return [r['semester_number'] for r in rows]


# =============================================================================
# DATE-RANGE ATTENDANCE QUERIES
# =============================================================================

def get_uploads_in_range(department=None, division=None, semester=None,
                          start_date=None, end_date=None):
    """
    Returns all uploads whose period_start/period_end or uploaded_at
    falls within [start_date, end_date].
    Dates should be strings: 'YYYY-MM-DD'.
    """
    conn  = get_connection()
    query = """
        SELECT u.*, us.full_name as uploader_name
        FROM uploads u
        LEFT JOIN users us ON u.uploaded_by = us.id
        WHERE 1=1
    """
    args = []
    if department:
        query += " AND u.department=?"; args.append(department)
    if division:
        query += " AND u.division=?";   args.append(division)
    if semester:
        query += " AND u.semester LIKE ?"; args.append(f"%{semester}%")
    if start_date:
        # Match by period_start OR uploaded_at
        query += """ AND (
            (u.period_start >= ? AND u.period_start != '')
            OR (u.period_start = '' AND DATE(u.uploaded_at) >= ?)
        )"""
        args += [start_date, start_date]
    if end_date:
        query += """ AND (
            (u.period_end <= ? AND u.period_end != '')
            OR (u.period_end = '' AND DATE(u.uploaded_at) <= ?)
        )"""
        args += [end_date, end_date]
    query += " ORDER BY u.uploaded_at DESC"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_student_attendance_in_range(department, division=None, semester=None,
                                     start_date=None, end_date=None):
    """
    For each student in dept+div+sem, returns their LATEST risk report
    from uploads that fall within the date range.
    Also returns per-student attendance trend (one row per upload).
    """
    conn = get_connection()

    # Step 1: find all relevant upload IDs
    uploads = get_uploads_in_range(department, division, semester,
                                    start_date, end_date)
    if not uploads:
        conn.close()
        return [], [], []

    uid_list    = [u['id'] for u in uploads]
    placeholders = ','.join('?' * len(uid_list))

    # Step 2: all risk_reports for those uploads
    all_reports = conn.execute(f"""
        SELECT rr.*, u.uploaded_at, u.period_start, u.period_end,
               u.division, u.semester
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id = u.id
        WHERE rr.upload_id IN ({placeholders})
        ORDER BY rr.adm_no, u.uploaded_at ASC
    """, uid_list).fetchall()
    all_reports = [dict(r) for r in all_reports]

    # Step 3: latest report per student
    latest = {}
    for r in all_reports:
        adm = r['adm_no']
        if adm not in latest:
            latest[adm] = r
        else:
            # keep the most recent
            if r['uploaded_at'] > latest[adm]['uploaded_at']:
                latest[adm] = r
    latest_list = list(latest.values())

    # Step 4: subject averages across the range
    sub_avgs = conn.execute(f"""
        SELECT sa.subject_name,
               AVG(sa.pct)   as avg_pct,
               COUNT(DISTINCT sa.adm_no) as students,
               SUM(CASE WHEN sa.pct < 75 THEN 1 ELSE 0 END) as below_threshold
        FROM subject_attendance sa
        WHERE sa.upload_id IN ({placeholders})
        GROUP BY sa.subject_name
        ORDER BY avg_pct ASC
    """, uid_list).fetchall()
    sub_avgs = [dict(r) for r in sub_avgs]

    conn.close()
    return latest_list, all_reports, sub_avgs


def get_monthly_upload_summary(department=None, year=None, month=None):
    """
    Returns upload-level stats grouped by month.
    Used for the month-wise trend view.
    """
    conn  = get_connection()
    query = """
        SELECT
            strftime('%Y-%m', uploaded_at) as month_label,
            department, division, semester,
            COUNT(*)                        as upload_count,
            SUM(total_students)             as total_students
        FROM uploads
        WHERE 1=1
    """
    args = []
    if department:
        query += " AND department=?"; args.append(department)
    if year:
        query += " AND strftime('%Y', uploaded_at)=?"; args.append(str(year))
    if month:
        query += " AND strftime('%m', uploaded_at)=?"; args.append(f"{int(month):02d}")
    query += " GROUP BY month_label, department, division, semester ORDER BY month_label DESC"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# =============================================================================
# BULK STUDENT IMPORT
# =============================================================================

def add_students_bulk(rows):
    """
    Bulk insert students from Excel.
    rows = list of dicts with keys: adm_no, full_name, department, division, semester
    Returns (inserted_count, skipped_count, errors)
    """
    conn = get_connection()
    inserted = skipped = 0
    errors = []
    for r in rows:
        try:
            conn.execute("""
                INSERT OR IGNORE INTO students (adm_no, full_name, department, division, semester)
                VALUES (?,?,?,?,?)
            """, (str(r['adm_no']).strip(),
                  str(r['full_name']).strip().upper(),
                  r['department'], r['division'], r['semester']))
            if conn.execute("SELECT changes()").fetchone()[0] > 0:
                inserted += 1
            else:
                skipped += 1
        except Exception as e:
            errors.append(f"{r.get('adm_no','?')}: {e}")
    conn.commit()
    conn.close()
    return inserted, skipped, errors


def get_at_risk_scoped(department=None, division=None, semester=None,
                        max_pct=50, faculty_id=None):
    """
    Returns students whose latest total_pct <= max_pct.
    JOINs attendance_summary for present/absent counts.
    Department scoped.
    """
    conn = get_connection()
    # JOIN attendance_summary to get total_present / total_absent
    query = """
        SELECT rr.adm_no, rr.student_name, rr.total_pct,
               COALESCE(ats.total_present, 0) AS total_present,
               COALESCE(ats.total_absent,  0) AS total_absent,
               rr.risk_score, rr.risk_level,
               rr.worst_subject, rr.worst_pct, rr.reasons, rr.recommendation,
               rr.absence_pattern, rr.created_at,
               u.department, u.division, u.semester,
               COALESCE(s.full_name, rr.student_name) AS full_name,
               COALESCE(s.adm_no, rr.adm_no)          AS roll_no,
               COALESCE(s.phone_number, '')             AS phone_number
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id = u.id
        LEFT JOIN attendance_summary ats
               ON ats.adm_no = rr.adm_no AND ats.upload_id = rr.upload_id
        LEFT JOIN students s ON s.adm_no = rr.adm_no
        WHERE rr.total_pct <= ?
    """
    args = [max_pct]
    if department:
        query += " AND u.department=?";    args.append(department)
    if division:
        query += " AND u.division=?";      args.append(division)
    if semester:
        query += " AND u.semester LIKE ?"; args.append(f"%{semester}%")
    query += " ORDER BY rr.total_pct ASC"
    rows = conn.execute(query, args).fetchall()
    conn.close()

    # Deduplicate: keep latest upload per student
    seen = {}
    for r in rows:
        d   = dict(r)
        adm = d['adm_no']
        if adm not in seen or d['created_at'] > seen[adm]['created_at']:
            seen[adm] = d
    return list(seen.values())


def get_subject_performance_student(adm_no, department=None):
    """
    Returns all subject-wise attendance for a student across all uploads.
    Used for individual student performance report.
    """
    conn = get_connection()
    rows = conn.execute("""
        SELECT sa.subject_name, sa.present, sa.absent, sa.pct,
               u.uploaded_at, u.period_start, u.period_end,
               u.department, u.division, u.semester
        FROM subject_attendance sa
        JOIN uploads u ON sa.upload_id = u.id
        WHERE sa.adm_no = ?
        ORDER BY u.uploaded_at DESC, sa.pct ASC
    """, (adm_no,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_students_scoped(department=None, division=None, semester=None, search=None):
    """Department-scoped student list with optional search."""
    conn  = get_connection()
    query = "SELECT * FROM students WHERE 1=1"
    args  = []
    if department:
        query += " AND department=?"; args.append(department)
    if division:
        query += " AND division=?";   args.append(division)
    if semester:
        query += " AND semester LIKE ?"; args.append(f"%{semester}%")
    if search:
        query += " AND (full_name LIKE ? OR adm_no LIKE ?)";
        args += [f"%{search}%", f"%{search}%"]
    query += " ORDER BY full_name"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# =============================================================================
# WHATSAPP / CONTACT MANAGEMENT
# =============================================================================

def update_student_contact(adm_no, phone_number='', parent_phone='', email=''):
    """Update contact details for a student."""
    conn = get_connection()
    conn.execute("""
        UPDATE students
        SET phone_number=?, parent_phone=?, email=?
        WHERE adm_no=?
    """, (phone_number.strip(), parent_phone.strip(), email.strip(), adm_no))
    conn.commit()
    conn.close()


def get_students_with_contacts(department=None, division=None, semester=None):
    """Returns students who have phone numbers set, for WhatsApp sending."""
    conn   = get_connection()
    query  = """
        SELECT s.adm_no, s.full_name, s.department, s.division, s.semester,
               s.phone_number, s.parent_phone, s.email,
               rr.total_pct, rr.risk_level, rr.risk_score,
               rr.worst_subject, rr.recommendation
        FROM students s
        LEFT JOIN risk_reports rr ON s.adm_no = rr.adm_no
            AND rr.created_at = (
                SELECT MAX(r2.created_at) FROM risk_reports r2
                WHERE r2.adm_no = s.adm_no
            )
        WHERE 1=1
    """
    args = []
    if department:
        query += " AND s.department=?";    args.append(department)
    if division:
        query += " AND s.division=?";      args.append(division)
    if semester:
        query += " AND s.semester LIKE ?"; args.append(f"%{semester}%")
    query += " ORDER BY COALESCE(rr.total_pct, 100) ASC"
    rows  = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def log_whatsapp_sent(adm_no, student_name, phone, message, sent_by):
    """Log a WhatsApp message as sent."""
    conn = get_connection()
    conn.execute("""
        INSERT INTO communication_logs
            (risk_report_id, adm_no, student_name, channel, message_text, status, sent_by, sent_at)
        VALUES (NULL, ?, ?, 'whatsapp', ?, 'sent', ?, ?)
    """, (adm_no, student_name, message, sent_by, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def get_dashboard_stats(department=None):
    """Comprehensive dashboard stats — dept scoped."""
    conn = get_connection()
    dept_filter = "AND u.department=?" if department else ""
    dept_args   = [department] if department else []

    stats = {}

    # Totals
    stats['total_students'] = conn.execute(
        "SELECT COUNT(DISTINCT adm_no) FROM students" +
        (" WHERE department=?" if department else ""),
        ([department] if department else [])
    ).fetchone()[0]

    stats['total_uploads'] = conn.execute(
        "SELECT COUNT(*) FROM uploads" +
        (" WHERE department=?" if department else ""),
        ([department] if department else [])
    ).fetchone()[0]

    stats['high_risk'] = conn.execute(f"""
        SELECT COUNT(DISTINCT rr.adm_no) FROM risk_reports rr
        JOIN uploads u ON rr.upload_id=u.id
        WHERE rr.risk_level='High Risk' {dept_filter}
    """, dept_args).fetchone()[0]

    stats['warning'] = conn.execute(f"""
        SELECT COUNT(DISTINCT rr.adm_no) FROM risk_reports rr
        JOIN uploads u ON rr.upload_id=u.id
        WHERE rr.risk_level='Warning' {dept_filter}
    """, dept_args).fetchone()[0]

    stats['below_50'] = conn.execute(f"""
        SELECT COUNT(DISTINCT rr.adm_no) FROM risk_reports rr
        JOIN uploads u ON rr.upload_id=u.id
        WHERE rr.total_pct < 50 {dept_filter}
    """, dept_args).fetchone()[0]

    stats['total_faculty'] = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role IN ('faculty','coordinator') AND is_active=1" +
        (" AND department=?" if department else ""),
        ([department] if department else [])
    ).fetchone()[0]

    # Division-wise at-risk
    stats['division_risk'] = [dict(r) for r in conn.execute(f"""
        SELECT u.division, u.semester,
               COUNT(DISTINCT rr.adm_no) as at_risk_count,
               AVG(rr.total_pct) as avg_pct
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id=u.id
        WHERE rr.risk_level != 'Safe' {dept_filter}
        GROUP BY u.division, u.semester
        ORDER BY at_risk_count DESC
    """, dept_args).fetchall()]

    # Problem subjects
    stats['problem_subjects'] = [dict(r) for r in conn.execute(f"""
        SELECT sa.subject_name, AVG(sa.pct) as avg_pct,
               COUNT(DISTINCT sa.adm_no) as students,
               SUM(CASE WHEN sa.pct < 75 THEN 1 ELSE 0 END) as below_75
        FROM subject_attendance sa
        JOIN uploads u ON sa.upload_id=u.id
        WHERE 1=1 {dept_filter}
        GROUP BY sa.subject_name
        ORDER BY avg_pct ASC LIMIT 5
    """, dept_args).fetchall()]

    # Recent uploads with division info
    stats['recent_uploads'] = [dict(r) for r in conn.execute(f"""
        SELECT u.*, us.full_name as uploader_name
        FROM uploads u LEFT JOIN users us ON u.uploaded_by=us.id
        WHERE 1=1 {dept_filter}
        ORDER BY u.uploaded_at DESC LIMIT 6
    """, dept_args).fetchall()]

    conn.close()
    return stats


# =============================================================================
# INITIALISE — called once when the app starts
# =============================================================================

def init_database():
    """Full database initialisation: create tables + default admin."""
    create_tables()
    create_default_admin()


# =============================================================================
# BLACKLIST / DEFAULTER ENGINE — Threshold config + queries
# =============================================================================

def get_dept_threshold(department='ALL'):
    """
    Returns threshold config for a department.
    Falls back to 'ALL' (global) if no dept-specific config exists.
    Returns defaults {30, 50, 75} if nothing configured.
    """
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM attendance_thresholds WHERE department=?", (department,)
    ).fetchone()
    if not row and department != 'ALL':
        row = conn.execute(
            "SELECT * FROM attendance_thresholds WHERE department='ALL'"
        ).fetchone()
    conn.close()
    if row:
        return dict(row)
    return {'critical_pct': 30.0, 'blacklist_pct': 50.0,
            'warning_pct': 75.0, 'department': department}


def set_dept_threshold(department, critical_pct, blacklist_pct, warning_pct, updated_by):
    """Save or update threshold configuration for a department (or 'ALL')."""
    conn = get_connection()
    conn.execute("""
        INSERT INTO attendance_thresholds
            (department, critical_pct, blacklist_pct, warning_pct, updated_by, updated_at)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(department) DO UPDATE SET
            critical_pct  = excluded.critical_pct,
            blacklist_pct = excluded.blacklist_pct,
            warning_pct   = excluded.warning_pct,
            updated_by    = excluded.updated_by,
            updated_at    = CURRENT_TIMESTAMP
    """, (department, float(critical_pct), float(blacklist_pct),
          float(warning_pct), updated_by))
    conn.commit()
    conn.close()


def get_all_thresholds():
    """Returns all configured threshold rows."""
    conn = get_connection()
    rows = conn.execute("""
        SELECT at.*, u.full_name as updated_by_name
        FROM attendance_thresholds at
        LEFT JOIN users u ON at.updated_by = u.id
        ORDER BY at.department
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_defaulters_list(department=None, division=None, semester=None,
                         critical_pct=30.0, blacklist_pct=50.0, warning_pct=75.0):
    """
    Returns the LATEST risk report per student, each row tagged with a
    defaulter category (Critical Defaulter / High Risk / Warning Zone / Safe).
    Optionally filtered by dept / division / semester.
    """
    conn = get_connection()
    query = """
        SELECT
            rr.adm_no,
            COALESCE(s.full_name, rr.student_name)  AS student_name,
            rr.total_pct,
            rr.worst_subject, rr.worst_pct,
            rr.risk_level, rr.risk_score,
            u.department, u.division, u.semester,
            COALESCE(s.phone_number, '')             AS phone_number,
            COALESCE(s.parent_phone, '')             AS parent_phone,
            COALESCE(s.email, '')                    AS email,
            COALESCE(ats.total_present, 0)           AS total_present,
            COALESCE(ats.total_absent,  0)           AS total_absent,
            rr.created_at,
            CASE
                WHEN rr.total_pct < ? THEN 'Critical Defaulter'
                WHEN rr.total_pct < ? THEN 'High Risk'
                WHEN rr.total_pct < ? THEN 'Warning Zone'
                ELSE 'Safe'
            END AS bl_category
        FROM risk_reports rr
        JOIN uploads u ON rr.upload_id = u.id
        LEFT JOIN students s ON s.adm_no = rr.adm_no
        LEFT JOIN attendance_summary ats
               ON ats.adm_no = rr.adm_no AND ats.upload_id = rr.upload_id
        WHERE 1=1
    """
    args = [float(critical_pct), float(blacklist_pct), float(warning_pct)]
    if department:
        query += " AND u.department=?";       args.append(department)
    if division:
        query += " AND u.division=?";         args.append(division)
    if semester:
        query += " AND u.semester LIKE ?";    args.append(f"%{semester}%")
    query += " ORDER BY rr.adm_no, rr.created_at DESC"
    rows = conn.execute(query, args).fetchall()
    conn.close()

    # Deduplicate — keep latest upload per student
    seen = {}
    for r in rows:
        d = dict(r)
        if d['adm_no'] not in seen:
            seen[d['adm_no']] = d
    return list(seen.values())


def get_subject_wise_defaulters(department=None, division=None, semester=None,
                                  critical_pct=30.0, blacklist_pct=50.0,
                                  warning_pct=75.0):
    """
    Returns subject-level defaulter statistics across the latest upload.
    One row per subject with counts per category.
    """
    conn = get_connection()
    query = """
        SELECT
            sa.subject_name,
            COUNT(DISTINCT sa.adm_no)                                          AS total_students,
            SUM(CASE WHEN sa.pct < ?  THEN 1 ELSE 0 END)                      AS critical_count,
            SUM(CASE WHEN sa.pct >= ? AND sa.pct < ? THEN 1 ELSE 0 END)       AS high_risk_count,
            SUM(CASE WHEN sa.pct >= ? AND sa.pct < ? THEN 1 ELSE 0 END)       AS warning_count,
            SUM(CASE WHEN sa.pct >= ? THEN 1 ELSE 0 END)                       AS safe_count,
            SUM(CASE WHEN sa.pct < ?  THEN 1 ELSE 0 END)                      AS defaulter_count,
            ROUND(AVG(sa.pct), 1)                                              AS avg_pct,
            ROUND(MIN(sa.pct), 1)                                              AS min_pct
        FROM subject_attendance sa
        JOIN uploads u ON sa.upload_id = u.id
        WHERE 1=1
    """
    args = [
        float(critical_pct),                              # critical_count
        float(critical_pct), float(blacklist_pct),        # high_risk_count
        float(blacklist_pct), float(warning_pct),         # warning_count
        float(warning_pct),                               # safe_count
        float(warning_pct),                               # defaulter_count (below warning threshold)
    ]
    if department:
        query += " AND u.department=?";    args.append(department)
    if division:
        query += " AND u.division=?";      args.append(division)
    if semester:
        query += " AND u.semester LIKE ?"; args.append(f"%{semester}%")
    query += " GROUP BY sa.subject_name ORDER BY defaulter_count DESC, avg_pct ASC"
    rows = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_blacklist_dashboard_stats(department=None):
    """
    Quick statistics for the main dashboard and blacklist overview.
    Returns counts per category plus the active threshold config.
    """
    threshold = get_dept_threshold(department or 'ALL')
    cp = threshold['critical_pct']
    bp = threshold['blacklist_pct']
    wp = threshold['warning_pct']

    all_students = get_defaulters_list(
        department=department,
        critical_pct=cp, blacklist_pct=bp, warning_pct=wp
    )

    stats = {
        'total'          : len(all_students),
        'critical'       : sum(1 for s in all_students if s['total_pct'] < cp),
        'blacklisted'    : sum(1 for s in all_students
                               if cp <= s['total_pct'] < bp),
        'warning'        : sum(1 for s in all_students
                               if bp <= s['total_pct'] < wp),
        'safe'           : sum(1 for s in all_students if s['total_pct'] >= wp),
        'threshold'      : threshold,
    }
    stats['defaulter_total'] = stats['critical'] + stats['blacklisted']
    return stats


def save_blacklist_snapshot(department, division, semester, threshold_pct,
                             critical_count, blacklist_count, warning_count,
                             safe_count, total, generated_by, notes=''):
    """Persist a blacklist snapshot for historical audit trail."""
    conn = get_connection()
    cursor = conn.execute("""
        INSERT INTO blacklist_snapshots
            (department, division, semester, threshold_pct,
             total_students, critical_count, blacklist_count,
             warning_count, safe_count, generated_by, notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (department, division or 'All', semester or 'All',
          float(threshold_pct), total, critical_count, blacklist_count,
          warning_count, safe_count, generated_by, notes))
    rid = cursor.lastrowid
    conn.commit()
    conn.close()
    return rid


def get_blacklist_snapshots(department=None):
    """Retrieve saved blacklist snapshot history."""
    conn  = get_connection()
    query = """
        SELECT bs.*, u.full_name as generated_by_name
        FROM blacklist_snapshots bs
        LEFT JOIN users u ON bs.generated_by = u.id
        WHERE 1=1
    """
    args = []
    if department:
        query += " AND bs.department=?"; args.append(department)
    query += " ORDER BY bs.generated_at DESC"
    rows = conn.execute(query, args).fetchall()
    conn.close()
    return [dict(r) for r in rows]
