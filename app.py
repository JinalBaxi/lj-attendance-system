# =============================================================================
# app.py — AI-Driven Attendance Early Warning System
#          LJ University — Full Admin + Faculty + Student Portal
# Run: streamlit run app.py
# =============================================================================

import streamlit as st
import pandas as pd
from datetime import datetime

from parser        import parse_attendance_file, parse_ljk_format
from validator     import validate_students
from analyzer      import analyze_all_students, compute_division_stats
from patterns      import run_pattern_analysis
from communication import generate_all_messages
from database      import (
    init_database, verify_login, get_all_users, add_user,
    save_upload, save_students_and_attendance, save_risk_reports,
    get_all_uploads, get_risk_report_for_upload,
    get_communication_logs, log_communication,
    get_connection,
    # Master data
    get_all_departments, add_department, delete_department, toggle_department,
    get_semesters, add_semester, delete_semester,
    get_divisions, add_division, delete_division,
    get_all_students, add_student_manual, delete_student, toggle_student,
    # Faculty functions
    assign_subject_to_faculty, get_faculty_subjects,
    get_all_faculty_assignments, remove_faculty_subject,
    get_faculty_at_risk_students, get_subjects_for_upload,
    get_students_for_subject, get_faculty_list, get_student_latest_report,
    # Weekly + Semester reports
    save_weekly_report, get_weekly_reports, get_attendance_trend,
    get_student_weekly_trend, get_final_student_list,
    save_semester_report, get_semester_reports,
    get_dept_summary, get_all_departments_with_stats,
    get_divisions_by_dept, get_semesters_by_dept,
    # Date-range queries
    get_uploads_in_range, get_student_attendance_in_range,
    get_monthly_upload_summary,
    # New bulk/scoped functions
    add_students_bulk, get_at_risk_scoped,
    get_subject_performance_student, get_all_students_scoped,
    # WhatsApp / contacts / dashboard
    update_student_contact, get_students_with_contacts,
    log_whatsapp_sent, get_dashboard_stats,
    # User management extras
    reset_user_password, toggle_user_active, get_user_by_id,
    # Blacklist / defaulter engine
    get_dept_threshold, set_dept_threshold, get_all_thresholds,
    get_defaulters_list, get_subject_wise_defaulters,
    get_blacklist_dashboard_stats,
    save_blacklist_snapshot, get_blacklist_snapshots,
)
from config import UNIVERSITY_NAME, THRESHOLD_SAFE
import os

# ── PAGE CONFIG ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="LJ University — Attendance System",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

init_database()

# ── SESSION STATE ─────────────────────────────────────────────────────────────
for key, val in {
    'logged_in'       : False,
    'user'            : None,
    'portal'          : None,   # 'admin' | 'faculty' | 'student'
    'analyzed'        : None,
    'subject_names'   : [],
    'division_stats'  : {},
    'problem_subjects': [],
    'messages'        : [],
    'upload_id'       : None,
    'report_ids'      : {},
    # Global scope selection (used by all pages)
    'scope_dept'      : None,   # None = all (super-admin only)
    'scope_div'       : None,
    'scope_sem'       : None,
    # faculty session
    'fac_analyzed'    : None,
    'fac_messages'    : [],
    'fac_upload_id'   : None,
    'fac_report_ids'  : {},
    'fac_subjects'    : [],
    'fac_stats'       : {},
    # Login step tracking
    'login_step'      : 1,      # 1=credentials, 2=dept-confirm (faculty only)
    'login_user_temp' : None,
}.items():
    if key not in st.session_state:
        st.session_state[key] = val

# ── GLOBAL CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
  [data-testid="stSidebar"] { background: #1d3557 !important; }
  [data-testid="stSidebar"] * { color: #f1faee !important; }
  [data-testid="stSidebar"] .stRadio label { font-size:0.95rem; }
  .block-container { padding-top: 1.5rem; }
  div[data-testid="metric-container"] {
      background:#f8f9fa; border-radius:10px;
      padding:12px; border-left:4px solid #457b9d;
  }
  .card {
      background:white; border-radius:12px;
      padding:20px; box-shadow:0 2px 8px rgba(0,0,0,0.08);
      margin-bottom:16px;
  }
  .pill-red    {background:#fff0f0;color:#d00000;padding:3px 12px;
                border-radius:20px;font-weight:700;font-size:0.82rem}
  .pill-yellow {background:#fff8e1;color:#856404;padding:3px 12px;
                border-radius:20px;font-weight:700;font-size:0.82rem}
  .pill-green  {background:#f0fff4;color:#2d6a4f;padding:3px 12px;
                border-radius:20px;font-weight:700;font-size:0.82rem}
</style>
""", unsafe_allow_html=True)


# =============================================================================
# HELPERS
# =============================================================================
def lookup_student(adm_no):
    """Fetch a student's latest risk report from the DB by admission number."""
    conn = get_connection()
    student = conn.execute(
        "SELECT * FROM students WHERE adm_no=?", (adm_no,)
    ).fetchone()
    report = conn.execute(
        "SELECT * FROM risk_reports WHERE adm_no=? ORDER BY created_at DESC LIMIT 1",
        (adm_no,)
    ).fetchone()
    subjects = conn.execute(
        """SELECT sa.* FROM subject_attendance sa
           JOIN uploads u ON sa.upload_id=u.id
           WHERE sa.adm_no=? ORDER BY u.uploaded_at DESC""",
        (adm_no,)
    ).fetchall()
    comms = conn.execute(
        "SELECT * FROM communication_logs WHERE adm_no=? ORDER BY id DESC",
        (adm_no,)
    ).fetchall()
    conn.close()
    return (
        dict(student) if student else None,
        dict(report)  if report  else None,
        [dict(r) for r in subjects],
        [dict(r) for r in comms],
    )


def risk_color(level):
    return {'High Risk':'#d00000','Warning':'#856404','Safe':'#2d6a4f'}.get(level,'#333')

def risk_bg(level):
    return {'High Risk':'#fff0f0','Warning':'#fff8e1','Safe':'#f0fff4'}.get(level,'#eee')

def risk_icon(level):
    return {'High Risk':'🔴','Warning':'🟡','Safe':'🟢'}.get(level,'⚪')


def _logout():
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.rerun()


def is_super_admin():
    """Super-admin (username='admin') sees ALL departments."""
    user = st.session_state.get('user', {})
    return user.get('username') == 'admin'


def admin_dept_scope():
    """
    Returns the department this admin can see.
    Super-admin gets a selector; dept-admin is locked to their dept.
    """
    user = st.session_state.get('user', {})
    if is_super_admin():
        all_depts = get_all_departments_with_stats()
        dept_list = (all_depts if all_depts
                     else ["MCA","MSc IT","BCA","BSc IT"])
        dept_list = ["All Departments"] + dept_list
        chosen = st.sidebar.selectbox("🏛️ Department View", dept_list,
                                      key="admin_dept_scope")
        return None if chosen == "All Departments" else chosen
    else:
        return user.get('department', 'MCA')


def get_scope():
    """
    Returns (is_super, dept_scope) for the current logged-in user.
    Super admin (username='admin') → (True, None) or (True, selected_dept)
    Other admin/faculty → (False, their department)
    Always prefers session-state scope_dept when set.
    """
    user = st.session_state.get('user', {})
    if user.get('username') == 'admin':
        # Super admin — use whatever dept they've scoped to in sidebar
        scope = st.session_state.get('scope_dept')  # None = all depts
        return True, scope
    # Dept admin or faculty — locked to their own department
    dept = (st.session_state.get('scope_dept')
            or user.get('department', ''))
    return False, dept


def scope_uploads(uploads, dept):
    """Filter uploads list by department if dept given."""
    if not dept:
        return uploads
    return [u for u in uploads if u.get('department') == dept]


# ── DYNAMIC DROPDOWN HELPERS (pull from Master Data, not hardcoded) ───────────
def dept_divisions(dept_name):
    """Divisions for a dept from DB. Falls back to A-D if none configured."""
    if not dept_name:
        return ["A", "B", "C", "D"]
    divs = get_divisions_by_dept(dept_name)
    return divs if divs else ["A", "B", "C", "D"]


def dept_semesters(dept_name):
    """Semester numbers for a dept from DB. Falls back to 1-8 if none configured."""
    if not dept_name:
        return list(range(1, 9))
    sems = get_semesters_by_dept(dept_name)
    return sems if sems else list(range(1, 9))


def all_dept_names():
    """All active department names from DB."""
    depts = get_all_departments_with_stats()
    return depts if depts else ["MCA", "MSc IT", "BCA", "BSc IT"]


# =============================================================================
# ── LOGIN PAGE ────────────────────────────────────────────────────────────────
# =============================================================================
def page_login():
    st.markdown("""
    <div style='text-align:center;padding:30px 0 10px'>
      <h1 style='color:#1d3557;font-size:2.2rem'>🎓 LJ University</h1>
      <h3 style='color:#457b9d;font-weight:400'>
        AI-Driven Attendance Early Warning System
      </h3>
    </div>
    """, unsafe_allow_html=True)

    _, col, _ = st.columns([1, 1.5, 1])
    with col:
        tab_staff, tab_student = st.tabs(["👨‍💼  Staff Login", "🎓  Student Login"])

        # ── STAFF LOGIN (Admin + Faculty) ────────────────────────────────────
        with tab_staff:
            st.markdown("<br>", unsafe_allow_html=True)

            # ── STEP 2: Department confirmation (faculty only) ────────────
            if st.session_state.login_step == 2:
                temp_user = st.session_state.login_user_temp
                st.success(f"✅ Welcome, **{temp_user['full_name']}** ({temp_user['role'].title()})")
                st.markdown("---")
                st.markdown("### 🏛️ Select Your Department")
                st.info("Choose the department you belong to. "
                        "You will only see data for this department.")

                dept_opts = all_dept_names()
                # Pre-select if already set in user profile
                preset_idx = 0
                stored_dept = temp_user.get('department','')
                if stored_dept and stored_dept in dept_opts:
                    preset_idx = dept_opts.index(stored_dept)

                sel_dept = st.selectbox("Your Department", dept_opts,
                                         index=preset_idx, key="login_dept_sel")

                c1, c2 = st.columns(2)
                with c1:
                    if st.button("✅ Confirm & Enter", type="primary",
                                  use_container_width=True, key="dept_confirm_btn"):
                        # Update user's department in session and DB
                        temp_user['department'] = sel_dept
                        st.session_state.user      = temp_user
                        st.session_state.logged_in = True
                        st.session_state.scope_dept = sel_dept
                        st.session_state.portal    = 'faculty'
                        st.session_state.login_step = 1
                        st.session_state.login_user_temp = None
                        st.rerun()
                with c2:
                    if st.button("← Back", use_container_width=True, key="dept_back_btn"):
                        st.session_state.login_step     = 1
                        st.session_state.login_user_temp = None
                        st.rerun()
                return   # don't render step 1 while step 2 is active

            # ── STEP 1: Credentials ───────────────────────────────────────
            st.markdown("""
            <div style='background:#e8f4fd;border-radius:8px;padding:10px 14px;
                        margin-bottom:12px;font-size:0.85rem;color:#1d3557'>
              🔑 <b>Faculty:</b> Your username &amp; password are provided by your
              Admin. Contact your HOD/Admin if you don't have credentials.
            </div>
            """, unsafe_allow_html=True)

            role_sel = st.selectbox("I am a", ["Faculty / Coordinator", "Admin"],
                                     key="login_role_hint")
            username = st.text_input("Username", placeholder="e.g. jbaxi", key="adm_user")
            password = st.text_input("Password", type="password",
                                     placeholder="Enter password", key="adm_pass")

            if st.button("🔐 Login", use_container_width=True,
                         type="primary", key="adm_btn"):
                if not username or not password:
                    st.error("Please enter username and password.")
                else:
                    user = verify_login(username, password)
                    if user:
                        if user['role'] == 'admin':
                            # Admin: straight in, no dept prompt
                            st.session_state.logged_in = True
                            st.session_state.user      = user
                            # Super admin clears scope; dept admin sets to own dept
                            if user['username'] == 'admin':
                                st.session_state.scope_dept = None
                            else:
                                st.session_state.scope_dept = user.get('department','')
                            st.session_state.portal = 'admin'
                            st.rerun()
                        else:
                            # Faculty: go to dept confirmation step
                            st.session_state.login_step     = 2
                            st.session_state.login_user_temp = user
                            st.rerun()
                    else:
                        st.error("❌ Invalid credentials. Please try again.")
            st.caption("Default super-admin → username: `admin` | password: `admin123`")

        # ── STUDENT LOGIN ────────────────────────────────────────────────────
        with tab_student:
            st.markdown("<br>", unsafe_allow_html=True)
            st.info("Enter your Admission Number to view your attendance report.")
            adm_input = st.text_input("Admission Number",
                                      placeholder="e.g. 25004401110006",
                                      key="stu_adm")
            if st.button("View My Report", use_container_width=True,
                         type="primary", key="stu_btn"):
                if not adm_input.strip():
                    st.error("Please enter your admission number.")
                else:
                    stu, rep, subs, comms = lookup_student(adm_input.strip())
                    if not stu:
                        st.error("❌ Admission number not found. "
                                 "Please ask your faculty to upload attendance first.")
                    else:
                        st.session_state.logged_in   = True
                        st.session_state.portal      = 'student'
                        st.session_state.student_data = {
                            'student' : stu,
                            'report'  : rep,
                            'subjects': subs,
                            'comms'   : comms,
                        }
                        st.rerun()


# =============================================================================
# ── STUDENT PORTAL ────────────────────────────────────────────────────────────
# =============================================================================
def student_portal():
    data     = st.session_state.get('student_data', {})
    student  = data.get('student', {})
    report   = data.get('report',  {})
    subjects = data.get('subjects', [])
    comms    = data.get('comms',   [])

    name = student.get('full_name', 'Student').title()

    # ── Sidebar ──────────────────────────────────────────────────────────────
    with st.sidebar:
        st.markdown(f"### 🎓 {name}")
        st.markdown(f"**Dept:** {student.get('department','')}")
        st.markdown(f"**Div:** {student.get('division','')}  |  "
                    f"**Sem:** {student.get('semester','')}")
        st.markdown(f"**Adm No:** `{student.get('adm_no','')}`")
        st.markdown("---")
        page = st.radio("My Menu", [
            "🏠 My Dashboard",
            "📚 My Subjects",
            "⚠️ My Risk Report",
            "📬 My Alerts",
        ])
        st.markdown("---")
        if st.button("Logout", use_container_width=True):
            _logout()

    if not report:
        st.warning("⚠️ Your attendance report has not been generated yet. "
                   "Please contact your faculty.")
        return

    level = report.get('risk_level', 'Safe')
    pct   = report.get('total_pct', 0)
    score = report.get('risk_score', 0)

    # ── PAGE: My Dashboard ───────────────────────────────────────────────────
    if "Dashboard" in page:
        bg   = risk_bg(level)
        col  = risk_color(level)
        icon = risk_icon(level)
        st.markdown(f"""
        <div style='background:linear-gradient(135deg,#1d3557,#457b9d);
                    border-radius:14px;padding:28px 32px;margin-bottom:24px'>
          <h2 style='color:white;margin:0'>Welcome back, {name.split()[0]}! 👋</h2>
          <p style='color:#a8dadc;margin:6px 0 0'>
            {student.get('department','')} | Division {student.get('division','')} |
            {student.get('semester','')} | Adm: {student.get('adm_no','')}
          </p>
        </div>
        """, unsafe_allow_html=True)

        st.markdown(f"""
        <div style='background:{bg};border-left:6px solid {col};
                    border-radius:12px;padding:20px 24px;margin-bottom:20px'>
          <div style='font-size:1.5rem;font-weight:800;color:{col}'>
            {icon} Your Attendance Status: {level}
          </div>
          <div style='color:#444;margin-top:6px;font-size:0.95rem'>
            {'⚠️ Immediate action required — you are at risk of being detained.'
              if level == 'High Risk' else
             '📢 Your attendance needs improvement soon.'
              if level == 'Warning' else
             '✅ Great! Keep maintaining your attendance.'}
          </div>
        </div>
        """, unsafe_allow_html=True)

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("📊 Overall Attendance", f"{pct}%",
                  delta=f"{round(pct - THRESHOLD_SAFE, 1)}% vs 75% required",
                  delta_color="normal")
        c2.metric("✅ Classes Present",  report.get('total_present', 0))
        c3.metric("❌ Classes Absent",   report.get('total_absent', 0))
        c4.metric("🎯 Risk Score",       f"{score}/100")

        st.markdown("---")
        st.markdown("#### Your Attendance Progress")
        gauge_col = "#2d6a4f" if pct >= 75 else ("#f48c06" if pct >= 60 else "#d00000")
        st.markdown(f"""
        <div style='margin:10px 0 4px;font-size:0.9rem;color:#555'>
          0% &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
          &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
          Required: 75%
          &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
          &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;100%
        </div>
        <div style='background:#eee;border-radius:10px;height:28px;position:relative'>
          <div style='background:{gauge_col};width:{min(pct,100)}%;height:28px;
                      border-radius:10px;display:flex;align-items:center;
                      padding-left:10px;color:white;font-weight:700'>
            {pct}%
          </div>
          <div style='position:absolute;left:75%;top:-8px;border-left:2px dashed #d00000;
                      height:44px'></div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        st.info(f"💡 **What to do:** {report.get('recommendation','')}")

    # ── PAGE: My Subjects ────────────────────────────────────────────────────
    elif "Subjects" in page:
        st.markdown("## 📚 My Subject-wise Attendance")

        if not subjects:
            st.info("Subject-wise data not available yet.")
            return

        seen = {}
        for s in subjects:
            sn = s['subject_name']
            if sn not in seen:
                seen[sn] = s

        sub_list = sorted(seen.values(), key=lambda x: x['pct'])

        crit = sum(1 for s in sub_list if s['pct'] < 60)
        low  = sum(1 for s in sub_list if 60 <= s['pct'] < 75)
        ok   = sum(1 for s in sub_list if s['pct'] >= 75)

        c1, c2, c3 = st.columns(3)
        c1.metric("🔴 Critical (<60%)", crit)
        c2.metric("🟡 Low (60–75%)",    low)
        c3.metric("🟢 OK (≥75%)",       ok)
        st.markdown("---")

        for s in sub_list:
            spct   = s['pct']
            scolor = "#d00000" if spct < 60 else ("#f48c06" if spct < 75 else "#2d6a4f")
            slabel = "🔴 CRITICAL" if spct < 60 else ("🟡 LOW" if spct < 75 else "🟢 OK")
            sbg    = "#fff0f0"    if spct < 60 else ("#fff8e1" if spct < 75 else "#f0fff4")

            st.markdown(f"""
            <div style='background:{sbg};border-left:5px solid {scolor};
                        border-radius:10px;padding:14px 18px;margin-bottom:10px'>
              <div style='display:flex;justify-content:space-between;align-items:center'>
                <span style='font-weight:700;color:#1d3557;font-size:1rem'>
                  {s['subject_name']}
                </span>
                <span style='color:{scolor};font-weight:800;font-size:1.1rem'>
                  {spct}% &nbsp; {slabel}
                </span>
              </div>
              <div style='color:#555;font-size:0.87rem;margin:6px 0 8px'>
                Present: <b>{s['present']}</b> classes &nbsp;|&nbsp;
                Absent: <b style='color:{scolor}'>{s['absent']}</b> classes
              </div>
              <div style='background:#e0e0e0;border-radius:6px;height:14px'>
                <div style='background:{scolor};width:{min(spct,100)}%;
                            height:14px;border-radius:6px'></div>
              </div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("#### 💡 Subject Recommendations")
        for s in sub_list:
            if s['pct'] < 75:
                total = s['present'] + s['absent']
                needed = max(0, round(0.75 * total - s['present']))
                st.warning(
                    f"**{s['subject_name']}** ({s['pct']}%) — "
                    f"You need to attend approx. **{needed} more classes** "
                    f"to reach 75% in this subject."
                )

    # ── PAGE: My Risk Report ─────────────────────────────────────────────────
    elif "Risk" in page:
        st.markdown("## ⚠️ My Risk Report")

        level  = report.get('risk_level', 'Safe')
        icon   = risk_icon(level)
        col    = risk_color(level)
        bg     = risk_bg(level)

        st.markdown(f"""
        <div style='background:{bg};border:2px solid {col};
                    border-radius:12px;padding:20px 24px;margin-bottom:20px'>
          <div style='font-size:1.4rem;font-weight:800;color:{col}'>
            {icon} Risk Level: {level}
          </div>
          <div style='font-size:2.5rem;font-weight:900;color:{col};margin:4px 0'>
            Score: {report.get('risk_score',0)} / 100
          </div>
          <div style='color:#555;font-size:0.9rem'>
            Report generated: {report.get('report_date','N/A')}
          </div>
        </div>
        """, unsafe_allow_html=True)

        reasons_raw = report.get('reasons', '')
        reasons     = [r.strip() for r in reasons_raw.split('|') if r.strip()]

        if reasons:
            st.markdown("#### 📌 Why You Were Flagged")
            for r in reasons:
                if 'critical' in r.lower() or 'below 50' in r.lower():
                    st.error(f"🔴 {r}")
                elif 'below' in r.lower() or 'low' in r.lower():
                    st.warning(f"🟡 {r}")
                else:
                    st.info(f"ℹ️ {r}")

        st.markdown("---")
        st.markdown("#### 💡 What You Should Do")
        st.success(f"**{report.get('recommendation', 'Please consult your faculty.')}**")

        st.markdown("---")
        worst_sub = report.get('worst_subject', 'N/A')
        worst_pct = report.get('worst_pct', 0)
        pattern   = report.get('absence_pattern', '').title()
        st.markdown("#### 📊 Key Facts")
        k1, k2, k3 = st.columns(3)
        k1.metric("Weakest Subject Attendance", f"{worst_pct}%")
        k2.metric("Weakest Subject", worst_sub[:25] if worst_sub else "N/A")
        k3.metric("Absence Pattern", pattern or "N/A")

    # ── PAGE: My Alerts ──────────────────────────────────────────────────────
    elif "Alerts" in page:
        st.markdown("## 📬 My Alerts & Messages")

        if not comms:
            st.info("No messages have been sent to you yet.")
            return

        st.success(f"{len(comms)} message(s) on record for your admission number.")
        for c in comms:
            channel = c.get('channel', 'email').upper()
            icon    = "📧" if channel == "EMAIL" else "💬"
            with st.expander(
                f"{icon} {channel} — Sent on {c.get('sent_at','')[:16]}  |  "
                f"Status: {c.get('status','').upper()}"
            ):
                st.text_area("Message", c.get('message_text', ''),
                             height=200, disabled=True,
                             key=f"msg_{c.get('id','')}")


# =============================================================================
# ══════════════════════════════════════════════════════════════════════════════
# FACULTY PORTAL
# ══════════════════════════════════════════════════════════════════════════════
# =============================================================================

def faculty_sidebar():
    user = st.session_state.user
    assignments = get_faculty_subjects(user['id'])
    n_subjects  = len(assignments)

    # Faculty always scoped to the dept they selected at login
    faculty_dept = st.session_state.get('scope_dept') or user.get('department','')

    with st.sidebar:
        st.markdown(f"""
        <div style='text-align:center;padding:10px 0 12px'>
          <div style='font-size:2rem'>👨‍🏫</div>
          <div style='font-weight:700;font-size:1rem'>{user['full_name']}</div>
          <div style='font-size:0.8rem;opacity:0.8'>{user['role'].title()}</div>
        </div>
        """, unsafe_allow_html=True)

        # Dept badge — locked, set at login
        st.markdown(f"""
        <div style='background:#2a4a6b;border-radius:8px;padding:8px 12px;
                    text-align:center;margin-bottom:8px'>
          <div style='font-size:0.72rem;color:#a8dadc;letter-spacing:1px'>YOUR DEPARTMENT</div>
          <div style='font-size:1rem;font-weight:700;color:white'>{faculty_dept}</div>
          <div style='font-size:0.75rem;color:#a8dadc'>{n_subjects} subject(s) assigned</div>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("---")
        pages = [
            "📊  My Dashboard",
            "📚  My Subjects",
            "📤  Upload Attendance",
            "⚠️   At-Risk Students",
            "📉  Low Attendance Report",
            "📊  Student Performance",
            "🚫  Blacklist / Defaulters",
            "📱  WhatsApp Alerts",
            "📨  Communication",
        ]
        page = st.radio("Faculty Menu", pages, label_visibility="collapsed")
        st.markdown("---")
        if st.button("🚪 Logout", use_container_width=True):
            _logout()
    return page, assignments


# ── FACULTY PAGE: DASHBOARD ───────────────────────────────────────────────────
def faculty_dashboard(assignments):
    user = st.session_state.user

    st.markdown(f"""
    <div style='background:linear-gradient(135deg,#2d6a4f,#52b788);
                border-radius:14px;padding:24px 30px;margin-bottom:24px'>
      <h2 style='color:white;margin:0'>👨‍🏫 Faculty Dashboard</h2>
      <p style='color:#b7e4c7;margin:4px 0 0'>
        Welcome, {user['full_name']} &nbsp;|&nbsp;
        {user['department']} &nbsp;|&nbsp;
        {datetime.now().strftime('%d %B %Y')}
      </p>
    </div>
    """, unsafe_allow_html=True)

    if not assignments:
        st.warning("⚠️ No subjects have been assigned to you yet. "
                   "Please contact the Admin to assign your subjects.")
        return

    # Pull stats from DB
    conn = get_connection()
    total_students_taught = 0
    at_risk_count         = 0
    high_risk_count       = 0

    subject_cards = []
    for a in assignments:
        students = get_students_for_subject(
            a['subject_name'], a['department'], a['division']
        )
        n_total    = len(students)
        n_at_risk  = sum(1 for s in students if s.get('risk_level') in ('High Risk','Warning'))
        n_high     = sum(1 for s in students if s.get('risk_level') == 'High Risk')
        avg_pct    = round(sum(s['pct'] for s in students)/n_total, 1) if n_total else 0

        total_students_taught += n_total
        at_risk_count         += n_at_risk
        high_risk_count       += n_high

        subject_cards.append({
            'subject_name': a['subject_name'],
            'department'  : a['department'],
            'semester'    : a['semester'],
            'division'    : a['division'],
            'n_total'     : n_total,
            'n_at_risk'   : n_at_risk,
            'n_high'      : n_high,
            'avg_pct'     : avg_pct,
        })
    conn.close()

    # Summary metrics
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("📚 Subjects Assigned",  len(assignments))
    c2.metric("👨‍🎓 Total Students",    total_students_taught)
    c3.metric("⚠️ At-Risk Students",   at_risk_count)
    c4.metric("🔴 High Risk",          high_risk_count)

    st.markdown("---")
    st.markdown("### 📋 Your Subjects at a Glance")

    for card in subject_cards:
        pct    = card['avg_pct']
        scolor = "#d00000" if pct < 60 else ("#f48c06" if pct < 75 else "#2d6a4f")
        sbg    = "#fff0f0" if pct < 60 else ("#fff8e1" if pct < 75 else "#f0fff4")

        st.markdown(f"""
        <div style='background:{sbg};border-left:5px solid {scolor};
                    border-radius:10px;padding:14px 20px;margin-bottom:10px'>
          <div style='display:flex;justify-content:space-between;align-items:center'>
            <div>
              <span style='font-weight:700;color:#1d3557;font-size:1rem'>
                {card['subject_name']}
              </span><br>
              <span style='font-size:0.82rem;color:#666'>
                {card['department']} | Sem: {card['semester']} | Div: {card['division']}
              </span>
            </div>
            <div style='text-align:right'>
              <span style='font-size:1.3rem;font-weight:800;color:{scolor}'>
                {pct}%
              </span><br>
              <span style='font-size:0.8rem;color:#888'>class avg</span>
            </div>
          </div>
          <div style='display:flex;gap:20px;margin-top:10px;font-size:0.85rem'>
            <span>👨‍🎓 <b>{card['n_total']}</b> students</span>
            <span>⚠️ <b style='color:#856404'>{card['n_at_risk']}</b> at risk</span>
            <span>🔴 <b style='color:#d00000'>{card['n_high']}</b> high risk</span>
          </div>
          <div style='background:#e0e0e0;border-radius:6px;height:10px;margin-top:8px'>
            <div style='background:{scolor};width:{min(pct,100)}%;
                        height:10px;border-radius:6px'></div>
          </div>
        </div>
        """, unsafe_allow_html=True)


# ── FACULTY PAGE: MY SUBJECTS ─────────────────────────────────────────────────
def faculty_my_subjects(assignments):
    st.markdown("## 📚 My Subjects — Detailed View")

    if not assignments:
        st.warning("No subjects assigned. Contact Admin.")
        return

    for a in assignments:
        st.markdown(f"""
        <div style='background:#e8f4fd;border-radius:10px;
                    padding:12px 18px;margin-bottom:6px'>
          <b style='font-size:1.05rem;color:#1d3557'>{a['subject_name']}</b>
          &nbsp;|&nbsp; {a['department']} &nbsp;|&nbsp;
          Sem: {a['semester']} &nbsp;|&nbsp; Div: {a['division']}
        </div>
        """, unsafe_allow_html=True)

        students = get_students_for_subject(
            a['subject_name'], a['department'], a['division']
        )

        if not students:
            st.info("No student data available for this subject yet.")
            st.markdown("<br>", unsafe_allow_html=True)
            continue

        rows = [{
            'Student Name'  : (s.get('student_name') or '').title(),
            'Adm No'        : s['adm_no'],
            'Present'       : s['present'],
            'Absent'        : s['absent'],
            'Subject %'     : float(s['pct']),
            'Overall %'     : float(s.get('overall_pct') or 0),
            'Risk Level'    : risk_icon(s.get('risk_level','')) + ' ' + (s.get('risk_level') or '—'),
            'Risk Score'    : int(s.get('risk_score') or 0),
        } for s in students]

        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, hide_index=True,
            column_config={
                "Subject %"  : st.column_config.ProgressColumn(
                    "Subject %", format="%.0f%%", min_value=0, max_value=100),
                "Overall %"  : st.column_config.ProgressColumn(
                    "Overall %", format="%.0f%%", min_value=0, max_value=100),
                "Risk Score" : st.column_config.ProgressColumn(
                    "Risk Score", format="%d", min_value=0, max_value=100),
            })

        # Quick stats
        avg = round(sum(s['pct'] for s in students)/len(students), 1)
        low = sum(1 for s in students if s['pct'] < 75)
        st.caption(f"Class average for this subject: **{avg}%** | "
                   f"Students below 75%: **{low}**")
        st.markdown("---")


# ── FACULTY PAGE: UPLOAD ATTENDANCE ──────────────────────────────────────────
def faculty_upload(assignments):
    st.markdown("## 📤 Upload Attendance")
    user = st.session_state.user

    if not assignments:
        st.warning("No subjects assigned to you. Contact Admin to get subjects assigned.")
        return

    st.info("You can upload attendance for any of your assigned subjects. "
            "The system will automatically analyze and save it.")

    # Build assignment options
    assign_opts = {
        f"{a['subject_name']} — {a['department']} | Sem {a['semester']} | Div {a['division']}": a
        for a in assignments
    }

    sel_label = st.selectbox("Select Your Subject & Division", list(assign_opts.keys()))
    sel_a     = assign_opts[sel_label]

    st.markdown(f"""
    <div style='background:#f0fff4;border-left:4px solid #2d6a4f;
                border-radius:8px;padding:10px 16px;margin:10px 0'>
      📚 <b>Subject:</b> {sel_a['subject_name']} &nbsp;|&nbsp;
      🏛️ <b>Dept:</b> {sel_a['department']} &nbsp;|&nbsp;
      📅 <b>Sem:</b> {sel_a['semester']} &nbsp;|&nbsp;
      🔤 <b>Div:</b> {sel_a['division']}
    </div>
    """, unsafe_allow_html=True)

    st.markdown("#### Upload Excel File")
    uploaded = st.file_uploader(
        "Choose attendance Excel file (.xlsx)",
        type=["xlsx"],
        help="Upload the division's full attendance file. All subjects will be parsed.",
        key="fac_uploader"
    )

    if not uploaded:
        st.markdown("**Expected format:** Row 3 = Subject names, Row 5 onwards = Student data "
                    "with Present/Absent/% columns per subject.")
        return

    if st.button("🚀 Run Analysis", type="primary", use_container_width=True,
                 key="fac_run_btn"):
        temp_path = f"temp_fac_{uploaded.name}"
        with open(temp_path, "wb") as f:
            f.write(uploaded.getbuffer())

        try:
            with st.spinner("🔄 Reading file..."):
                subjects, raw = parse_attendance_file(temp_path)

            with st.spinner("🔄 Validating data..."):
                valid, issues = validate_students(raw)

            with st.spinner("🔄 Calculating risk scores..."):
                analyzed = analyze_all_students(valid)
                stats    = compute_division_stats(analyzed, subjects)

            with st.spinner("🔄 Detecting patterns..."):
                analyzed, prob_subs, boundary = run_pattern_analysis(
                    analyzed, subjects, stats['avg_overall_pct']
                )
                messages = generate_all_messages(analyzed)

            with st.spinner("🔄 Saving to database..."):
                uid = save_upload(
                    sel_a['department'], sel_a['division'], sel_a['semester'],
                    uploaded.name, len(analyzed), len(subjects),
                    uploaded_by=user['id']
                )
                save_students_and_attendance(
                    uid, analyzed, subjects,
                    sel_a['department'], sel_a['division'], sel_a['semester']
                )
                rids = save_risk_reports(uid, analyzed)

            # Store in faculty session
            st.session_state.fac_analyzed   = analyzed
            st.session_state.fac_subjects   = subjects
            st.session_state.fac_stats      = stats
            st.session_state.fac_messages   = messages
            st.session_state.fac_upload_id  = uid
            st.session_state.fac_report_ids = rids

            if issues:
                st.warning(f"⚠️ {len(issues)} row(s) skipped due to data issues.")

        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

        high = sum(1 for s in analyzed if s['risk_level'] == 'High Risk')
        warn = sum(1 for s in analyzed if s['risk_level'] == 'Warning')
        safe = sum(1 for s in analyzed if s['risk_level'] == 'Safe')

        st.success("✅ Attendance uploaded and analyzed successfully!")
        st.markdown("---")

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total Students",  len(analyzed))
        c2.metric("Division Avg",    f"{stats['avg_overall_pct']}%")
        c3.metric("🔴 High Risk",     high)
        c4.metric("🟡 Warning",       warn)
        c5.metric("🟢 Safe",          safe)

        st.info("Use **⚠️ At-Risk Students** in the sidebar to view flagged students.")


# ── FACULTY PAGE: LOW ATTENDANCE REPORT (<50%) ───────────────────────────────
def faculty_low_attendance_report(assignments):
    """Subject-wise report for students below a configurable threshold,
    with downloadable Excel and one-click WhatsApp notifications."""
    import io, urllib.parse

    st.markdown("""
    <div style='background:linear-gradient(135deg,#c9184a,#ff4d6d);
                border-radius:14px;padding:22px 28px;margin-bottom:20px;color:white'>
      <div style='font-size:1.4rem;font-weight:700'>
        📉 Subject-wise Low Attendance Report
      </div>
      <div style='font-size:0.9rem;margin-top:4px;opacity:0.92'>
        Students whose attendance falls below threshold — download report & send WhatsApp alerts.
      </div>
    </div>
    """, unsafe_allow_html=True)

    user = st.session_state.user
    _, dept = get_scope()
    faculty_dept = dept or user.get('department', '')

    if not assignments:
        st.warning("No subjects assigned. Contact Admin.")
        return

    # ── Controls ─────────────────────────────────────────────────────────────
    ctrl1, ctrl2, ctrl3 = st.columns([2, 2, 2])
    with ctrl1:
        threshold = st.selectbox(
            "Show students below (%)",
            [50, 60, 75],
            index=0,
            key="lar_threshold"
        )
    with ctrl2:
        subj_opts = ["All Subjects"] + [a['subject_name'] for a in assignments]
        sel_subj  = st.selectbox("Subject Filter", subj_opts, key="lar_subj")
    with ctrl3:
        show_wa = st.checkbox("Show WhatsApp Notify", value=True, key="lar_show_wa")

    st.markdown("---")

    # ── Gather data per subject ───────────────────────────────────────────────
    all_low_rows   = []     # flat list for combined Excel / stats
    subject_data   = {}     # {subject_name: [student_rows]}

    for a in assignments:
        if sel_subj != "All Subjects" and a['subject_name'] != sel_subj:
            continue

        students_raw = get_students_for_subject(
            a['subject_name'], a['department'], a['division']
        )
        low = [s for s in students_raw if float(s.get('pct') or 0) < threshold]
        if low:
            subject_data[a['subject_name']] = {'assignment': a, 'students': low}
            for s in low:
                all_low_rows.append({
                    'Subject'       : a['subject_name'],
                    'Department'    : a['department'],
                    'Division'      : a['division'],
                    'Semester'      : a['semester'],
                    'Student Name'  : (s.get('student_name') or '').title(),
                    'Adm No'        : s.get('adm_no', ''),
                    'Present'       : int(s.get('present') or 0),
                    'Absent'        : int(s.get('absent')  or 0),
                    'Subject %'     : float(s.get('pct') or 0),
                    'Overall %'     : float(s.get('overall_pct') or 0),
                    'Risk Level'    : s.get('risk_level') or 'High Risk',
                    'Phone'         : s.get('phone_number') or '',
                    'Parent Phone'  : s.get('parent_phone') or '',
                })

    # ── Summary banner ───────────────────────────────────────────────────────
    total_students = len({r['Adm No'] for r in all_low_rows})
    total_subjects = len(subject_data)
    s1, s2, s3 = st.columns(3)
    s1.metric(f"📉 Students Below {threshold}%", total_students)
    s2.metric("📚 Subjects Affected",            total_subjects)
    s3.metric("⚠️ Threshold",                     f"< {threshold}%")

    if not all_low_rows:
        st.success(f"🎉 No students below {threshold}% found for your subjects!")
        return

    # ── Download buttons ─────────────────────────────────────────────────────
    st.markdown("### 📥 Download Full Report")
    dl1, dl2 = st.columns(2)

    # CSV
    with dl1:
        csv_df = pd.DataFrame(all_low_rows).drop(columns=['Phone','Parent Phone'], errors='ignore')
        st.download_button(
            f"⬇️ Download CSV (All Subjects)",
            data      = csv_df.to_csv(index=False).encode('utf-8'),
            file_name = f"low_attendance_below{threshold}pct_{datetime.now().strftime('%Y%m%d')}.csv",
            mime      = "text/csv",
            use_container_width=True
        )

    # Excel (multi-sheet: one per subject + summary)
    with dl2:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            # Summary sheet
            summary_rows = []
            for sname, sdata in subject_data.items():
                a  = sdata['assignment']
                ss = sdata['students']
                summary_rows.append({
                    'Subject'         : sname,
                    'Department'      : a['department'],
                    'Division'        : a['division'],
                    'Semester'        : a['semester'],
                    f'Students < {threshold}%' : len(ss),
                    'Avg Attendance %': round(
                        sum(float(s.get('pct') or 0) for s in ss) / len(ss), 1
                    ),
                    'Min %'           : round(min(float(s.get('pct') or 0) for s in ss), 1),
                })
            pd.DataFrame(summary_rows).to_excel(
                writer, sheet_name='Summary', index=False)

            # Per-subject sheets
            for sname, sdata in subject_data.items():
                ss = sdata['students']
                rows_xl = [{
                    'Student Name' : (s.get('student_name') or '').title(),
                    'Adm No'       : s.get('adm_no', ''),
                    'Present'      : int(s.get('present') or 0),
                    'Absent'       : int(s.get('absent')  or 0),
                    'Subject %'    : float(s.get('pct') or 0),
                    'Overall %'    : float(s.get('overall_pct') or 0),
                    'Risk Level'   : s.get('risk_level') or 'High Risk',
                } for s in ss]
                safe_sheet = sname[:28].replace('/', '-').replace('\\', '-')
                pd.DataFrame(rows_xl).to_excel(
                    writer, sheet_name=safe_sheet, index=False)

            # Faculty info sheet
            pd.DataFrame([{
                'Generated By'  : user['full_name'],
                'Department'    : faculty_dept,
                'Threshold'     : f'< {threshold}%',
                'Generated On'  : datetime.now().strftime('%d %B %Y %H:%M'),
                'Total Students': total_students,
                'Subjects Count': total_subjects,
            }]).to_excel(writer, sheet_name='Report Info', index=False)

        buf.seek(0)
        st.download_button(
            f"⬇️ Download Excel (Multi-sheet)",
            data      = buf.getvalue(),
            file_name = f"low_attendance_below{threshold}pct_{datetime.now().strftime('%Y%m%d')}.xlsx",
            mime      = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

    st.markdown("---")

    # ── Per-subject cards ─────────────────────────────────────────────────────
    for sname, sdata in subject_data.items():
        a   = sdata['assignment']
        ss  = sdata['students']
        avg = round(sum(float(s.get('pct') or 0) for s in ss) / len(ss), 1)

        st.markdown(f"""
        <div style='background:#fff0f0;border-left:6px solid #c9184a;
                    border-radius:12px;padding:16px 20px;margin-bottom:6px'>
          <div style='display:flex;justify-content:space-between;align-items:center'>
            <div>
              <span style='font-size:1.1rem;font-weight:700;color:#c9184a'>
                📚 {sname}
              </span>
              <span style='font-size:0.83rem;color:#666;margin-left:12px'>
                {a['department']} | Div {a['division']} | Sem {a['semester']}
              </span>
            </div>
            <div style='font-size:1rem;font-weight:700;color:#c9184a'>
              {len(ss)} students below {threshold}% &nbsp;|&nbsp; Avg: {avg}%
            </div>
          </div>
        </div>
        """, unsafe_allow_html=True)

        with st.expander(f"▶ View {len(ss)} students — {sname}", expanded=False):
            # Table
            tbl_rows = [{
                'Student Name': (s.get('student_name') or '').title(),
                'Adm No'      : s.get('adm_no',''),
                'Present'     : int(s.get('present') or 0),
                'Absent'      : int(s.get('absent')  or 0),
                'Subject %'   : float(s.get('pct') or 0),
                'Overall %'   : float(s.get('overall_pct') or 0),
                'Risk'        : s.get('risk_level') or 'High Risk',
            } for s in ss]
            tbl_df = pd.DataFrame(tbl_rows)
            st.dataframe(tbl_df, use_container_width=True, hide_index=True,
                column_config={
                    'Subject %': st.column_config.ProgressColumn(
                        format="%.0f%%", min_value=0, max_value=100),
                    'Overall %': st.column_config.ProgressColumn(
                        format="%.0f%%", min_value=0, max_value=100),
                })

            # Per-subject download
            buf2 = io.BytesIO()
            with pd.ExcelWriter(buf2, engine='openpyxl') as w2:
                tbl_df.to_excel(w2, index=False, sheet_name=sname[:28])
            buf2.seek(0)
            st.download_button(
                f"⬇️ Download {sname} Report",
                data      = buf2.getvalue(),
                file_name = f"{sname[:30].replace(' ','_')}_below{threshold}pct.xlsx",
                mime      = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key       = f"dl_subj_{sname[:20]}"
            )

            # ── WhatsApp Notify section ───────────────────────────────────────
            if show_wa:
                st.markdown("---")
                st.markdown("#### 📱 Notify Students via WhatsApp")

                for s in ss:
                    phone  = (s.get('phone_number')  or '').strip()
                    parent = (s.get('parent_phone')   or '').strip()
                    spct   = float(s.get('pct') or 0)
                    ovpct  = float(s.get('overall_pct') or 0)
                    sname_ = (s.get('student_name') or '').title()
                    adm    = s.get('adm_no', '')

                    wa_msg = (
                        f"⚠️ ATTENDANCE ALERT — LJ University\n\n"
                        f"Dear Student / Parent,\n\n"
                        f"This is to inform you that the attendance of "
                        f"*{sname_}* (Adm No: {adm}) is critically low.\n\n"
                        f"📚 Subject: *{sname}*\n"
                        f"📉 Subject Attendance: *{spct:.1f}%*\n"
                        f"📊 Overall Attendance: *{ovpct:.1f}%*\n"
                        f"🏛️ {a['department']} | Division {a['division']} | Sem {a['semester']}\n\n"
                        f"⚠️ Minimum required attendance: 75%\n"
                        f"Immediate improvement is necessary to avoid detention.\n\n"
                        f"— {user['full_name']}\n"
                        f"LJ University"
                    )
                    wa_enc = urllib.parse.quote(wa_msg)

                    bg_s   = "#fff0f0" if spct < 50 else "#fff8e1"
                    col_s  = "#d00000" if spct < 50 else "#856404"

                    st.markdown(f"""
                    <div style='background:{bg_s};border-left:4px solid {col_s};
                                border-radius:8px;padding:10px 14px;margin-bottom:4px'>
                      <b style='color:{col_s}'>{sname_}</b>
                      &nbsp; <small style='color:#555'>{adm}</small>
                      &nbsp;&nbsp;
                      <span style='color:{col_s};font-weight:700'>{spct:.1f}%</span>
                      &nbsp;|&nbsp;
                      <small>📱 {phone or 'no phone'} &nbsp; 👨‍👩‍👧 {parent or 'no parent'}</small>
                    </div>
                    """, unsafe_allow_html=True)

                    b1, b2, b3 = st.columns([3, 2, 2])
                    with b2:
                        if phone:
                            clean = phone.replace('+','').replace(' ','').replace('-','')
                            st.markdown(
                                f"<a href='https://wa.me/{clean}?text={wa_enc}' target='_blank'>"
                                f"<button style='background:#25D366;color:white;border:none;"
                                f"border-radius:6px;padding:5px 14px;cursor:pointer;"
                                f"font-size:0.82rem;width:100%'>📱 Notify Student</button></a>",
                                unsafe_allow_html=True
                            )
                        else:
                            st.caption("📱 No student phone")
                    with b3:
                        if parent:
                            cleanp = parent.replace('+','').replace(' ','').replace('-','')
                            st.markdown(
                                f"<a href='https://wa.me/{cleanp}?text={wa_enc}' target='_blank'>"
                                f"<button style='background:#c9184a;color:white;border:none;"
                                f"border-radius:6px;padding:5px 14px;cursor:pointer;"
                                f"font-size:0.82rem;width:100%'>👨‍👩‍👧 Notify Parent</button></a>",
                                unsafe_allow_html=True
                            )
                        else:
                            st.caption("👨‍👩‍👧 No parent phone")

                    with b1:
                        if st.button("✅ Log Alert Sent",
                                     key=f"lar_log_{sname[:10]}_{adm}"):
                            log_whatsapp_sent(adm, sname_, phone or parent,
                                              wa_msg, sent_by=user['id'])
                            st.success("Logged!")

        st.markdown("<br>", unsafe_allow_html=True)


# ── FACULTY PAGE: AT-RISK STUDENTS ───────────────────────────────────────────
def faculty_at_risk(assignments):
    st.markdown("## ⚠️ At-Risk Students — My Department")

    user = st.session_state.user
    _, dept = get_scope()
    faculty_dept = dept or user.get('department', '')

    if not assignments:
        st.warning("No subjects assigned. Contact Admin.")
        return

    # Check if we have session data first
    fac_analyzed = st.session_state.get('fac_analyzed')
    if fac_analyzed:
        st.info("Showing results from the latest upload in this session.")
        at_risk = [s for s in fac_analyzed if s['risk_level'] != 'Safe']
        _render_faculty_at_risk_session(at_risk, st.session_state.fac_stats)
        return

    # Pull from DB — scoped to faculty's department
    results, _ = get_faculty_at_risk_students(user['id'])

    # Enforce dept scope: only show students from faculty's department
    if faculty_dept:
        results = [r for r in results if r.get('department') == faculty_dept]

    if not results:
        st.success("🎉 No at-risk students found for your department in the database. "
                   "Upload attendance data to begin analysis.")
        return

    # Group by subject
    by_subject = {}
    for r in results:
        sn = r['subject_name']
        if sn not in by_subject:
            by_subject[sn] = []
        by_subject[sn].append(r)

    # Filter controls
    fc1, fc2 = st.columns([2, 2])
    with fc1:
        sel_subject = st.selectbox("Filter by Subject",
                                   ["All Subjects"] + list(by_subject.keys()))
    with fc2:
        sel_level = st.multiselect("Risk Level",
                                   ["High Risk", "Warning"],
                                   default=["High Risk", "Warning"])

    display = results if sel_subject == "All Subjects" else by_subject.get(sel_subject, [])
    display = [r for r in display if r.get('risk_level') in sel_level]

    # Summary
    high = sum(1 for r in display if r.get('risk_level') == 'High Risk')
    warn = sum(1 for r in display if r.get('risk_level') == 'Warning')

    m1, m2, m3 = st.columns(3)
    m1.metric("Total Flagged",  len(display))
    m2.metric("🔴 High Risk",    high)
    m3.metric("🟡 Warning",      warn)
    st.markdown("---")

    if not display:
        st.success("No students match the current filter.")
        return

    rows = [{
        'Student Name'  : (r.get('student_name') or '').title(),
        'Adm No'        : r['adm_no'],
        'Subject'       : r['subject_name'][:35],
        'Subject %'     : float(r.get('subject_pct') or 0),
        'Overall %'     : float(r.get('total_pct') or 0),
        'Risk Score'    : int(r.get('risk_score') or 0),
        'Risk Level'    : risk_icon(r.get('risk_level','')) + ' ' + (r.get('risk_level') or ''),
        'Division'      : r.get('division',''),
    } for r in display]

    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True,
        column_config={
            "Subject %"  : st.column_config.ProgressColumn(
                "Subject %", format="%.0f%%", min_value=0, max_value=100),
            "Overall %"  : st.column_config.ProgressColumn(
                "Overall %", format="%.0f%%", min_value=0, max_value=100),
            "Risk Score" : st.column_config.ProgressColumn(
                "Risk Score", format="%d", min_value=0, max_value=100),
        })

    # Download buttons
    dl1, dl2 = st.columns(2)
    with dl1:
        csv = df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Download CSV", csv,
                           "at_risk_my_subjects.csv", "text/csv",
                           use_container_width=True)
    with dl2:
        import io as _io
        buf = _io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='At-Risk Students', index=False)
        buf.seek(0)
        st.download_button("📥 Download Excel", buf.getvalue(),
                           "at_risk_my_subjects.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True)

    # Detailed cards
    st.markdown("---")
    st.markdown("### 🔍 Student Detail Cards")
    for r in display[:30]:   # cap at 30 cards
        lvl  = r.get('risk_level', 'Warning')
        icon = risk_icon(lvl)
        with st.expander(
            f"{icon}  {(r.get('student_name') or '').title()}  |  "
            f"Adm: {r['adm_no']}  |  "
            f"Subject: {r.get('subject_pct',0)}%  |  "
            f"Overall: {r.get('total_pct',0)}%"
        ):
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Subject Attendance", f"{r.get('subject_pct',0)}%")
            col2.metric("Overall Attendance", f"{r.get('total_pct',0)}%")
            col3.metric("Present", r.get('present', '—'))
            col4.metric("Absent",  r.get('absent', '—'))
            st.info(f"💡 {r.get('recommendation', 'Please advise student to attend classes.')}")


def _render_faculty_at_risk_session(at_risk, stats):
    """Render at-risk from session (after upload)."""
    if not at_risk:
        st.success("🎉 No at-risk students found in the latest upload!")
        return

    high = sum(1 for s in at_risk if s['risk_level'] == 'High Risk')
    warn = sum(1 for s in at_risk if s['risk_level'] == 'Warning')

    c1, c2, c3 = st.columns(3)
    c1.metric("Total At-Risk", len(at_risk))
    c2.metric("🔴 High Risk",   high)
    c3.metric("🟡 Warning",     warn)
    st.markdown("---")

    rows = [{
        'Student Name'  : s['name'].title(),
        'Adm No'        : s['adm_no'],
        'Overall %'     : float(s['total_pct']),
        'Risk Score'    : int(s['risk_score']),
        'Risk Level'    : risk_icon(s['risk_level']) + ' ' + s['risk_level'],
        'Worst Subject' : (s.get('worst_subject') or '')[:35],
        'Worst %'       : float(s.get('worst_pct') or 0),
    } for s in at_risk]

    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True,
        column_config={
            "Overall %"  : st.column_config.ProgressColumn(
                format="%.0f%%", min_value=0, max_value=100),
            "Risk Score" : st.column_config.ProgressColumn(
                format="%d", min_value=0, max_value=100),
            "Worst %"    : st.column_config.ProgressColumn(
                format="%.0f%%", min_value=0, max_value=100),
        })

    st.markdown("---")
    st.markdown("### 🔍 Student Detail Cards")
    for s in at_risk:
        lvl  = s['risk_level']
        icon = risk_icon(lvl)
        with st.expander(
            f"{icon}  {s['name'].title()}  |  Adm: {s['adm_no']}  |  "
            f"{s['total_pct']}%  |  Score: {s['risk_score']}/100"
        ):
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Attendance",  f"{s['total_pct']}%")
            m2.metric("Present",     s.get('total_present','—'))
            m3.metric("Absent",      s.get('total_absent','—'))
            m4.metric("Risk Score",  f"{s['risk_score']}/100")

            st.markdown("**📌 Reasons Flagged:**")
            for r in s.get('reasons', []):
                r = r.strip()
                if not r: continue
                if 'critical' in r.lower() or 'below 50' in r.lower():
                    st.error(f"🔴 {r}")
                elif 'below' in r.lower():
                    st.warning(f"🟡 {r}")
                else:
                    st.info(f"ℹ️ {r}")

            st.success(f"💡 {s.get('recommendation','Consult your coordinator.')}")


# ── FACULTY PAGE: COMMUNICATION ───────────────────────────────────────────────
def faculty_communication():
    st.markdown("## 📨 Communication Center")
    user = st.session_state.user

    messages   = st.session_state.get('fac_messages', [])
    report_ids = st.session_state.get('fac_report_ids', {})

    if not messages:
        st.info("No messages generated yet. Upload attendance first, "
                "then come here to send alerts.")
        return

    flevel = st.selectbox("Show messages for", ["All", "High Risk", "Warning"])
    msgs   = messages if flevel == "All" else [m for m in messages if m['risk_level'] == flevel]
    st.markdown(f"**{len(msgs)} student(s)** need alert messages.")

    for msg in msgs:
        icon = risk_icon(msg['risk_level'])
        with st.expander(
            f"{icon}  {msg['name'].title()}  |  "
            f"{msg['adm_no']}  |  {msg['total_pct']}%  |  "
            f"Score: {msg['risk_score']}"
        ):
            t1, t2 = st.tabs(["📧 Email", "💬 WhatsApp"])
            with t1:
                st.markdown(f"**Subject:** {msg['email_subject']}")
                st.text_area("Email Body", msg['email_body'],
                             height=250, key=f"fac_em_{msg['adm_no']}")
                if st.button("✅ Mark Email Sent",
                             key=f"fac_send_em_{msg['adm_no']}"):
                    rid = report_ids.get(msg['adm_no'])
                    if rid:
                        log_communication(rid, msg['adm_no'], msg['name'],
                                          'email', msg['email_body'],
                                          sent_by=user['id'])
                    st.success(f"Email logged for {msg['name'].title()}")

            with t2:
                st.text_area("WhatsApp Message", msg['whatsapp_msg'],
                             height=180, key=f"fac_wa_{msg['adm_no']}")
                if st.button("✅ Mark WhatsApp Sent",
                             key=f"fac_send_wa_{msg['adm_no']}"):
                    rid = report_ids.get(msg['adm_no'])
                    if rid:
                        log_communication(rid, msg['adm_no'], msg['name'],
                                          'whatsapp', msg['whatsapp_msg'],
                                          sent_by=user['id'])
                    st.success(f"WhatsApp logged for {msg['name'].title()}")

    st.markdown("---")
    st.markdown("### 📋 Communication Log")
    uid  = st.session_state.get('fac_upload_id')
    logs = get_communication_logs(uid) if uid else []
    if logs:
        log_df = pd.DataFrame(logs)[['student_name','adm_no','channel','status','sent_at']]
        log_df.columns = ['Student','Adm No','Channel','Status','Sent At']
        log_df['Sent At'] = log_df['Sent At'].str[:16]
        st.dataframe(log_df, use_container_width=True, hide_index=True)
    else:
        st.info("No messages sent yet.")


# ── FACULTY PAGE: STUDENT PERFORMANCE REPORT ─────────────────────────────────
def faculty_student_report():
    st.markdown("""
    <div style='background:linear-gradient(135deg,#2d6a4f,#52b788);
                border-radius:14px;padding:24px 30px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>📊 Individual Student Performance</h2>
      <p style='color:#b7e4c7;margin:6px 0 0'>
        View a student's detailed subject-wise attendance report
      </p>
    </div>
    """, unsafe_allow_html=True)

    user = st.session_state.user
    _, dept = get_scope()
    faculty_dept = dept or user.get('department', '')

    # Search bar
    col1, col2 = st.columns([3, 1])
    with col1:
        adm_search = st.text_input("Enter Admission Number or Student Name",
                                   placeholder="e.g. 25004401110001 or PATEL",
                                   key="fsr_search")
    with col2:
        st.markdown("<br>", unsafe_allow_html=True)
        search_btn = st.button("🔍 Search", type="primary", key="fsr_btn",
                               use_container_width=True)

    if not adm_search.strip():
        st.info("Enter an admission number or name to view the student's performance report.")
        return

    # Look up student — search by adm_no first, then name
    from database import get_all_students_scoped
    matches = get_all_students_scoped(
        department=faculty_dept,
        search=adm_search.strip()
    )

    if not matches:
        st.error("No student found with that admission number or name in your department.")
        return

    # If multiple matches, let faculty pick one
    if len(matches) > 1:
        opts = {f"{s['full_name'].title()} — {s['adm_no']} ({s['division']}/{s['semester']})": s
                for s in matches}
        sel_label = st.selectbox("Multiple students found — select one:", list(opts.keys()))
        student = opts[sel_label]
    else:
        student = matches[0]

    adm_no = student['adm_no']

    # Student info header
    st.markdown(f"""
    <div style='background:#e8f4fd;border-left:5px solid #1d3557;border-radius:10px;
                padding:16px 20px;margin:12px 0'>
      <b style='font-size:1.1rem;color:#1d3557'>{student['full_name'].title()}</b>
      &nbsp;&nbsp;|&nbsp;&nbsp;
      <span style='color:#555'>Adm: <b>{adm_no}</b></span>
      &nbsp;&nbsp;|&nbsp;&nbsp;
      <span style='color:#555'>{student.get('department','')} /
        Div {student.get('division','')} / {student.get('semester','')}</span>
    </div>
    """, unsafe_allow_html=True)

    # Fetch subject performance
    sub_data = get_subject_performance_student(adm_no)
    if not sub_data:
        st.warning("No attendance data available for this student yet. "
                   "Upload attendance to see their performance.")
        return

    # Show latest per subject
    seen_sub = {}
    for sd in sub_data:
        sn = sd['subject_name']
        if sn not in seen_sub:
            seen_sub[sn] = sd

    # Overall metrics from risk report
    from database import get_student_weekly_trend
    trend = get_student_weekly_trend(adm_no)
    overall_pct = trend[-1]['total_pct'] if trend else None

    if overall_pct is not None:
        pct_color = "#2d6a4f" if overall_pct >= 75 else ("#e85d04" if overall_pct >= 60 else "#c1121f")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Overall Attendance", f"{overall_pct}%")
        c2.metric("Subjects Tracked",   len(seen_sub))
        c3.metric("Below 75% Subjects", sum(1 for v in seen_sub.values() if v['pct'] < 75))
        c4.metric("Critical (<50%)",    sum(1 for v in seen_sub.values() if v['pct'] < 50))

        # Attendance gauge
        st.markdown(f"""
        <div style='margin:16px 0 6px;font-size:0.85rem;color:#888'>Overall Attendance Progress</div>
        <div style='background:#eee;border-radius:8px;height:24px;position:relative'>
          <div style='background:{pct_color};width:{min(overall_pct,100)}%;height:24px;
                      border-radius:8px;display:flex;align-items:center;
                      padding-left:10px;color:white;font-weight:700;font-size:0.9rem'>
            {overall_pct}%
          </div>
          <div style='position:absolute;left:75%;top:-6px;border-left:2px dashed #2d6a4f;height:36px'></div>
          <span style='position:absolute;left:76%;top:-18px;font-size:0.7rem;color:#2d6a4f'>
            75% required
          </span>
        </div>
        """, unsafe_allow_html=True)
        st.markdown("<br>", unsafe_allow_html=True)

    st.markdown("### 📚 Subject-wise Attendance Breakdown")

    sub_rows = sorted(seen_sub.items(), key=lambda x: x[1]['pct'])
    for subj_name, sd in sub_rows:
        spct   = sd['pct']
        scolor = "#c1121f" if spct < 50 else ("#e85d04" if spct < 75 else "#2d6a4f")
        sbg    = "#fff0f0" if spct < 50 else ("#fff3e0" if spct < 75 else "#f0fff4")
        slabel = "🔴 CRITICAL" if spct < 50 else ("🟠 LOW" if spct < 75 else "🟢 OK")

        st.markdown(f"""
        <div style='background:{sbg};border-left:4px solid {scolor};
                    border-radius:8px;padding:12px 16px;margin-bottom:8px'>
          <div style='display:flex;justify-content:space-between;align-items:center'>
            <span style='font-weight:700;color:#1d3557'>{subj_name[:50]}</span>
            <span style='color:{scolor};font-weight:800'>{spct}% {slabel}</span>
          </div>
          <div style='color:#666;font-size:0.85rem;margin:4px 0 6px'>
            Present: <b>{sd['present']}</b> &nbsp;|&nbsp; Absent: <b style='color:{scolor}'>{sd['absent']}</b>
          </div>
          <div style='background:#e0e0e0;border-radius:6px;height:12px'>
            <div style='background:{scolor};width:{min(spct,100)}%;height:12px;border-radius:6px'></div>
          </div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("---")

    # Excel download
    sub_df = pd.DataFrame([{
        'Subject'   : k,
        'Present'   : v['present'],
        'Absent'    : v['absent'],
        'Attendance %': float(v['pct']),
        'Status'    : '🔴 Critical' if v['pct']<50 else ('🟠 Low' if v['pct']<75 else '🟢 OK'),
    } for k, v in sorted(seen_sub.items(), key=lambda x: x[1]['pct'])])

    import io as _io
    buf = _io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        # Cover sheet
        cover_df = pd.DataFrame([
            {'Field': 'University',     'Value': 'LJ University'},
            {'Field': 'Department',     'Value': student.get('department','')},
            {'Field': 'Division',       'Value': student.get('division','')},
            {'Field': 'Semester',       'Value': student.get('semester','')},
            {'Field': 'Student Name',   'Value': student['full_name'].title()},
            {'Field': 'Admission No.',  'Value': adm_no},
            {'Field': 'Overall Att. %', 'Value': f"{overall_pct}%" if overall_pct else 'N/A'},
            {'Field': 'Report Type',    'Value': 'Individual Student Performance Report'},
            {'Field': 'Generated On',   'Value': datetime.now().strftime('%d %B %Y %H:%M')},
            {'Field': 'Generated By',   'Value': user['full_name']},
        ])
        cover_df.to_excel(writer, sheet_name='Report Info', index=False)
        sub_df.to_excel(writer, sheet_name='Subject Attendance', index=False)
    buf.seek(0)

    st.download_button(
        "📥 Download Student Report (Excel)",
        data      = buf.getvalue(),
        file_name = f"student_report_{adm_no}.xlsx",
        mime      = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )


# ── FACULTY PAGE: WHATSAPP ALERTS ────────────────────────────────────────────
def faculty_whatsapp_alerts(assignments):
    """Faculty-scoped WhatsApp alerts — only for their department."""
    import urllib.parse
    st.markdown("## 📱 WhatsApp Attendance Alerts")
    user = st.session_state.user
    _, dept = get_scope()
    faculty_dept = dept or user.get('department', '')

    st.markdown(f"""
    <div style='background:linear-gradient(135deg,#25D366,#128C7E);
                border-radius:12px;padding:16px 22px;margin-bottom:18px;color:white'>
      <b>📱 WhatsApp Alerts — {faculty_dept}</b><br>
      <small>Send attendance alerts directly to students and parents via WhatsApp.</small>
    </div>
    """, unsafe_allow_html=True)

    # Filters from faculty assignments
    div_opts   = list(set(a['division'] for a in assignments)) if assignments else []
    sem_opts   = list(set(str(a['semester']) for a in assignments)) if assignments else []

    fc1, fc2, fc3 = st.columns(3)
    with fc1:
        sel_div = st.selectbox("Division", ["All"] + sorted(div_opts), key="fwa_div")
        filter_div = None if sel_div == "All" else sel_div
    with fc2:
        sel_sem = st.selectbox("Semester", ["All"] + sorted(sem_opts), key="fwa_sem")
        filter_sem = None if sel_sem == "All" else sel_sem
    with fc3:
        risk_f = st.selectbox("Show", ["All Students","High Risk Only",
                                        "Below 75%","Below 50%"], key="fwa_risk")

    students = get_students_with_contacts(
        department=faculty_dept,
        division=filter_div,
        semester=filter_sem
    )

    if risk_f == "High Risk Only":
        students = [s for s in students if s.get('risk_level') == 'High Risk']
    elif risk_f == "Below 75%":
        students = [s for s in students if (s.get('total_pct') or 100) < 75]
    elif risk_f == "Below 50%":
        students = [s for s in students if (s.get('total_pct') or 100) < 50]

    if not students:
        st.info("No students found. Make sure attendance has been uploaded and "
                "student contacts are set (via Admin → WhatsApp Alerts → Manage Contacts).")
        return

    st.markdown(f"**{len(students)} students** | "
                "Click 📱 to open WhatsApp directly.")

    _default = (
        "Dear Parent/Guardian,\n\n"
        "Attendance Alert — LJ University\n\n"
        "Student: {name} ({adm_no})\n"
        "Dept: {dept} | Div: {div} | Sem: {sem}\n\n"
        "Attendance: {pct}% — {level}\n"
        "Weak Subject: {worst_sub}\n"
        "Advice: {recommendation}\n\n"
        "— LJ University Faculty"
    )
    msg_template = st.session_state.get("fwa_template", _default)
    with st.expander("✏️ Customise Message"):
        msg_template = st.text_area("Template", value=_default,
                                    height=200, key="fwa_template")
    msg_template = st.session_state.get("fwa_template", _default)

    st.markdown("---")
    for s in students:
        pct       = s.get('total_pct') or 0
        level     = s.get('risk_level') or 'Unknown'
        phone     = (s.get('phone_number') or '').strip()
        parent    = (s.get('parent_phone') or '').strip()
        rec       = s.get('recommendation') or 'Maintain attendance above 75%.'
        worst_sub = s.get('worst_subject') or 'N/A'

        wa_msg = msg_template.format(
            name=s.get('full_name','').title(),
            adm_no=s.get('adm_no',''),
            dept=s.get('department',''),
            div=s.get('division',''),
            sem=s.get('semester',''),
            pct=f"{pct:.1f}",
            level=level,
            worst_sub=worst_sub,
            worst_pct='—',
            recommendation=rec,
        )
        wa_enc = urllib.parse.quote(wa_msg)

        bg   = risk_bg(level)
        col  = risk_color(level)
        icon = risk_icon(level)

        st.markdown(f"""
        <div style='background:{bg};border-left:5px solid {col};
                    border-radius:9px;padding:12px 16px;margin-bottom:8px'>
          <b style='color:{col}'>{icon} {s.get('full_name','').title()}</b>
          &nbsp; <small style='color:#555'>{s.get('adm_no','')} | Div {s.get('division','')} | Sem {s.get('semester','')}</small>
          &nbsp;&nbsp; <b style='color:{col}'>{pct:.1f}%</b>
        </div>
        """, unsafe_allow_html=True)

        b1, b2, b3 = st.columns([3, 2, 2])
        with b1:
            st.caption(f"📱 {phone or 'no phone'} | 👨‍👩‍👧 {parent or 'no parent'}")
        with b2:
            if phone:
                clean = phone.replace('+','').replace(' ','').replace('-','')
                st.markdown(
                    f"<a href='https://wa.me/{clean}?text={wa_enc}' target='_blank'>"
                    f"<button style='background:#25D366;color:white;border:none;"
                    f"border-radius:6px;padding:5px 14px;cursor:pointer;"
                    f"font-size:0.82rem'>📱 Student</button></a>",
                    unsafe_allow_html=True
                )
        with b3:
            if parent:
                cleanp = parent.replace('+','').replace(' ','').replace('-','')
                st.markdown(
                    f"<a href='https://wa.me/{cleanp}?text={wa_enc}' target='_blank'>"
                    f"<button style='background:#128C7E;color:white;border:none;"
                    f"border-radius:6px;padding:5px 14px;cursor:pointer;"
                    f"font-size:0.82rem'>👨‍👩‍👧 Parent</button></a>",
                    unsafe_allow_html=True
                )
        if st.button("✅ Log Sent", key=f"fwa_log_{s['adm_no']}"):
            log_whatsapp_sent(s['adm_no'], s.get('full_name',''),
                              phone or parent, wa_msg, sent_by=user['id'])
            st.success("Logged!")


# =============================================================================
# ── FACULTY PAGE: BLACKLIST / DEFAULTERS ──────────────────────────────────────
# =============================================================================
def faculty_defaulters(assignments):
    import urllib.parse, io as _io
    user        = st.session_state.user
    faculty_dept = st.session_state.get('scope_dept') or user.get('department', '')

    # Get threshold for this dept
    threshold    = get_dept_threshold(faculty_dept or 'ALL')
    CRITICAL_PCT = threshold['critical_pct']
    BLACKLIST_PCT = threshold['blacklist_pct']
    WARNING_PCT  = threshold['warning_pct']

    st.markdown(f"""
    <div style='background:linear-gradient(135deg,#6a0572,#c0392b);
                border-radius:14px;padding:22px 30px;margin-bottom:20px'>
      <h3 style='color:white;margin:0'>🚫 Blacklist & Defaulter Report</h3>
      <div style='color:#ffcdd2;font-size:0.84rem;margin-top:4px'>
        {faculty_dept} &nbsp;|&nbsp;
        Blacklist: &lt;{BLACKLIST_PCT}% &nbsp;|&nbsp;
        Critical: &lt;{CRITICAL_PCT}%
      </div>
    </div>
    """, unsafe_allow_html=True)

    # Filter row
    fc1, fc2, fc3 = st.columns(3)
    cat_filter = fc1.selectbox("Category", [
        "All", "Critical Defaulter", "High Risk", "Warning Zone"
    ], key="fac_bl_cat")

    # Get subjects this faculty teaches (for division filter)
    fac_divs = sorted(set(a['division'] for a in assignments)) if assignments else []
    div_sel  = fc2.selectbox("Division", ["All"] + fac_divs, key="fac_bl_div")
    search   = fc3.text_input("Search Name / Adm#", key="fac_bl_search")

    div_val = None if div_sel == "All" else div_sel

    # Pull defaulters for faculty's dept
    students = get_defaulters_list(
        department    = faculty_dept,
        division      = div_val,
        critical_pct  = CRITICAL_PCT,
        blacklist_pct = BLACKLIST_PCT,
        warning_pct   = WARNING_PCT,
    )

    # Filter to only defaulters (not Safe) — faculty sees warning and above
    students = [s for s in students if s['bl_category'] != 'Safe']

    if cat_filter != "All":
        students = [s for s in students if s['bl_category'] == cat_filter]
    if search:
        q = search.lower()
        students = [s for s in students
                    if q in s['student_name'].lower() or q in s['adm_no'].lower()]
    students = sorted(students, key=lambda x: x['total_pct'])

    # KPI strip
    total_s    = len(students)
    crit_s     = sum(1 for s in students if s['bl_category'] == 'Critical Defaulter')
    hr_s       = sum(1 for s in students if s['bl_category'] == 'High Risk')
    warn_s     = sum(1 for s in students if s['bl_category'] == 'Warning Zone')

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Defaulters",  total_s)
    m2.metric("🔴 Critical",        crit_s)
    m3.metric("🟠 High Risk",       hr_s)
    m4.metric("🟡 Warning Zone",    warn_s)

    st.markdown("---")

    if not students:
        st.success("✅ No defaulters found for current filters!")
        return

    # Checkbox table
    import pandas as pd
    rows = [{
        "Select"     : False,
        "Adm No"     : s['adm_no'],
        "Name"       : s['student_name'],
        "Division"   : s['division'],
        "Semester"   : s['semester'],
        "Overall %"  : round(s['total_pct'], 1),
        "Category"   : s['bl_category'],
        "Worst Subj" : s.get('worst_subject','') or '—',
        "Phone"      : s['phone_number'] or '—',
    } for s in students]

    df_fac = pd.DataFrame(rows)
    edited = st.data_editor(
        df_fac,
        column_config={
            "Select"   : st.column_config.CheckboxColumn("✅", width="small"),
            "Overall %": st.column_config.NumberColumn(format="%.1f %%"),
        },
        hide_index=True,
        use_container_width=True,
        key="fac_bl_editor"
    )
    selected = edited[edited["Select"] == True]

    if len(selected) > 0:
        st.markdown(f"**{len(selected)} selected — Send WhatsApp Alert:**")
        wa_tpl = st.text_area(
            "Message Template",
            value=("⚠️ ATTENDANCE ALERT\n\n"
                   "Dear {name},\n"
                   "Your attendance: *{pct}%* — Status: *{category}*\n"
                   "Minimum required is 75%. Please improve attendance.\n"
                   "— {dept} Faculty, LJ University"),
            height=120, key="fac_bl_wa_tpl"
        )
        for _, row in selected.iterrows():
            phone = row['Phone'].replace(" ","").replace("-","")
            msg   = wa_tpl.format(
                name=row['Name'], pct=row['Overall %'],
                category=row['Category'], dept=faculty_dept
            )
            enc = urllib.parse.quote(msg)
            if phone and phone != "—":
                st.markdown(
                    f"[📱 WhatsApp {row['Name'][:22]}](https://wa.me/{phone}?text={enc})"
                )
            else:
                st.caption(f"⚠️ {row['Name'][:28]} — no phone on record")

    st.markdown("---")
    if st.button("📥 Export Defaulter Report (Excel)", key="fac_bl_export"):
        buf = _io.BytesIO()
        df_fac.drop(columns=['Select']).to_excel(
            buf, index=False, engine='openpyxl', sheet_name="Defaulters"
        )
        st.download_button(
            "⬇️ Download",
            buf.getvalue(),
            file_name=f"defaulters_{faculty_dept}_{datetime.now():%Y%m%d}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="fac_bl_dl"
        )


# ── FACULTY PORTAL ROUTER ─────────────────────────────────────────────────────
def faculty_portal():
    page, assignments = faculty_sidebar()

    if   "Dashboard"          in page: faculty_dashboard(assignments)
    elif "My Subjects"        in page: faculty_my_subjects(assignments)
    elif "Upload"             in page: faculty_upload(assignments)
    elif "At-Risk"            in page: faculty_at_risk(assignments)
    elif "Low Attendance"     in page: faculty_low_attendance_report(assignments)
    elif "Student Performance"in page: faculty_student_report()
    elif "Blacklist"          in page: faculty_defaulters(assignments)
    elif "WhatsApp"           in page: faculty_whatsapp_alerts(assignments)
    elif "Communication"      in page: faculty_communication()


# =============================================================================
# ══════════════════════════════════════════════════════════════════════════════
# ADMIN PORTAL
# ══════════════════════════════════════════════════════════════════════════════
# =============================================================================

def admin_sidebar():
    user     = st.session_state.user
    is_super = (user.get('username') == 'admin')

    with st.sidebar:
        # ── User info ─────────────────────────────────────────────────────
        role_label = "Super Admin" if is_super else user['role'].title()
        dept_label = "All Departments" if is_super else user.get('department','')
        st.markdown(f"""
        <div style='text-align:center;padding:10px 0 14px'>
          <div style='font-size:2rem'>{"🔑" if is_super else "👨‍💼"}</div>
          <div style='font-weight:700;font-size:1rem'>{user['full_name']}</div>
          <div style='font-size:0.8rem;opacity:0.8'>{role_label}</div>
          <div style='font-size:0.75rem;opacity:0.65;margin-top:2px'>{dept_label}</div>
        </div>
        """, unsafe_allow_html=True)

        # ── Global Scope Selector ─────────────────────────────────────────
        st.markdown("---")
        st.markdown("<div style='font-size:0.78rem;color:#a8dadc;font-weight:600;"
                    "letter-spacing:1px'>📍 CURRENT VIEW SCOPE</div>",
                    unsafe_allow_html=True)

        if is_super:
            # Super admin: can pick any dept, div, sem
            dept_choices = ["All Departments"] + all_dept_names()
            cur_dept = st.session_state.get('scope_dept')
            try:
                dept_idx = dept_choices.index(cur_dept) if cur_dept else 0
            except ValueError:
                dept_idx = 0
            sel_scope_dept = st.selectbox("🏛️ Department", dept_choices,
                                           index=dept_idx, key="sb_scope_dept")
            scope_dept = None if sel_scope_dept == "All Departments" else sel_scope_dept
            st.session_state.scope_dept = scope_dept
        else:
            # Dept admin: locked to own department
            scope_dept = user.get('department', '')
            st.session_state.scope_dept = scope_dept
            st.markdown(f"<div style='background:#2a4a6b;border-radius:6px;"
                        f"padding:6px 10px;font-size:0.82rem;color:#a8dadc'>"
                        f"🏛️ {scope_dept}</div>", unsafe_allow_html=True)

        # Division filter (based on selected dept)
        if scope_dept:
            _sb_divs  = dept_divisions(scope_dept)
            div_opts  = ["All Divisions"] + _sb_divs
            cur_div   = st.session_state.get('scope_div')
            try:
                div_idx = div_opts.index(cur_div) if cur_div else 0
            except ValueError:
                div_idx = 0
            sel_scope_div = st.selectbox("🔤 Division", div_opts,
                                          index=div_idx, key="sb_scope_div")
            scope_div = None if sel_scope_div == "All Divisions" else sel_scope_div
        else:
            sel_scope_div = st.selectbox("🔤 Division", ["All Divisions"],
                                          key="sb_scope_div")
            scope_div = None
        st.session_state.scope_div = scope_div

        # Semester filter
        if scope_dept:
            _sb_sems  = dept_semesters(scope_dept)
            sem_opts  = ["All Semesters"] + [f"Sem {s}" for s in _sb_sems]
            cur_sem   = st.session_state.get('scope_sem')
            try:
                sem_idx = sem_opts.index(cur_sem) if cur_sem else 0
            except ValueError:
                sem_idx = 0
            sel_scope_sem = st.selectbox("📅 Semester", sem_opts,
                                          index=sem_idx, key="sb_scope_sem")
            scope_sem = None if sel_scope_sem == "All Semesters" else sel_scope_sem
        else:
            sel_scope_sem = st.selectbox("📅 Semester", ["All Semesters"],
                                          key="sb_scope_sem")
            scope_sem = None
        st.session_state.scope_sem = scope_sem

        # ── Navigation ────────────────────────────────────────────────────
        st.markdown("---")
        pages = [
            "📊  Dashboard",
            "🏫  Master Data",
            "📤  Upload & Analyze",
            "🧾  All Students",
            "⚠️   At-Risk Report",
            "🚫  Blacklist Engine",
            "📊  Division Summary",
            "🗓️   Date Range Report",
            "📅  Weekly Report",
            "📋  End-Sem Report",
            "📋  Generate Report",
            "📱  WhatsApp Alerts",
            "📨  Communication",
            "📁  Upload History",
        ]
        if user['role'] == 'admin':
            pages.append("👥  User Management")

        page = st.radio("Navigation", pages, label_visibility="collapsed")
        st.markdown("---")
        if st.button("🚪 Logout", use_container_width=True):
            _logout()

    return page, scope_dept, scope_div, scope_sem


# ── ADMIN PAGE: DASHBOARD ─────────────────────────────────────────────────────
def admin_dashboard():
    is_super, dept = get_scope()
    active_dept = st.session_state.get('scope_dept') or (None if is_super else dept)
    title_dept  = active_dept if active_dept else "All Departments"
    user        = st.session_state.user

    # ── Hero Header ──────────────────────────────────────────────────────────
    st.markdown(f"""
    <div style='background:linear-gradient(135deg,#1d3557 0%,#457b9d 100%);
                border-radius:16px;padding:28px 36px;margin-bottom:24px'>
      <div style='display:flex;justify-content:space-between;align-items:flex-start'>
        <div>
          <div style='font-size:0.75rem;color:#a8dadc;letter-spacing:2px;
                      font-weight:600;margin-bottom:6px'>LJ UNIVERSITY</div>
          <h1 style='color:white;margin:0;font-size:1.8rem;font-weight:800;
                     letter-spacing:-0.5px'>Attendance Early Warning System</h1>
          <div style='color:#a8dadc;margin-top:8px;font-size:0.92rem;display:flex;gap:16px'>
            <span>🏛️ {title_dept}</span>
            <span>👤 {user['full_name']}</span>
            <span>📅 {datetime.now().strftime('%d %b %Y, %I:%M %p')}</span>
          </div>
        </div>
        <div style='text-align:right'>
          <div style='background:rgba(255,255,255,0.15);border-radius:10px;
                      padding:10px 16px;color:white;font-size:0.82rem;line-height:1.6'>
            {"🔑 Super Admin" if is_super else "👨‍💼 Dept Admin"}<br>
            <span style='opacity:0.75'>All data is real-time</span>
          </div>
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    stats = get_dashboard_stats(active_dept)

    # ── KPI Strip ─────────────────────────────────────────────────────────────
    kpis = [
        ("👨‍🎓", "Students",    stats['total_students'], "#1d3557", "#e8f4fd"),
        ("👨‍🏫", "Faculty",     stats['total_faculty'],  "#2d6a4f", "#f0fff4"),
        ("📤",  "Uploads",     stats['total_uploads'],  "#457b9d", "#f0f7ff"),
        ("🔴",  "High Risk",   stats['high_risk'],      "#d00000", "#fff0f0"),
        ("🟡",  "Warning",     stats['warning'],        "#856404", "#fff8e1"),
        ("🚨",  "Below 50%",   stats['below_50'],       "#c9184a", "#ffe0e9"),
        ("📨",  "Alerts Sent", stats.get('total_comms',0), "#5a189a","#f3e8ff"),
    ]
    kpi_cols = st.columns(7)
    for col, (icon, label, val, color, bg) in zip(kpi_cols, kpis):
        col.markdown(f"""
        <div style='background:{bg};border-radius:12px;padding:14px 10px;
                    text-align:center;border-top:3px solid {color}'>
          <div style='font-size:1.6rem'>{icon}</div>
          <div style='font-size:1.5rem;font-weight:800;color:{color};
                      line-height:1.1;margin:4px 0'>{val}</div>
          <div style='font-size:0.72rem;color:#555;font-weight:600;
                      letter-spacing:0.5px'>{label.upper()}</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # ── Super-admin: Department Cards ─────────────────────────────────────────
    if is_super and active_dept is None:
        _all_dn = get_all_departments_with_stats() or ["MCA","MSc IT","BCA"]
        st.markdown("### 🏛️ Department-wise Overview")
        n    = len(_all_dn)
        cols = st.columns(min(n, 4))
        for i, dn in enumerate(_all_dn):
            ds       = get_dept_summary(dn)
            tot      = max(ds['total_students'], 1)
            risk_pct = round((ds['high_risk'] + ds['warning']) / tot * 100)
            clr      = "#d00000" if risk_pct>30 else "#f48c06" if risk_pct>15 else "#2d6a4f"
            bg       = "#fff0f0" if risk_pct>30 else "#fff8e1" if risk_pct>15 else "#f0fff4"
            with cols[i % 4]:
                st.markdown(f"""
                <div style='background:white;border-radius:14px;padding:18px 20px;
                            box-shadow:0 2px 12px rgba(0,0,0,0.08);margin-bottom:12px;
                            border-top:4px solid {clr}'>
                  <div style='font-size:1rem;font-weight:800;color:#1d3557'>{dn}</div>
                  <div style='display:grid;grid-template-columns:1fr 1fr;
                              gap:8px;margin-top:12px'>
                    <div style='background:#f8f9fa;border-radius:8px;padding:8px;text-align:center'>
                      <div style='font-size:1.3rem;font-weight:800;color:#1d3557'>
                        {ds['total_students']}</div>
                      <div style='font-size:0.7rem;color:#777'>Students</div>
                    </div>
                    <div style='background:#f8f9fa;border-radius:8px;padding:8px;text-align:center'>
                      <div style='font-size:1.3rem;font-weight:800;color:#2d6a4f'>
                        {ds['faculty_count']}</div>
                      <div style='font-size:0.7rem;color:#777'>Faculty</div>
                    </div>
                    <div style='background:{bg};border-radius:8px;padding:8px;text-align:center'>
                      <div style='font-size:1.3rem;font-weight:800;color:{clr}'>
                        {ds['high_risk']}</div>
                      <div style='font-size:0.7rem;color:#777'>High Risk</div>
                    </div>
                    <div style='background:#fff8e1;border-radius:8px;padding:8px;text-align:center'>
                      <div style='font-size:1.3rem;font-weight:800;color:#856404'>
                        {ds['warning']}</div>
                      <div style='font-size:0.7rem;color:#777'>Warning</div>
                    </div>
                  </div>
                  <div style='margin-top:10px;background:#eee;border-radius:6px;height:6px'>
                    <div style='background:{clr};width:{min(risk_pct,100)}%;
                                height:6px;border-radius:6px'></div>
                  </div>
                  <div style='font-size:0.73rem;color:{clr};margin-top:4px;
                              font-weight:600'>{risk_pct}% at-risk rate</div>
                </div>
                """, unsafe_allow_html=True)
        st.markdown("<br>", unsafe_allow_html=True)

    # ── Main 3-column layout ──────────────────────────────────────────────────
    col_a, col_b, col_c = st.columns([5, 4, 4])

    # ── Column A: Recent Uploads ───────────────────────────────────────────
    with col_a:
        st.markdown("""
        <div style='font-size:0.75rem;font-weight:700;color:#457b9d;
                    letter-spacing:1.5px;margin-bottom:10px'>📁 RECENT UPLOADS</div>
        """, unsafe_allow_html=True)
        recent = stats.get('recent_uploads', [])
        if recent:
            for u in recent:
                period = (f"{u.get('period_start','')[:10]} → {u.get('period_end','')[:10]}"
                          if u.get('period_start') else u.get('uploaded_at','')[:10])
                sem_str = u.get('semester','')
                dept_str = u.get('department','')
                div_str  = u.get('division','')
                by_str   = (u.get('uploader_name') or '—')[:18]
                n_stu    = u.get('total_students', 0)
                st.markdown(f"""
                <div style='background:white;border-radius:10px;padding:12px 16px;
                            margin-bottom:8px;box-shadow:0 1px 6px rgba(0,0,0,0.07);
                            border-left:4px solid #457b9d'>
                  <div style='display:flex;justify-content:space-between;align-items:center'>
                    <div>
                      <span style='font-weight:700;color:#1d3557;font-size:0.9rem'>
                        {dept_str}</span>
                      <span style='background:#e8f4fd;color:#457b9d;border-radius:20px;
                                   padding:2px 8px;font-size:0.72rem;margin-left:6px'>
                        Div {div_str} · {sem_str}</span>
                    </div>
                    <span style='background:#f0fff4;color:#2d6a4f;border-radius:20px;
                                 padding:2px 10px;font-size:0.78rem;font-weight:700'>
                      👨‍🎓 {n_stu}</span>
                  </div>
                  <div style='font-size:0.76rem;color:#888;margin-top:6px'>
                    📅 {period} &nbsp;·&nbsp; 👤 {by_str}
                  </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.markdown("""
            <div style='background:#f8f9fa;border-radius:10px;padding:24px;text-align:center;color:#aaa'>
              No uploads yet.<br>Go to Upload & Analyze to begin.
            </div>""", unsafe_allow_html=True)

    # ── Column B: Division At-Risk ─────────────────────────────────────────
    with col_b:
        st.markdown("""
        <div style='font-size:0.75rem;font-weight:700;color:#856404;
                    letter-spacing:1.5px;margin-bottom:10px'>⚠️ DIVISION AT-RISK</div>
        """, unsafe_allow_html=True)
        div_risk = stats.get('division_risk', [])
        if div_risk:
            for d in div_risk:
                avg  = round(float(d['avg_pct']), 1)
                cnt  = d['at_risk_count']
                clr  = "#d00000" if avg<60 else "#f48c06" if avg<75 else "#2d6a4f"
                bg   = "#fff0f0" if avg<60 else "#fff8e1" if avg<75 else "#f0fff4"
                bar_w = min(avg, 100)
                dept_d = d.get('department', title_dept)
                st.markdown(f"""
                <div style='background:{bg};border-radius:10px;padding:12px 14px;
                            margin-bottom:8px;border-left:4px solid {clr}'>
                  <div style='display:flex;justify-content:space-between;align-items:center'>
                    <div>
                      <span style='font-weight:700;color:#1d3557;font-size:0.88rem'>
                        Div {d['division']}</span>
                      <span style='font-size:0.75rem;color:#777;margin-left:6px'>
                        {d.get('semester','')} · {dept_d}</span>
                    </div>
                    <span style='font-size:1rem;font-weight:800;color:{clr}'>{avg}%</span>
                  </div>
                  <div style='background:rgba(0,0,0,0.08);border-radius:4px;
                              height:6px;margin:8px 0 4px'>
                    <div style='background:{clr};width:{bar_w}%;height:6px;border-radius:4px'></div>
                  </div>
                  <div style='font-size:0.73rem;color:{clr};font-weight:600'>
                    ⚠️ {cnt} students at risk</div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.markdown("""
            <div style='background:#f8f9fa;border-radius:10px;padding:24px;
                        text-align:center;color:#aaa'>
              Upload attendance to see division analysis.
            </div>""", unsafe_allow_html=True)

    # ── Column C: Problem Subjects + Critical Students ─────────────────────
    with col_c:
        st.markdown("""
        <div style='font-size:0.75rem;font-weight:700;color:#d00000;
                    letter-spacing:1.5px;margin-bottom:10px'>📚 WEAK SUBJECTS</div>
        """, unsafe_allow_html=True)
        prob_subs = stats.get('problem_subjects', [])
        if prob_subs:
            for ps in prob_subs[:4]:
                pct   = round(float(ps['avg_pct']), 1)
                clr   = "#d00000" if pct<60 else "#f48c06" if pct<75 else "#2d6a4f"
                st.markdown(f"""
                <div style='background:white;border-radius:10px;padding:10px 14px;
                            margin-bottom:7px;box-shadow:0 1px 5px rgba(0,0,0,0.07)'>
                  <div style='display:flex;justify-content:space-between;align-items:center'>
                    <span style='font-size:0.82rem;font-weight:700;color:#1d3557;
                                 flex:1;margin-right:8px'>{ps['subject_name'][:32]}</span>
                    <span style='font-weight:800;color:{clr};font-size:0.95rem;
                                 white-space:nowrap'>{pct}%</span>
                  </div>
                  <div style='background:#eee;border-radius:4px;height:5px;margin:6px 0 3px'>
                    <div style='background:{clr};width:{min(pct,100)}%;
                                height:5px;border-radius:4px'></div>
                  </div>
                  <div style='font-size:0.7rem;color:#888'>
                    {ps['below_75']}/{ps['students']} students below 75%</div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.markdown("<div style='color:#aaa;font-size:0.85rem'>No data yet.</div>",
                        unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("""
        <div style='font-size:0.75rem;font-weight:700;color:#c9184a;
                    letter-spacing:1.5px;margin-bottom:10px'>🚨 CRITICAL (BELOW 50%)</div>
        """, unsafe_allow_html=True)
        critical = get_at_risk_scoped(department=active_dept, max_pct=50)
        if critical:
            for s in critical[:4]:
                pct = s['total_pct']
                nm  = (s.get('student_name') or s.get('full_name') or '').title()[:22]
                st.markdown(f"""
                <div style='background:#fff0f0;border-radius:9px;padding:9px 13px;
                            margin-bottom:6px;display:flex;justify-content:space-between;
                            align-items:center;border-left:3px solid #d00000'>
                  <div>
                    <div style='font-weight:700;color:#1d3557;font-size:0.82rem'>{nm}</div>
                    <div style='font-size:0.7rem;color:#999;margin-top:1px'>
                      {s.get('adm_no','')} · Div {s.get('division','')}
                    </div>
                  </div>
                  <div style='background:#d00000;color:white;border-radius:8px;
                              padding:3px 10px;font-weight:800;font-size:0.9rem'>
                    {pct}%</div>
                </div>
                """, unsafe_allow_html=True)
            if len(critical) > 4:
                st.caption(f"+ {len(critical)-4} more → see ⚠️ At-Risk Report")
        else:
            st.markdown("""
            <div style='background:#f0fff4;border-radius:9px;padding:14px;
                        text-align:center;color:#2d6a4f;font-weight:600;font-size:0.85rem'>
              🎉 No students below 50%
            </div>""", unsafe_allow_html=True)


# ── ADMIN PAGE: UPLOAD & ANALYZE ──────────────────────────────────────────────
def admin_upload():
    st.markdown("## 📤 Upload & Analyze Attendance")

    tab_std, tab_ljk = st.tabs([
        "📊 Standard Format",
        "📋 LJK Multi-Division Format",
    ])

    # =========================================================================
    # TAB 1 — STANDARD FORMAT (existing pipeline)
    # =========================================================================
    with tab_std:
        st.markdown("#### Step 1 — Class Details")
        c1,c2,c3,c4 = st.columns(4)
        with c1:
            dept = st.selectbox("Department", all_dept_names(), key="upload_dept")
        with c2:
            _sems = dept_semesters(dept)
            _sem_labels = [f"Sem {s}" for s in _sems] if _sems else ["Sem 1"]
            sem = st.selectbox("Semester", _sem_labels, key="upload_sem")
        with c3:
            _divs = dept_divisions(dept)
            div = st.selectbox("Division", _divs if _divs else ["A"], key="upload_div")
        with c4:
            cycle = st.selectbox("Academic Cycle",
                                 ["Odd 2025","Even 2025","Odd 2026","Even 2026"],
                                 key="upload_cycle")

        st.markdown("#### Step 2 — Attendance Period")
        p1, p2, p3 = st.columns(3)
        with p1:
            period_start = st.date_input("Attendance Period: From",
                                         help="Start date of this attendance record",
                                         key="std_pstart")
        with p2:
            period_end   = st.date_input("Attendance Period: To",
                                         help="End date of this attendance record",
                                         key="std_pend")
        with p3:
            week_label   = st.text_input("Period Label",
                                         placeholder="e.g. Week 3 / August 2025 / Mid-Sem",
                                         help="Short label for this upload (shown in reports)",
                                         key="std_wlabel")

        st.markdown("#### Step 3 — Upload File")
        uploaded = st.file_uploader(
            "Choose attendance Excel file (.xlsx)",
            type=["xlsx"],
            help="Upload the attendance summary report from your existing system.",
            key="std_uploader"
        )

        if not uploaded:
            st.info("ℹ️ Upload your Excel attendance file to begin analysis.")
            st.markdown("**Expected format:** Row 3 = subject names, Row 5 onwards = student data.")
        else:
            if st.button("🚀 Run Analysis", type="primary",
                         use_container_width=True, key="std_run"):
                temp_path = f"temp_{uploaded.name}"
                with open(temp_path, "wb") as f:
                    f.write(uploaded.getbuffer())

                try:
                    with st.spinner("🔄 Step 1/5 — Reading file..."):
                        subjects, raw = parse_attendance_file(temp_path)

                    with st.spinner("🔄 Step 2/5 — Validating data..."):
                        valid, issues = validate_students(raw)

                    with st.spinner("🔄 Step 3/5 — Calculating risk scores..."):
                        analyzed = analyze_all_students(valid)
                        stats    = compute_division_stats(analyzed, subjects)

                    with st.spinner("🔄 Step 4/5 — Detecting patterns..."):
                        analyzed, prob_subs, boundary = run_pattern_analysis(
                            analyzed, subjects, stats['avg_overall_pct']
                        )
                        messages = generate_all_messages(analyzed)

                    with st.spinner("🔄 Step 5/5 — Saving to database..."):
                        sem_label = f"{sem} ({cycle})"
                        uid = save_upload(
                            dept, div, sem_label, uploaded.name,
                            len(analyzed), len(subjects),
                            uploaded_by   = st.session_state.user['id'],
                            period_start  = str(period_start),
                            period_end    = str(period_end),
                            academic_cycle= cycle,
                        )
                        save_students_and_attendance(uid, analyzed, subjects,
                                                     dept, div, sem_label)
                        rids = save_risk_reports(uid, analyzed)

                        if week_label.strip():
                            save_weekly_report(
                                department    = dept,
                                division      = div,
                                semester      = sem_label,
                                week_label    = week_label.strip(),
                                week_start    = str(period_start),
                                week_end      = str(period_end),
                                upload_id     = uid,
                                total_students= len(analyzed),
                                high_risk     = sum(1 for s in analyzed
                                                    if s['risk_level']=='High Risk'),
                                warning       = sum(1 for s in analyzed
                                                    if s['risk_level']=='Warning'),
                                safe          = sum(1 for s in analyzed
                                                    if s['risk_level']=='Safe'),
                                avg_pct       = stats['avg_overall_pct'],
                                generated_by  = st.session_state.user['id'],
                            )

                    st.session_state.analyzed         = analyzed
                    st.session_state.subject_names    = subjects
                    st.session_state.division_stats   = stats
                    st.session_state.problem_subjects = prob_subs
                    st.session_state.messages         = messages
                    st.session_state.upload_id        = uid
                    st.session_state.report_ids       = rids

                    if issues:
                        st.warning(f"⚠️ {len(issues)} data issue(s) found and skipped.")

                finally:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)

                st.success("✅ Analysis complete! Data saved to database.")
                if week_label.strip():
                    st.info(f"📅 Weekly snapshot **'{week_label}'** also auto-saved.")
                st.markdown("---")

                high = sum(1 for s in analyzed if s['risk_level']=='High Risk')
                warn = sum(1 for s in analyzed if s['risk_level']=='Warning')
                safe = sum(1 for s in analyzed if s['risk_level']=='Safe')

                r1,r2,r3,r4,r5 = st.columns(5)
                r1.metric("Total Students", len(analyzed))
                r2.metric("Division Avg",   f"{stats['avg_overall_pct']}%")
                r3.metric("🔴 High Risk",    high)
                r4.metric("🟡 Warning",      warn)
                r5.metric("🟢 Safe",         safe)

                st.info("Use the sidebar to view **⚠️ At-Risk Report**, "
                        "**📨 Communication**, or **🧾 All Students**.")

    # =========================================================================
    # TAB 2 — LJK MULTI-DIVISION FORMAT
    # =========================================================================
    with tab_ljk:
        st.markdown("""
        ### 📋 LJK Attendance Sheet Import
        Upload the **multi-division** attendance Excel file (e.g. *MCA SEM-II_DIV-A To E*).
        Each sheet in the file represents one division.
        The system will automatically detect **Department · Semester · Division** from the sheet content.
        """)

        st.markdown("""
        <div style='background:#e8f4fd;border-left:4px solid #2196F3;padding:12px 16px;
                    border-radius:4px;margin-bottom:16px;font-size:0.9em;'>
        <b>Expected sheet layout</b><br>
        Row 1 → Department name &nbsp;|&nbsp;
        Row 3 → Semester (Roman numeral) &nbsp;|&nbsp;
        Row 6 → Subject name (blank = "Overall Attendance")<br>
        Row 8 → Lecture numbers &nbsp;|&nbsp;
        Row 10+ → Student data (Col 3 = Enrolment, Col 4 = Name, Col 5+ = Present/Absent)
        </div>
        """, unsafe_allow_html=True)

        # ── Override controls ─────────────────────────────────────────────────
        st.markdown("#### 🔧 Import Settings")
        lc1, lc2, lc3, lc4 = st.columns(4)
        with lc1:
            ljk_dept = st.selectbox("Department Override",
                                    ["(Auto-detect)"] + all_dept_names(),
                                    key="ljk_dept",
                                    help="Leave as Auto-detect to read from file")
        with lc2:
            ljk_cycle = st.selectbox("Academic Cycle",
                                     ["Odd 2025","Even 2025","Odd 2026","Even 2026"],
                                     key="ljk_cycle")
        with lc3:
            ljk_pstart = st.date_input("Period From", key="ljk_pstart")
        with lc4:
            ljk_pend   = st.date_input("Period To",   key="ljk_pend")

        ljk_label = st.text_input("Period Label",
                                  placeholder="e.g. Mid-Sem / Week 5 / April 2025",
                                  key="ljk_label")

        # ── File uploader ─────────────────────────────────────────────────────
        st.markdown("#### 📁 Upload LJK Attendance File")
        ljk_file = st.file_uploader(
            "Choose LJK attendance Excel file (.xlsx)",
            type=["xlsx"],
            key="ljk_uploader",
            help="The file with multiple sheets (Div-A, Div-B, …)"
        )

        if not ljk_file:
            st.info("⬆️ Upload your LJK attendance Excel file to preview the data.")
        else:
            # ── Parse & Preview ────────────────────────────────────────────────
            tmp_ljk = f"temp_ljk_{ljk_file.name}"
            with open(tmp_ljk, "wb") as f:
                f.write(ljk_file.getbuffer())

            try:
                with st.spinner("📖 Reading file and detecting sheets…"):
                    sheet_data = parse_ljk_format(tmp_ljk)
            finally:
                if os.path.exists(tmp_ljk):
                    os.remove(tmp_ljk)

            if not sheet_data:
                st.error("❌ No valid sheets found in this file. "
                         "Please check the format matches LJK layout.")
            else:
                st.success(f"✅ Found **{len(sheet_data)} sheet(s)** in the file.")

                # ── Preview table ──────────────────────────────────────────────
                st.markdown("#### 👁️ Preview — Data Detected Per Sheet")
                preview_rows = []
                for sd in sheet_data:
                    preview_rows.append({
                        'Sheet'         : sd['sheet_name'],
                        'Department'    : sd['department'],
                        'Semester'      : f"Sem {sd['semester']}",
                        'Division'      : sd['division'],
                        'Subject'       : sd['subject_name'],
                        'Total Lectures': sd['total_lectures'],
                        'Students Found': len(sd['students']),
                    })
                preview_df = pd.DataFrame(preview_rows)
                st.dataframe(preview_df, use_container_width=True, hide_index=True)

                # ── Per-sheet detailed preview ────────────────────────────────
                with st.expander("🔍 View Student-level Preview (first 5 rows per sheet)"):
                    for sd in sheet_data:
                        st.markdown(f"**Sheet: {sd['sheet_name']} → Div {sd['division']}**")
                        if sd['students']:
                            prev = pd.DataFrame([{
                                'Adm No'  : s['adm_no'],
                                'Name'    : s['name'],
                                'Present' : s['total_present'],
                                'Absent'  : s['total_absent'],
                                'Pct %'   : s['total_pct'],
                            } for s in sd['students'][:5]])
                            st.dataframe(prev, hide_index=True,
                                         use_container_width=True)
                        else:
                            st.caption("No students found in this sheet.")
                        st.markdown("---")

                # ── Select which sheets to import ────────────────────────────
                st.markdown("#### ✅ Select Sheets to Import")
                import_flags = {}
                for sd in sheet_data:
                    import_flags[sd['sheet_name']] = st.checkbox(
                        f"Import **{sd['sheet_name']}** "
                        f"(Div {sd['division']} · {len(sd['students'])} students)",
                        value=True,
                        key=f"ljk_chk_{sd['sheet_name']}"
                    )

                selected_sheets = [
                    sd for sd in sheet_data if import_flags.get(sd['sheet_name'], False)
                ]

                # ── Import button ─────────────────────────────────────────────
                st.markdown("---")
                if st.button("🚀 Import Selected Sheets",
                             type="primary",
                             use_container_width=True,
                             key="ljk_import_btn",
                             disabled=(len(selected_sheets) == 0)):

                    # Save the file again for processing (already removed temp)
                    tmp_ljk2 = f"temp_ljk2_{ljk_file.name}"
                    with open(tmp_ljk2, "wb") as f:
                        f.write(ljk_file.getbuffer())

                    try:
                        all_analyzed  = []
                        import_results = []

                        progress_bar = st.progress(0)
                        status_text  = st.empty()

                        for idx, sd in enumerate(selected_sheets):
                            div_label = sd['division']
                            dept_val  = (ljk_dept if ljk_dept != "(Auto-detect)"
                                         else sd['department'])
                            sem_val   = f"Sem {sd['semester']} ({ljk_cycle})"
                            students  = sd['students']
                            subjects  = [sd['subject_name']]

                            status_text.text(
                                f"Processing Sheet {idx+1}/{len(selected_sheets)}: "
                                f"{sd['sheet_name']} (Div {div_label})…"
                            )

                            if not students:
                                import_results.append({
                                    'Sheet'   : sd['sheet_name'],
                                    'Division': div_label,
                                    'Status'  : '⚠️ No students',
                                    'Students': 0,
                                    'High Risk': 0,
                                    'Warning' : 0,
                                    'Safe'    : 0,
                                })
                                progress_bar.progress((idx + 1) / len(selected_sheets))
                                continue

                            # Validate
                            valid_stu, issues = validate_students(students)

                            # Analyze
                            analyzed_stu = analyze_all_students(valid_stu)
                            stats_stu    = compute_division_stats(analyzed_stu, subjects)

                            # Pattern analysis
                            analyzed_stu, prob_subs, _ = run_pattern_analysis(
                                analyzed_stu, subjects, stats_stu['avg_overall_pct']
                            )

                            # Save upload record
                            uid = save_upload(
                                dept_val, div_label, sem_val,
                                ljk_file.name,
                                len(analyzed_stu), len(subjects),
                                uploaded_by    = st.session_state.user['id'],
                                period_start   = str(ljk_pstart),
                                period_end     = str(ljk_pend),
                                academic_cycle = ljk_cycle,
                            )

                            # Save students + attendance
                            save_students_and_attendance(
                                uid, analyzed_stu, subjects,
                                dept_val, div_label, sem_val
                            )

                            # Save risk reports
                            save_risk_reports(uid, analyzed_stu)

                            # Save weekly snapshot if label given
                            if ljk_label.strip():
                                save_weekly_report(
                                    department    = dept_val,
                                    division      = div_label,
                                    semester      = sem_val,
                                    week_label    = ljk_label.strip(),
                                    week_start    = str(ljk_pstart),
                                    week_end      = str(ljk_pend),
                                    upload_id     = uid,
                                    total_students= len(analyzed_stu),
                                    high_risk     = sum(1 for s in analyzed_stu
                                                        if s['risk_level']=='High Risk'),
                                    warning       = sum(1 for s in analyzed_stu
                                                        if s['risk_level']=='Warning'),
                                    safe          = sum(1 for s in analyzed_stu
                                                        if s['risk_level']=='Safe'),
                                    avg_pct       = stats_stu['avg_overall_pct'],
                                    generated_by  = st.session_state.user['id'],
                                )

                            all_analyzed.extend(analyzed_stu)

                            import_results.append({
                                'Sheet'    : sd['sheet_name'],
                                'Division' : div_label,
                                'Status'   : '✅ Imported',
                                'Students' : len(analyzed_stu),
                                'High Risk': sum(1 for s in analyzed_stu
                                                 if s['risk_level']=='High Risk'),
                                'Warning'  : sum(1 for s in analyzed_stu
                                                 if s['risk_level']=='Warning'),
                                'Safe'     : sum(1 for s in analyzed_stu
                                                 if s['risk_level']=='Safe'),
                                'Avg %'    : stats_stu['avg_overall_pct'],
                            })

                            progress_bar.progress((idx + 1) / len(selected_sheets))

                    finally:
                        if os.path.exists(tmp_ljk2):
                            os.remove(tmp_ljk2)

                    status_text.empty()
                    progress_bar.empty()

                    # ── Results summary ───────────────────────────────────────
                    st.success(
                        f"✅ Import complete! "
                        f"**{len(selected_sheets)} division(s)** processed, "
                        f"**{len(all_analyzed)} students** total."
                    )

                    st.markdown("#### 📊 Import Results")
                    res_df = pd.DataFrame(import_results)
                    st.dataframe(res_df, use_container_width=True, hide_index=True)

                    # Overall KPIs
                    if all_analyzed:
                        total_hr = sum(1 for s in all_analyzed if s['risk_level']=='High Risk')
                        total_wr = sum(1 for s in all_analyzed if s['risk_level']=='Warning')
                        total_sf = sum(1 for s in all_analyzed if s['risk_level']=='Safe')
                        all_pcts = [s['total_pct'] for s in all_analyzed]
                        avg_all  = round(sum(all_pcts)/len(all_pcts), 1) if all_pcts else 0

                        st.markdown("#### 🎯 Combined Summary (All Divisions)")
                        k1,k2,k3,k4,k5 = st.columns(5)
                        k1.metric("Total Students",  len(all_analyzed))
                        k2.metric("Overall Avg %",   f"{avg_all}%")
                        k3.metric("🔴 High Risk",     total_hr)
                        k4.metric("🟡 Warning",       total_wr)
                        k5.metric("🟢 Safe",          total_sf)

                    st.info("📌 Go to **⚠️ At-Risk Report** or **🚫 Blacklist Engine** "
                            "to view detailed risk analysis for the imported divisions.")


# ── ADMIN PAGE: ALL STUDENTS ──────────────────────────────────────────────────
def admin_all_students():
    st.markdown("## 🧾 All Students")

    is_super, dept = get_scope()

    # Department filter (super admin gets dropdown, others locked)
    col_f1, col_f2, col_f3, col_f4 = st.columns([2, 1, 2, 2])
    with col_f1:
        if is_super:
            all_depts = get_all_departments_with_stats()
            dept_opts = ["All Departments"] + (all_depts or
                         ["MCA","MSc IT","Integrated MCA","BSc IT","BSc CS","BCA"])
            sel_dept  = st.selectbox("Department", dept_opts, key="as_dept")
            dept_arg  = None if sel_dept == "All Departments" else sel_dept
        else:
            st.markdown(f"**Department:** {dept}")
            dept_arg = dept
    with col_f2:
        _as_divs  = dept_divisions(dept_arg) if dept_arg else []
        _as_div_s = st.selectbox("Division",
                                  ["All"] + _as_divs if _as_divs else ["All"],
                                  key="as_div")
        div_arg   = None if _as_div_s == "All" else _as_div_s
    with col_f3:
        _as_sems  = dept_semesters(dept_arg) if dept_arg else []
        _as_sem_s = st.selectbox("Semester",
                                  ["All"] + [str(s) for s in _as_sems] if _as_sems else ["All"],
                                  key="as_sem")
        sem_arg   = None if _as_sem_s == "All" else _as_sem_s
    with col_f4:
        search_arg = st.text_input("🔍 Search Name / Adm No", key="as_search")

    students = get_all_students_scoped(
        department = dept_arg,
        division   = div_arg,
        semester   = sem_arg,
        search     = search_arg.strip() or None,
    )

    st.markdown(f"**{len(students)} student(s) found**")

    if not students:
        st.info("No students match the current filters.")
        return

    rows = [{
        'Adm No'     : s['adm_no'],
        'Student Name': s['full_name'].title(),
        'Department' : s['department'],
        'Division'   : s['division'],
        'Semester'   : s['semester'],
        'Active'     : '✅' if s.get('is_active', 1) else '❌',
    } for s in students]
    df = pd.DataFrame(rows)

    st.dataframe(df, use_container_width=True, hide_index=True)

    dl1, dl2 = st.columns(2)
    with dl1:
        csv = df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Download CSV", csv,
                           "all_students.csv", "text/csv",
                           use_container_width=True)
    with dl2:
        import io as _io
        buf = _io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Students', index=False)
        buf.seek(0)
        st.download_button("📥 Download Excel", buf.getvalue(),
                           "all_students.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True)


# ── ADMIN PAGE: AT-RISK REPORT ────────────────────────────────────────────────
def admin_at_risk():
    is_super, dept = get_scope()

    # Professional header
    st.markdown(f"""
    <div style='background:linear-gradient(135deg,#c1121f,#e63946);
                border-radius:14px;padding:24px 30px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>⚠️ At-Risk Students Report</h2>
      <p style='color:#ffd6d6;margin:6px 0 0'>
        Students with critically low attendance — immediate intervention required
      </p>
    </div>
    """, unsafe_allow_html=True)

    # Filter panel
    with st.container():
        f1, f2, f3, f4, f5 = st.columns([2, 1, 2, 1.5, 1.5])
        with f1:
            if is_super:
                all_depts = get_all_departments_with_stats() or ["MCA","MSc IT","BSc IT","BCA"]
                sel_dept  = st.selectbox("Department",
                                         ["All Departments"] + all_depts, key="ar_dept")
                dept_arg  = None if sel_dept == "All Departments" else sel_dept
            else:
                st.markdown(f"**Department:** {dept}")
                dept_arg = dept
        with f2:
            _ar_divs = dept_divisions(dept_arg) if dept_arg else []
            sel_div  = st.selectbox("Division",
                                     ["All"] + _ar_divs if _ar_divs else ["All"],
                                     key="ar_div")
            sel_div  = None if sel_div == "All" else sel_div
        with f3:
            _ar_sems = dept_semesters(dept_arg) if dept_arg else []
            sel_sem  = st.selectbox("Semester",
                                     ["All"] + [str(s) for s in _ar_sems] if _ar_sems else ["All"],
                                     key="ar_sem")
            sel_sem  = None if sel_sem == "All" else sel_sem
        with f4:
            threshold = st.selectbox("Show students below",
                                      ["50%","60%","75%","Custom"], key="ar_thresh")
            if threshold == "Custom":
                max_pct = st.number_input("Max %", min_value=1, max_value=100, value=50)
            else:
                max_pct = int(threshold.replace('%',''))
        with f5:
            sort_by = st.selectbox("Sort by",
                                   ["Attendance %","Name","Risk Score"], key="ar_sort")

    students = get_at_risk_scoped(
        department = dept_arg,
        division   = sel_div if sel_div and sel_div != "All" else None,
        semester   = sel_sem if sel_sem and sel_sem != "All" else None,
        max_pct    = max_pct,
    )

    if not students:
        st.success(f"🎉 No students found with attendance below {max_pct}%.")
        return

    # Summary cards
    tot  = len(students)
    crit = sum(1 for s in students if s['total_pct'] < 40)
    low  = sum(1 for s in students if 40 <= s['total_pct'] < 50)
    avg  = round(sum(s['total_pct'] for s in students) / tot, 1)

    c1, c2, c3, c4 = st.columns(4)
    for col, val, label, bg, bd in [
        (c1, tot,         f"Total Below {max_pct}%", "#fff0f0", "#c1121f"),
        (c2, crit,        "Critical (<40%)",           "#ffe0e0", "#9d0208"),
        (c3, low,         "Low (40–50%)",              "#fff3cd", "#e85d04"),
        (c4, f"{avg}%",   "Group Average",             "#f8f9fa", "#495057"),
    ]:
        col.markdown(f"""
        <div style='background:{bg};border-left:5px solid {bd};border-radius:10px;
                    padding:16px;text-align:center;margin-bottom:8px'>
          <div style='font-size:1.8rem;font-weight:900;color:{bd}'>{val}</div>
          <div style='font-size:0.8rem;color:#555;margin-top:2px'>{label}</div>
        </div>""", unsafe_allow_html=True)

    st.markdown("---")

    # Search
    search = st.text_input("🔍 Search student name or admission number", key="ar_search")
    if search:
        sl = search.lower()
        students = [s for s in students
                    if sl in (s.get('student_name') or '').lower()
                    or sl in str(s.get('adm_no', '')).lower()]

    if sort_by == "Attendance %":
        students.sort(key=lambda x: x['total_pct'])
    elif sort_by == "Name":
        students.sort(key=lambda x: (x.get('student_name') or ''))
    else:
        students.sort(key=lambda x: x.get('risk_score', 0), reverse=True)

    st.markdown(f"### 📋 {len(students)} Student(s) Flagged")

    # Main table
    rows = [{
        'Adm No'        : s['adm_no'],
        'Student Name'  : (s.get('student_name') or '').title(),
        'Department'    : s.get('department', ''),
        'Div'           : s.get('division', ''),
        'Semester'      : s.get('semester', ''),
        'Attendance %'  : float(s['total_pct']),
        'Present'       : int(s.get('total_present') or 0),
        'Absent'        : int(s.get('total_absent') or 0),
        'Risk Score'    : int(s.get('risk_score') or 0),
        'Worst Subject' : (s.get('worst_subject') or '')[:35],
        'Worst %'       : float(s.get('worst_pct') or 0),
        'Status'        : ('🔴 CRITICAL' if s['total_pct'] < 40
                           else '🟠 VERY LOW' if s['total_pct'] < 50
                           else '🟡 LOW'),
    } for s in students]
    df = pd.DataFrame(rows)

    st.dataframe(df, use_container_width=True, hide_index=True,
        column_config={
            "Attendance %": st.column_config.ProgressColumn(
                "Attendance %", format="%.1f%%", min_value=0, max_value=100),
            "Risk Score"  : st.column_config.ProgressColumn(
                "Risk Score",   format="%d",    min_value=0, max_value=100),
            "Worst %"     : st.column_config.ProgressColumn(
                "Worst %",      format="%.1f%%", min_value=0, max_value=100),
        })

    # Downloads
    d1, d2 = st.columns(2)
    with d1:
        csv = df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Download CSV", csv,
                           f"at_risk_below_{max_pct}pct.csv", "text/csv",
                           use_container_width=True)
    with d2:
        import io as _io
        buf = _io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='At-Risk Students', index=False)
        buf.seek(0)
        st.download_button("📥 Download Excel", buf.getvalue(),
                           f"at_risk_below_{max_pct}pct.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True)

    st.markdown("---")
    st.markdown("### 🔍 Individual Student Details")

    for s in students:
        pct  = s['total_pct']
        bd_c = "#9d0208" if pct < 40 else "#e85d04" if pct < 50 else "#d4a017"
        bg_c = "#fff0f0" if pct < 40 else "#fff3e0" if pct < 50 else "#fff9e6"

        with st.expander(
            f"{'🔴' if pct<40 else '🟠' if pct<50 else '🟡'}  "
            f"{(s.get('student_name') or '').title()}  |  "
            f"Adm: {s['adm_no']}  |  "
            f"Attendance: {pct}%  |  "
            f"{s.get('department','')} / Div {s.get('division','')} / {s.get('semester','')}"
        ):
            # Metrics row
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Attendance %", f"{pct}%")
            m2.metric("Present",      s.get('total_present', '—'))
            m3.metric("Absent",       s.get('total_absent', '—'))
            m4.metric("Risk Score",   f"{s.get('risk_score',0)}/100")
            m5.metric("Shortfall",    f"+{round(75-pct,1)}% needed")

            # Visual attendance bar
            st.markdown(f"""
            <div style='margin:12px 0 6px;font-size:0.85rem;color:#888'>
              Attendance Progress
            </div>
            <div style='background:#eee;border-radius:8px;height:22px;position:relative'>
              <div style='background:{bd_c};width:{min(pct,100)}%;height:22px;
                          border-radius:8px;display:flex;align-items:center;
                          padding-left:8px;color:white;font-weight:700;font-size:0.85rem'>
                {pct}%
              </div>
              <div style='position:absolute;left:75%;top:-6px;border-left:2px dashed #2d6a4f;
                          height:34px;'></div>
              <span style='position:absolute;left:76%;top:-20px;font-size:0.7rem;color:#2d6a4f'>
                75% required
              </span>
            </div>
            """, unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)
            l, r = st.columns(2)

            with l:
                st.markdown("**📌 Reasons Flagged:**")
                reasons = (s.get('reasons') or '').split('|')
                for reason in reasons:
                    reason = reason.strip()
                    if not reason:
                        continue
                    if 'critical' in reason.lower() or 'below 50' in reason.lower():
                        st.error(f"🔴 {reason}")
                    else:
                        st.warning(f"🟡 {reason}")

            with r:
                # Subject-wise from DB
                sub_data = get_subject_performance_student(s['adm_no'])
                if sub_data:
                    st.markdown("**📚 Subject Attendance:**")
                    seen_sub = {}
                    for sd in sub_data:
                        sn = sd['subject_name']
                        if sn not in seen_sub:
                            seen_sub[sn] = sd
                    sub_df = pd.DataFrame([{
                        'Subject' : k[:35],
                        'Present' : v['present'],
                        'Absent'  : v['absent'],
                        'Att %'   : float(v['pct']),
                        'Status'  : '🔴' if v['pct'] < 50 else '🟡' if v['pct'] < 75 else '🟢',
                    } for k, v in sorted(seen_sub.items(), key=lambda x: x[1]['pct'])])
                    st.dataframe(sub_df, use_container_width=True, hide_index=True,
                        column_config={"Att %": st.column_config.ProgressColumn(
                            format="%.1f%%", min_value=0, max_value=100)})

            st.info(f"💡 **Recommendation:** "
                    f"{s.get('recommendation','Please consult faculty immediately.')}")


def _render_at_risk(analyzed, stats):
    high  = sum(1 for s in analyzed if s['risk_level']=='High Risk')
    warn  = sum(1 for s in analyzed if s['risk_level']=='Warning')
    safe  = sum(1 for s in analyzed if s['risk_level']=='Safe')
    bound = sum(1 for s in analyzed if s.get('boundary_flag'))

    st.markdown("""
    <div style='background:#f8f9fa;border-radius:10px;padding:12px 18px;
                margin-bottom:16px;font-size:0.88rem'>
      <b>How to read:</b> &nbsp;
      🔴 <b>High Risk</b> = Below 75% + multiple weak subjects &nbsp;|&nbsp;
      🟡 <b>Warning</b> = Below 75% overall &nbsp;|&nbsp;
      🟢 <b>Safe</b> = Above 75% &nbsp;|&nbsp;
      ⚠️ <b>Borderline</b> = 75–80%
    </div>
    """, unsafe_allow_html=True)

    c1,c2,c3,c4,c5 = st.columns(5)
    for col, num, label, bg, border in [
        (c1, high,  "🔴 High Risk",  "#fff0f0", "#d00000"),
        (c2, warn,  "🟡 Warning",    "#fff8e1", "#f48c06"),
        (c3, safe,  "🟢 Safe",       "#f0fff4", "#2d6a4f"),
        (c4, bound, "⚠️ Borderline", "#fff3cd", "#856404"),
        (c5, stats.get('avg_overall_pct','—'), "📊 Division Avg", "#e8f4fd", "#1d3557"),
    ]:
        col.markdown(f"""
        <div style='background:{bg};border-left:5px solid {border};
                    border-radius:8px;padding:14px;text-align:center'>
          <div style='font-size:1.8rem;font-weight:800;color:{border}'>{num}</div>
          <div style='font-size:0.8rem;color:#555'>{label}</div>
        </div>""", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    fc1,fc2,fc3 = st.columns([2,2,1])
    with fc1:
        flevel = st.multiselect("Filter by Risk Level",
                                ["High Risk","Warning","Safe"],
                                default=["High Risk","Warning"])
    with fc2:
        search = st.text_input("Search name / admission number",
                               placeholder="Type to filter...")
    with fc3:
        sort_by = st.selectbox("Sort by", ["Risk Score","Overall %","Absent Classes"])

    filtered = [s for s in analyzed if s['risk_level'] in flevel]
    if search:
        sl = search.lower()
        filtered = [s for s in filtered
                    if sl in s['name'].lower() or sl in str(s['adm_no']).lower()]
    sort_key = {'Risk Score':'risk_score','Overall %':'total_pct',
                'Absent Classes':'total_absent'}[sort_by]
    filtered.sort(key=lambda s: s[sort_key], reverse=(sort_by != 'Overall %'))

    st.markdown(f"**Showing {len(filtered)} students**")

    if not filtered:
        st.success("No students match the current filter.")
        return

    st.markdown("### 📋 Student List")
    rows = [{
        'Student Name'  : s['name'].title(),
        'Adm No'        : s['adm_no'],
        'Attendance %'  : float(s['total_pct']),
        'Risk Score'    : int(s['risk_score']),
        'Risk Level'    : risk_icon(s['risk_level'])+' '+s['risk_level'],
        'Absent Classes': int(s.get('total_absent', 0)),
        'Weakest Subject': (s.get('worst_subject','') or '')[:35],
        'Weakest %'     : float(s.get('worst_pct', 0) or 0),
        'Pattern'       : (s.get('absence_pattern','') or '').title(),
    } for s in filtered]
    df = pd.DataFrame(rows)

    st.dataframe(df, use_container_width=True, hide_index=True,
        column_config={
            "Attendance %" : st.column_config.ProgressColumn(
                "Attendance %", format="%.0f%%", min_value=0, max_value=100),
            "Risk Score"   : st.column_config.ProgressColumn(
                "Risk Score", format="%d", min_value=0, max_value=100),
            "Weakest %"    : st.column_config.ProgressColumn(
                "Weakest %", format="%.0f%%", min_value=0, max_value=100),
        })

    csv = df.to_csv(index=False).encode('utf-8')
    st.download_button("📥 Download Report (CSV)", csv, "at_risk_report.csv", "text/csv")

    st.markdown("---")
    st.markdown("### 🔍 Detailed Student Cards")
    st.caption("Click to expand any student and see full breakdown.")

    at_risk_only = [s for s in filtered if s['risk_level'] != 'Safe']
    pattern_text = {
        'critical' : "Absent heavily across ALL subjects — needs personal counselling.",
        'selective': "Absent mainly in specific subjects — may need subject-level help.",
        'uniform'  : "Consistently absent across all subjects — general attendance issue.",
    }

    for s in at_risk_only:
        lvl  = s['risk_level']
        icon = risk_icon(lvl)
        pct  = s['total_pct']
        scr  = s['risk_score']

        with st.expander(
            f"{icon}  {s['name'].title()}  |  "
            f"Adm: {s['adm_no']}  |  "
            f"Attendance: {pct}%  |  Score: {scr}/100  |  {lvl}"
        ):
            m1,m2,m3,m4 = st.columns(4)
            m1.metric("Attendance",  f"{pct}%")
            m2.metric("Present",     s.get('total_present', '—'))
            m3.metric("Absent",      s.get('total_absent',  '—'))
            m4.metric("Risk Score",  f"{scr}/100")
            st.markdown("---")

            left, right = st.columns(2)
            with left:
                st.markdown("**📌 Reasons Flagged**")
                for r in s.get('reasons', []):
                    r = r.strip()
                    if not r: continue
                    if 'critical' in r.lower() or 'below 50' in r.lower():
                        st.error(f"🔴 {r}")
                    elif 'below' in r.lower():
                        st.warning(f"🟡 {r}")
                    else:
                        st.info(f"ℹ️ {r}")

            with right:
                if s.get('subjects'):
                    st.markdown("**📚 Subjects (worst first)**")
                    sub_rows = sorted(s['subjects'].items(),
                                      key=lambda x: x[1]['pct'])
                    sub_df = pd.DataFrame([{
                        "Subject"     : nm[:38],
                        "Attendance %": float(dt['pct']),
                        "Present"     : int(dt['present']),
                        "Absent"      : int(dt['absent']),
                        "Status"      : ("🔴 Critical" if dt['pct']<60
                                         else "🟡 Low" if dt['pct']<75
                                         else "🟢 OK"),
                    } for nm, dt in sub_rows])
                    st.dataframe(sub_df, use_container_width=True,
                                 hide_index=True,
                                 column_config={
                                     "Attendance %": st.column_config.ProgressColumn(
                                         format="%.0f%%", min_value=0, max_value=100)
                                 })

            st.success(
                f"💡 **Action:** {s.get('recommendation','Consult your faculty.')}\n\n"
                f"🔍 **Pattern:** "
                f"{pattern_text.get(s.get('absence_pattern',''), 'N/A')}"
            )


# ── ADMIN PAGE: DIVISION SUMMARY ──────────────────────────────────────────────
def admin_division_summary():
    st.markdown("## 📊 Division Summary & Insights")

    stats   = st.session_state.division_stats
    subjs   = st.session_state.subject_names
    analyzed= st.session_state.analyzed
    prob    = st.session_state.problem_subjects

    if not stats:
        st.info("No analysis loaded. Upload a file first.")
        return

    c1,c2,c3,c4 = st.columns(4)
    c1.metric("Total Students",   stats['total_students'])
    c2.metric("Division Average", f"{stats['avg_overall_pct']}%",
              delta=f"{round(stats['avg_overall_pct']-THRESHOLD_SAFE,1)}% vs 75%")
    c3.metric("Students At-Risk", stats['at_risk_count'])
    c4.metric("At-Risk %",        f"{stats['at_risk_pct']}%")

    st.markdown("---")

    if subjs and analyzed:
        st.markdown("### Subject-wise Division Averages")
        sub_avgs = stats.get('subject_averages', {})
        chart_df = pd.DataFrame({
            'Subject'  : [s[:35] for s in sub_avgs],
            'Average %': list(sub_avgs.values()),
        })
        st.bar_chart(chart_df.set_index('Subject'))

        if prob:
            st.error(f"⚠️ **{len(prob)} subjects** have a division average below 75%:")
            for subj, avg in prob:
                st.markdown(f"- **{subj}** — Average: **{avg}%**")

    st.markdown("---")
    st.markdown("### Attendance Distribution")
    pcts   = [s['total_pct'] for s in analyzed]
    bins   = [0,50,60,70,75,80,90,100]
    labels = ['<50','50–60','60–70','70–75','75–80','80–90','90–100']
    dist   = pd.cut(pd.Series(pcts), bins=bins, labels=labels).value_counts().sort_index()
    st.bar_chart(dist)

    boundary = [s for s in analyzed if s.get('boundary_flag')]
    if boundary:
        st.markdown("---")
        st.markdown("### ⚠️ Borderline Students (75–80%) — Watch Closely")
        bd_df = pd.DataFrame([{
            'Name'              : s['name'].title(),
            'Adm No'            : s['adm_no'],
            'Attendance %'      : float(s['total_pct']),
            'Margin above 75%'  : s.get('boundary_margin', 0),
        } for s in boundary])
        st.dataframe(bd_df, use_container_width=True, hide_index=True,
            column_config={
                "Attendance %": st.column_config.ProgressColumn(
                    format="%.0f%%", min_value=0, max_value=100)
            })


# ── ADMIN PAGE: WHATSAPP ALERTS ───────────────────────────────────────────────
def admin_whatsapp_alerts():
    import io, urllib.parse
    st.markdown("## 📱 WhatsApp Attendance Alerts")
    is_super, dept = get_scope()
    user = st.session_state.user

    st.markdown("""
    <div style='background:linear-gradient(135deg,#25D366,#128C7E);
                border-radius:12px;padding:16px 22px;margin-bottom:18px;color:white'>
      <div style='font-size:1.2rem;font-weight:700'>📱 Select students → Send WhatsApp Alerts</div>
      <div style='font-size:0.85rem;margin-top:3px;opacity:0.9'>
        Tick students below 50% (or any threshold) → click Send to open WhatsApp instantly.
      </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Filters ──────────────────────────────────────────────────────────────
    fc1, fc2, fc3, fc4 = st.columns(4)
    with fc1:
        if is_super:
            all_depts_raw = get_all_departments_with_stats()
            dept_opts = ["All"] + (all_depts_raw if all_depts_raw
                                   else ["MCA","MSc IT","BCA","BSc IT"])
            sel_dept  = st.selectbox("Department", dept_opts, key="wa_dept")
            filter_dept = None if sel_dept == "All" else sel_dept
        else:
            filter_dept = dept
            st.text_input("Department", value=dept, disabled=True)
    with fc2:
        _wa_divs  = dept_divisions(filter_dept) if filter_dept else ["A","B","C","D"]
        sel_div   = st.selectbox("Division", ["All"] + _wa_divs, key="wa_div")
        filter_div = None if sel_div == "All" else sel_div
    with fc3:
        _wa_sems  = dept_semesters(filter_dept) if filter_dept else list(range(1,9))
        sel_sem   = st.selectbox("Semester",
                                  ["All"] + [str(s) for s in _wa_sems],
                                  key="wa_sem")
        filter_sem = None if sel_sem == "All" else sel_sem
    with fc4:
        threshold  = st.selectbox("Show students below",
                                   ["50%", "60%", "75%", "All"],
                                   key="wa_threshold")

    # Pull all students from DB
    all_students = get_students_with_contacts(
        department=filter_dept, division=filter_div, semester=filter_sem
    )
    # Apply threshold filter
    if threshold != "All":
        t = int(threshold.replace('%',''))
        all_students = [s for s in all_students if (s.get('total_pct') or 100) < t]

    # ── Tabs ──────────────────────────────────────────────────────────────────
    tab_send, tab_contacts, tab_log = st.tabs([
        "☑️  Select & Send Alerts",
        "📞  Manage Contacts",
        "📋  Sent Log",
    ])

    # ═══════════════════════════════════════════════════════════════════════
    # TAB 1 — SELECT STUDENTS & SEND
    # ═══════════════════════════════════════════════════════════════════════
    with tab_send:
        if not all_students:
            st.warning("⚠️ No students found for selected filters. "
                       "Make sure attendance is uploaded. "
                       "If you see 'No students', upload attendance data first via **Upload & Analyze**.")
            st.info("💡 **Tip:** Go to **Manage Contacts** tab to add phone numbers for students.")
        else:
            # ── Message template ─────────────────────────────────────────
            _default_tpl = (
                "Dear {name},\n\n"
                "⚠️ ATTENDANCE ALERT — LJ University\n\n"
                "Your attendance is critically low:\n"
                "📊 Overall: {pct}%  |  Status: {level}\n"
                "📚 Weak Subject: {worst_sub}\n"
                "🏛 {dept} | Div {div} | Sem {sem} | {adm_no}\n\n"
                "Minimum required: 75%. Please attend regularly.\n\n"
                "— LJ University Attendance System"
            )
            with st.expander("✏️ Customise WhatsApp Message Template"):
                msg_tpl = st.text_area(
                    "Template variables: {name} {adm_no} {dept} {div} {sem} "
                    "{pct} {level} {worst_sub} {recommendation}",
                    value=_default_tpl, height=200, key="wa_tpl"
                )
            msg_tpl = st.session_state.get("wa_tpl", _default_tpl)

            st.markdown("---")
            # ── Build checkbox table ─────────────────────────────────────
            st.markdown(f"### ☑️ {len(all_students)} students found — select to notify")

            # Select All toggle
            sel_all = st.checkbox("✅ Select ALL students", key="wa_sel_all")

            # Build editable dataframe with a "Select" column
            table_rows = []
            for s in all_students:
                pct   = s.get('total_pct') or 0
                level = s.get('risk_level') or 'Unknown'
                phone = (s.get('phone_number') or '').strip()
                par   = (s.get('parent_phone') or '').strip()
                table_rows.append({
                    'Select'       : sel_all,
                    'Student Name' : (s.get('full_name') or '').title(),
                    'Adm No'       : s.get('adm_no',''),
                    'Dept'         : s.get('department',''),
                    'Div'          : s.get('division',''),
                    'Sem'          : str(s.get('semester','')),
                    'Attendance %' : float(pct),
                    'Status'       : level,
                    '📱 Phone'     : phone or '—',
                    '👨‍👩‍👧 Parent'  : par  or '—',
                })

            edit_df = pd.DataFrame(table_rows)
            edited  = st.data_editor(
                edit_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    'Select': st.column_config.CheckboxColumn(
                        "Select", default=sel_all, width="small"),
                    'Attendance %': st.column_config.ProgressColumn(
                        "Attendance %", format="%.1f%%", min_value=0, max_value=100),
                },
                key="wa_editor"
            )

            # Get selected rows
            selected_rows = edited[edited['Select'] == True]
            n_sel = len(selected_rows)

            st.markdown(f"**{n_sel} student(s) selected** for WhatsApp alert.")

            if n_sel == 0:
                st.info("☝️ Tick the checkboxes above to select students, then click Send.")
            else:
                # Build student lookup dict for phone
                stu_lookup = {s['adm_no']: s for s in all_students}

                # ── Action buttons ───────────────────────────────────────
                st.markdown("---")
                st.markdown("### 📤 Send WhatsApp to Selected Students")

                notify_target = st.radio(
                    "Send alerts to:",
                    ["Student only", "Parent only", "Both Student & Parent"],
                    horizontal=True, key="wa_notify_target"
                )

                st.markdown("#### 👇 Click each button to open WhatsApp:")

                for _, row in selected_rows.iterrows():
                    adm   = row['Adm No']
                    s     = stu_lookup.get(adm, {})
                    pct   = s.get('total_pct') or 0
                    level = s.get('risk_level') or 'Unknown'
                    phone = (s.get('phone_number') or '').strip()
                    par   = (s.get('parent_phone') or '').strip()
                    name  = (s.get('full_name') or '').title()
                    worst = s.get('worst_subject') or 'N/A'
                    rec   = s.get('recommendation') or 'Attend classes regularly.'

                    wa_msg = msg_tpl.format(
                        name=name, adm_no=adm,
                        dept=s.get('department',''),
                        div=s.get('division',''),
                        sem=s.get('semester',''),
                        pct=f"{pct:.1f}",
                        level=level,
                        worst_sub=worst,
                        recommendation=rec,
                    )
                    wa_enc = urllib.parse.quote(wa_msg)
                    bg     = risk_bg(level)
                    c_col  = risk_color(level)
                    icon   = risk_icon(level)

                    st.markdown(f"""
                    <div style='background:{bg};border-left:5px solid {c_col};
                                border-radius:9px;padding:10px 16px;margin-bottom:4px'>
                      <b style='color:{c_col}'>{icon} {name}</b>
                      &nbsp; <code style='font-size:0.82rem'>{adm}</code>
                      &nbsp;&nbsp;
                      <b style='color:{c_col}'>{pct:.1f}%</b>
                      &nbsp; | &nbsp; Div {s.get('division','')} | Sem {s.get('semester','')}
                    </div>
                    """, unsafe_allow_html=True)

                    b_cols = st.columns([3, 2, 2, 1])

                    # Student WhatsApp
                    with b_cols[1]:
                        if notify_target in ("Student only", "Both Student & Parent"):
                            if phone:
                                cp = phone.replace('+','').replace(' ','').replace('-','')
                                st.markdown(
                                    f"<a href='https://wa.me/{cp}?text={wa_enc}' target='_blank'>"
                                    f"<button style='background:#25D366;color:white;border:none;"
                                    f"border-radius:7px;padding:7px 18px;cursor:pointer;"
                                    f"font-size:0.85rem;font-weight:600;width:100%'>"
                                    f"📱 Student</button></a>",
                                    unsafe_allow_html=True
                                )
                            else:
                                st.caption("No student phone")

                    # Parent WhatsApp
                    with b_cols[2]:
                        if notify_target in ("Parent only", "Both Student & Parent"):
                            if par:
                                cp2 = par.replace('+','').replace(' ','').replace('-','')
                                st.markdown(
                                    f"<a href='https://wa.me/{cp2}?text={wa_enc}' target='_blank'>"
                                    f"<button style='background:#128C7E;color:white;border:none;"
                                    f"border-radius:7px;padding:7px 18px;cursor:pointer;"
                                    f"font-size:0.85rem;font-weight:600;width:100%'>"
                                    f"👨‍👩‍👧 Parent</button></a>",
                                    unsafe_allow_html=True
                                )
                            else:
                                st.caption("No parent phone")

                    # Log button
                    with b_cols[3]:
                        if st.button("✅ Log", key=f"wa_log_{adm}",
                                     help="Mark as sent"):
                            log_whatsapp_sent(adm, name, phone or par,
                                              wa_msg, sent_by=user['id'])
                            st.success("✓")

                # ── Bulk log all selected ─────────────────────────────────
                st.markdown("---")
                if st.button(f"✅ Mark ALL {n_sel} selected as Sent (log only)",
                             type="primary", use_container_width=True):
                    for _, row in selected_rows.iterrows():
                        adm  = row['Adm No']
                        s    = stu_lookup.get(adm, {})
                        name = (s.get('full_name') or '').title()
                        ph   = (s.get('phone_number') or s.get('parent_phone') or '').strip()
                        pct  = s.get('total_pct') or 0
                        rec  = s.get('recommendation') or ''
                        wa   = msg_tpl.format(
                            name=name, adm_no=adm,
                            dept=s.get('department',''),
                            div=s.get('division',''),
                            sem=s.get('semester',''),
                            pct=f"{pct:.1f}",
                            level=s.get('risk_level',''),
                            worst_sub=s.get('worst_subject','N/A'),
                            recommendation=rec,
                        )
                        log_whatsapp_sent(adm, name, ph, wa, sent_by=user['id'])
                    st.success(f"✅ Logged {n_sel} alerts!")

                # ── Download selected as Excel ────────────────────────────
                buf = io.BytesIO()
                dl_df = selected_rows.drop(columns=['Select'], errors='ignore')
                with pd.ExcelWriter(buf, engine='openpyxl') as w:
                    dl_df.to_excel(w, index=False, sheet_name='Selected Students')
                buf.seek(0)
                st.download_button(
                    f"⬇️ Download Selected ({n_sel}) as Excel",
                    data=buf.getvalue(),
                    file_name=f"wa_selected_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )

    # ═══════════════════════════════════════════════════════════════════════
    # TAB 2 — MANAGE CONTACTS
    # ═══════════════════════════════════════════════════════════════════════
    with tab_contacts:
        st.markdown("### 📞 Student Contact Management")
        st.caption("Add/update phone numbers so WhatsApp alerts can be sent.")

        search_adm = st.text_input("🔍 Search by Admission No or Name",
                                    placeholder="e.g. 25004...", key="wa_search")
        all_studs  = get_all_students_scoped(filter_dept)
        if search_adm:
            q = search_adm.lower()
            all_studs = [s for s in all_studs
                         if q in s.get('adm_no','').lower()
                         or q in s.get('full_name','').lower()]

        if not all_studs:
            st.info("No students found. Add students via Master Data first.")
        else:
            st.markdown(f"**{len(all_studs)} students** — expand to edit contacts.")
            for s in all_studs[:60]:
                with st.expander(
                    f"{s.get('full_name','').title()} — {s.get('adm_no','')} "
                    f"| {s.get('department','')} Div {s.get('division','')} Sem {s.get('semester','')}"
                ):
                    cc1, cc2, cc3 = st.columns(3)
                    with cc1:
                        ph = st.text_input("📱 Student Phone",
                            value=s.get('phone_number','') or '',
                            placeholder="+91 9876543210",
                            key=f"ph_{s['adm_no']}")
                    with cc2:
                        pp = st.text_input("👨‍👩‍👧 Parent Phone",
                            value=s.get('parent_phone','') or '',
                            placeholder="+91 9876543211",
                            key=f"pp_{s['adm_no']}")
                    with cc3:
                        em = st.text_input("📧 Email",
                            value=s.get('email','') or '',
                            placeholder="student@email.com",
                            key=f"em_c_{s['adm_no']}")
                    if st.button("💾 Save", key=f"save_c_{s['adm_no']}", type="primary"):
                        update_student_contact(s['adm_no'], ph, pp, em)
                        st.success(f"Saved for {s.get('full_name','').title()}")

            if len(all_studs) > 60:
                st.caption(f"Showing first 60 of {len(all_studs)}. Use search to find more.")

        st.markdown("---")
        st.markdown("#### 📤 Bulk Contact Upload (Excel)")
        st.caption("Columns needed: **adm_no, phone_number, parent_phone, email**")
        contact_file = st.file_uploader("Upload (.xlsx)", type=["xlsx"], key="wa_bulk")
        if contact_file:
            try:
                import openpyxl
                wb = openpyxl.load_workbook(contact_file)
                ws = wb.active
                headers = [str(c.value).strip().lower() if c.value else '' for c in ws[1]]
                cnt, errs = 0, []
                for ri, row in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
                    rd  = dict(zip(headers, row))
                    adm = str(rd.get('adm_no','')).strip()
                    if not adm or adm == 'None': continue
                    try:
                        update_student_contact(
                            adm,
                            str(rd.get('phone_number','') or '').strip(),
                            str(rd.get('parent_phone','') or '').strip(),
                            str(rd.get('email','') or '').strip()
                        )
                        cnt += 1
                    except Exception as e:
                        errs.append(f"Row {ri}: {e}")
                st.success(f"✅ Updated {cnt} students!")
                if errs:
                    st.warning("\n".join(errs[:5]))
            except Exception as e:
                st.error(f"Error: {e}")

    # ═══════════════════════════════════════════════════════════════════════
    # TAB 3 — SENT LOG
    # ═══════════════════════════════════════════════════════════════════════
    with tab_log:
        st.markdown("### 📋 WhatsApp Sent Log")
        conn      = get_connection()
        dept_cond = (" AND adm_no IN (SELECT adm_no FROM students WHERE department=?)"
                     if filter_dept else "")
        log_args  = [filter_dept] if filter_dept else []
        logs_raw  = conn.execute(
            f"SELECT * FROM communication_logs WHERE channel='whatsapp'"
            f"{dept_cond} ORDER BY id DESC LIMIT 200", log_args
        ).fetchall()
        conn.close()

        if not logs_raw:
            st.info("No alerts logged yet.")
        else:
            logs_df = pd.DataFrame([dict(r) for r in logs_raw])
            disp    = logs_df[['student_name','adm_no','status','sent_at']].copy()
            disp.columns = ['Student','Adm No','Status','Sent At']
            disp['Sent At'] = disp['Sent At'].str[:16]
            st.dataframe(disp, use_container_width=True, hide_index=True)
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as w:
                disp.to_excel(w, index=False, sheet_name="WhatsApp Log")
            st.download_button("⬇️ Download Log",
                data=buf.getvalue(),
                file_name=f"wa_log_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ── ADMIN PAGE: COMMUNICATION ─────────────────────────────────────────────────
def admin_communication():
    st.markdown("## 📨 Communication Center")

    messages   = st.session_state.messages
    report_ids = st.session_state.report_ids

    if not messages:
        st.info("No messages generated yet. Upload and analyze a file first.")
        return

    flevel = st.selectbox("Show messages for", ["All","High Risk","Warning"])
    msgs = messages if flevel == "All" else [m for m in messages if m['risk_level']==flevel]
    st.markdown(f"**{len(msgs)} students** have pending alert messages.")

    for msg in msgs:
        icon = risk_icon(msg['risk_level'])
        with st.expander(
            f"{icon}  {msg['name'].title()}  |  "
            f"{msg['adm_no']}  |  {msg['total_pct']}%  |  "
            f"Score: {msg['risk_score']}"
        ):
            t1, t2 = st.tabs(["📧 Email", "💬 WhatsApp"])
            with t1:
                st.markdown(f"**Subject:** {msg['email_subject']}")
                st.text_area("Email Body", msg['email_body'],
                             height=280, key=f"em_{msg['adm_no']}")
                if st.button("✅ Mark Email as Sent",
                             key=f"send_em_{msg['adm_no']}"):
                    rid = report_ids.get(msg['adm_no'])
                    if rid:
                        log_communication(rid, msg['adm_no'], msg['name'],
                                          'email', msg['email_body'],
                                          sent_by=st.session_state.user['id'])
                    st.success(f"Email logged for {msg['name'].title()}")

            with t2:
                st.text_area("WhatsApp Message", msg['whatsapp_msg'],
                             height=200, key=f"wa_{msg['adm_no']}")
                if st.button("✅ Mark WhatsApp as Sent",
                             key=f"send_wa_{msg['adm_no']}"):
                    rid = report_ids.get(msg['adm_no'])
                    if rid:
                        log_communication(rid, msg['adm_no'], msg['name'],
                                          'whatsapp', msg['whatsapp_msg'],
                                          sent_by=st.session_state.user['id'])
                    st.success(f"WhatsApp logged for {msg['name'].title()}")

    st.markdown("---")
    st.markdown("### 📋 Communication Log")
    uid  = st.session_state.upload_id
    logs = get_communication_logs(uid)
    if logs:
        log_df = pd.DataFrame(logs)[[
            'student_name','adm_no','channel','status','sent_at'
        ]]
        log_df.columns = ['Student','Adm No','Channel','Status','Sent At']
        log_df['Sent At'] = log_df['Sent At'].str[:16]
        st.dataframe(log_df, use_container_width=True, hide_index=True)
    else:
        st.info("No messages sent yet for this upload.")


# ── ADMIN PAGE: UPLOAD HISTORY ────────────────────────────────────────────────
def admin_history():
    st.markdown("## 📁 Upload History")

    uploads = get_all_uploads()
    if not uploads:
        st.info("No uploads in database yet.")
        return

    df = pd.DataFrame(uploads)[[
        'id','department','division','semester',
        'file_name','total_students','uploader_name','uploaded_at'
    ]]
    df.columns = ['ID','Dept','Div','Semester','File','Students','By','Uploaded At']
    df['Uploaded At'] = df['Uploaded At'].str[:16]
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("### 🔎 View Report for a Specific Upload")
    sel_id = st.selectbox("Select Upload ID", [u['id'] for u in uploads])
    if st.button("Load Report"):
        rows = get_risk_report_for_upload(sel_id)
        if not rows:
            st.warning("No risk report found for this upload.")
            return
        rep_df = pd.DataFrame(rows)[[
            'student_name','adm_no','total_pct',
            'risk_score','risk_level','worst_subject','recommendation'
        ]]
        rep_df.columns = ['Name','Adm No','Attend %',
                           'Score','Level','Worst Subject','Recommendation']
        st.dataframe(rep_df, use_container_width=True, hide_index=True,
            column_config={
                "Attend %": st.column_config.ProgressColumn(
                    format="%.0f%%", min_value=0, max_value=100),
                "Score"   : st.column_config.ProgressColumn(
                    format="%d", min_value=0, max_value=100),
            })
        csv = rep_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Download", csv,
                           f"report_{sel_id}.csv", "text/csv")


# ── ADMIN PAGE: USER MANAGEMENT ──────────────────────────────────────────────
def admin_users():
    st.markdown("""
    <div style='background:linear-gradient(135deg,#1d3557,#457b9d);
                border-radius:12px;padding:20px 26px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>👥 Faculty & User Management</h2>
      <p style='color:#a8dadc;margin:4px 0 0'>
        Add faculty → Assign subjects → Track uploads & student data
      </p>
    </div>
    """, unsafe_allow_html=True)

    tab_add, tab_overview, tab_assign = st.tabs([
        "➕ Add Faculty / User",
        "👨‍🏫 Faculty Overview",
        "📚 Subject Assignments",
    ])

    # ══════════════════════════════════════════════════════════════════════
    # TAB 1 — ADD FACULTY / USER
    # ══════════════════════════════════════════════════════════════════════
    with tab_add:
        # ── How Faculty Login section ─────────────────────────────────────
        st.markdown("""
        <div style='background:linear-gradient(135deg,#e8f4fd,#cce5ff);
                    border-radius:12px;padding:18px 22px;margin-bottom:20px;
                    border-left:5px solid #0077b6'>
          <div style='font-size:1rem;font-weight:700;color:#1d3557;margin-bottom:8px'>
            ℹ️ How Faculty Login Works
          </div>
          <ol style='margin:0;padding-left:20px;color:#444;font-size:0.9rem;line-height:1.8'>
            <li><b>Admin creates</b> a faculty account (below) with a username &amp; password</li>
            <li><b>Admin shares</b> the credentials with the faculty member</li>
            <li>Faculty goes to <b>localhost:8501</b> → <b>Staff Login</b> tab</li>
            <li>Faculty enters their <b>username &amp; password</b></li>
            <li>Faculty <b>selects their department</b> (Step 2 of login)</li>
            <li>Faculty sees only <b>their department's data</b></li>
          </ol>
        </div>
        """, unsafe_allow_html=True)

        st.markdown("### ➕ Create Faculty / Admin Account")
        depts = all_dept_names()

        with st.form("add_user_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Account Details**")
                nu  = st.text_input("Username *",
                                    placeholder="e.g. jbaxi  (faculty will use this to login)")
                nn  = st.text_input("Full Name *", placeholder="e.g. Dr. Jinal Baxi")
                ne  = st.text_input("Email *", placeholder="jbaxi@ljuniversity.ac.in")
            with col2:
                st.markdown("**Role & Access**")
                np_ = st.text_input("Password *",
                                    placeholder="Create a password — share with faculty",
                                    help="Admin sets this password and gives it to the faculty member")
                nr  = st.selectbox("Role *", [
                    "faculty", "coordinator", "admin",
                ], format_func=lambda x: {
                    "faculty"    : "👨‍🏫 Faculty — sees own dept/subject data only",
                    "coordinator": "🎓 Coordinator — like faculty with broader view",
                    "admin"      : "🔑 Dept Admin — manages one department",
                }[x])
                nd  = st.selectbox("Department *", depts if depts else ["MCA"],
                                   help="Faculty will be locked to this department after login")

            st.markdown("---")
            st.caption("★ Fields marked * are required. "
                       "The username and password you enter here must be shared with the faculty member.")
            add_btn = st.form_submit_button("✅ Create Account",
                                            use_container_width=True,
                                            type="primary")

        # Show credential card OUTSIDE the form (so it stays visible)
        if 'last_created_user' not in st.session_state:
            st.session_state.last_created_user = None

        if add_btn:
            if not all([nu.strip(), nn.strip(), ne.strip(), np_.strip()]):
                st.error("All fields marked * are required.")
            elif len(np_) < 4:
                st.error("Password must be at least 4 characters.")
            else:
                ok, msg = add_user(nu.strip(), np_, nn.strip(), ne.strip(), nr, nd)
                if ok:
                    st.session_state.last_created_user = {
                        'name': nn.strip(), 'username': nu.strip(),
                        'password': np_, 'role': nr, 'dept': nd
                    }
                    st.rerun()
                else:
                    st.error(msg)

        # Credential card
        lcu = st.session_state.get('last_created_user')
        if lcu:
            st.markdown(f"""
            <div style='background:linear-gradient(135deg,#d4edda,#c3e6cb);
                        border-radius:14px;padding:22px 28px;
                        border:2px solid #28a745;margin-bottom:20px'>
              <div style='font-size:1.1rem;font-weight:800;color:#155724;margin-bottom:12px'>
                ✅ Account Created — Share these login credentials with the faculty member:
              </div>
              <div style='display:grid;grid-template-columns:1fr 1fr;gap:12px'>
                <div style='background:white;border-radius:10px;padding:14px'>
                  <div style='font-size:0.75rem;color:#888;text-transform:uppercase;
                              letter-spacing:1px'>Faculty Name</div>
                  <div style='font-size:1.1rem;font-weight:700;color:#1d3557'>
                    {lcu['name']}
                  </div>
                </div>
                <div style='background:white;border-radius:10px;padding:14px'>
                  <div style='font-size:0.75rem;color:#888;text-transform:uppercase;
                              letter-spacing:1px'>Department</div>
                  <div style='font-size:1.1rem;font-weight:700;color:#1d3557'>
                    {lcu['dept']}
                  </div>
                </div>
                <div style='background:#fff3cd;border-radius:10px;padding:14px;
                            border-left:4px solid #ffc107'>
                  <div style='font-size:0.75rem;color:#856404;text-transform:uppercase;
                              letter-spacing:1px'>Login URL</div>
                  <div style='font-size:0.95rem;font-weight:700;color:#1d3557'>
                    http://localhost:8501
                  </div>
                </div>
                <div style='background:#fff3cd;border-radius:10px;padding:14px;
                            border-left:4px solid #ffc107'>
                  <div style='font-size:0.75rem;color:#856404;text-transform:uppercase;
                              letter-spacing:1px'>Role</div>
                  <div style='font-size:0.95rem;font-weight:700;color:#1d3557'>
                    {lcu['role'].title()}
                  </div>
                </div>
                <div style='background:#cce5ff;border-radius:10px;padding:14px;
                            border-left:4px solid #004085'>
                  <div style='font-size:0.75rem;color:#004085;text-transform:uppercase;
                              letter-spacing:1px'>Username</div>
                  <div style='font-size:1.3rem;font-weight:800;color:#004085;
                              font-family:monospace'>
                    {lcu['username']}
                  </div>
                </div>
                <div style='background:#cce5ff;border-radius:10px;padding:14px;
                            border-left:4px solid #004085'>
                  <div style='font-size:0.75rem;color:#004085;text-transform:uppercase;
                              letter-spacing:1px'>Password</div>
                  <div style='font-size:1.3rem;font-weight:800;color:#004085;
                              font-family:monospace'>
                    {lcu['password']}
                  </div>
                </div>
              </div>
              <div style='margin-top:14px;font-size:0.82rem;color:#155724'>
                📌 Steps for faculty: Open the URL → click <b>Staff Login</b> tab →
                enter username &amp; password → select department → login.
              </div>
            </div>
            """, unsafe_allow_html=True)
            if st.button("✖ Dismiss", key="dismiss_cred_card"):
                st.session_state.last_created_user = None
                st.rerun()

        st.markdown("---")

        # ── All Users table + Reset Password / Disable ────────────────────
        st.markdown("### 📋 All Users & Actions")
        users = get_all_users()
        if users:
            for u in users:
                if u['username'] == 'admin':
                    continue   # don't show super-admin row
                role_icon = {"faculty":"👨‍🏫","coordinator":"🎓","admin":"🔑"}.get(u['role'],"👤")
                active_badge = "🟢 Active" if u['is_active'] else "🔴 Disabled"
                with st.expander(
                    f"{role_icon} {u['full_name']}  ·  {u['username']}  ·  "
                    f"{u['department']}  ·  {active_badge}",
                    expanded=False
                ):
                    ec1, ec2, ec3 = st.columns([2, 2, 1])
                    ec1.markdown(f"**Email:** {u['email']}")
                    ec2.markdown(f"**Role:** {u['role'].title()} | **Dept:** {u['department']}")

                    # Reset Password
                    with st.form(f"reset_pw_{u['id']}", clear_on_submit=True):
                        new_pw = st.text_input("New Password",
                                               placeholder="Enter new password",
                                               key=f"npw_{u['id']}")
                        rc1, rc2 = st.columns(2)
                        reset_btn = rc1.form_submit_button("🔑 Reset Password",
                                                            type="primary",
                                                            use_container_width=True)
                        if reset_btn:
                            if not new_pw.strip():
                                st.error("Enter a new password.")
                            elif len(new_pw) < 4:
                                st.error("Minimum 4 characters.")
                            else:
                                ok, msg = reset_user_password(u['id'], new_pw.strip())
                                if ok:
                                    st.success(f"✅ Password reset. New password: `{new_pw}`")
                                else:
                                    st.error(msg)

                    # Enable / Disable account
                    if u['is_active']:
                        if st.button(f"🔴 Disable Account",
                                     key=f"dis_{u['id']}", type="secondary"):
                            toggle_user_active(u['id'], False)
                            st.warning(f"{u['full_name']}'s account disabled.")
                            st.rerun()
                    else:
                        if st.button(f"🟢 Enable Account",
                                     key=f"ena_{u['id']}", type="primary"):
                            toggle_user_active(u['id'], True)
                            st.success(f"{u['full_name']}'s account enabled.")
                            st.rerun()
        else:
            st.info("No users found.")

    # ══════════════════════════════════════════════════════════════════════
    # TAB 2 — FACULTY OVERVIEW (admin sees all faculty data)
    # ══════════════════════════════════════════════════════════════════════
    with tab_overview:
        st.markdown("### 👨‍🏫 Faculty Overview")
        st.caption("Admin view: see every faculty member, their assigned subjects, "
                   "uploads done, and at-risk student count.")

        faculty_list = get_faculty_list()
        if not faculty_list:
            st.warning("No faculty found. Add faculty in the **Add Faculty / User** tab.")
        else:
            all_assignments = get_all_faculty_assignments()
            all_uploads     = get_all_uploads()

            # Filter selector
            is_super, scope_dept = get_scope()
            if is_super:
                fac_dept_filter = st.selectbox(
                    "Filter by Department",
                    ["All"] + all_dept_names(),
                    key="fac_ov_dept"
                )
                if fac_dept_filter != "All":
                    faculty_list = [f for f in faculty_list
                                    if f['department'] == fac_dept_filter]
            else:
                faculty_list = [f for f in faculty_list
                                if f['department'] == scope_dept]

            for fac in faculty_list:
                fid  = fac['id']
                # assignments for this faculty
                fac_assigns = [a for a in all_assignments if a.get('faculty_id') == fid
                               or a.get('username') == fac['username']]
                # uploads by this faculty
                fac_uploads = [u for u in all_uploads if u.get('uploaded_by') == fid]
                n_assign = len(fac_assigns)
                n_upload = len(fac_uploads)

                with st.expander(
                    f"👨‍🏫 {fac['full_name']}  ·  {fac['department']}  ·  "
                    f"{n_assign} subject(s) assigned  ·  {n_upload} upload(s)",
                    expanded=False
                ):
                    i1, i2, i3, i4 = st.columns(4)
                    i1.metric("Role",       fac['role'].title())
                    i2.metric("Department", fac['department'])
                    i3.metric("Subjects",   n_assign)
                    i4.metric("Uploads",    n_upload)

                    if fac_assigns:
                        st.markdown("**📚 Assigned Subjects:**")
                        adf = pd.DataFrame([{
                            'Subject'  : a['subject_name'],
                            'Dept'     : a['department'],
                            'Semester' : a['semester'],
                            'Division' : a['division'],
                        } for a in fac_assigns])
                        st.dataframe(adf, use_container_width=True,
                                     hide_index=True)
                    else:
                        st.info("No subjects assigned yet.")

                    if fac_uploads:
                        st.markdown("**📤 Recent Uploads:**")
                        udf = pd.DataFrame([{
                            'File'      : u['file_name'],
                            'Dept'      : u['department'],
                            'Division'  : u['division'],
                            'Semester'  : u['semester'],
                            'Students'  : u['total_students'],
                            'Uploaded'  : u['uploaded_at'][:16],
                        } for u in fac_uploads[:5]])
                        st.dataframe(udf, use_container_width=True, hide_index=True)

                    st.caption(f"Username: `{fac['username']}` | "
                               f"Email: {fac['email']}")

    # ══════════════════════════════════════════════════════════════════════
    # TAB 3 — SUBJECT ASSIGNMENTS
    # ══════════════════════════════════════════════════════════════════════
    with tab_assign:
        st.markdown("### 📚 Assign Subjects to Faculty")
        st.info("Assign which subjects, divisions, and semesters each faculty can "
                "upload attendance for and view data on.")

        faculty_list = get_faculty_list()
        if not faculty_list:
            st.warning("No faculty users found. Create faculty in the first tab.")
            return

        with st.form("assign_subj_form", clear_on_submit=True):
            st.markdown("#### Select Faculty & Subject")
            r1c1, r1c2 = st.columns(2)
            fac_opts = {
                f"👨‍🏫 {f['full_name']}  ({f['username']}) — {f['department']}": f['id']
                for f in faculty_list
            }
            sel_fac   = r1c1.selectbox("Faculty Member", list(fac_opts.keys()))
            subj_name = r1c2.text_input("Subject Name *",
                                        placeholder="e.g. Python Programming")

            st.markdown("#### Scope (Department → Semester → Division)")
            r2c1, r2c2, r2c3 = st.columns(3)
            dept_name = r2c1.selectbox("Department", all_dept_names(),
                                        key="assign_dept")
            _asn_sems = dept_semesters(dept_name)
            _sem_labels = [f"Sem {s}" for s in _asn_sems] if _asn_sems else ["Sem 1"]
            sem_val   = r2c2.selectbox("Semester", _sem_labels, key="assign_sem")
            _asn_divs = dept_divisions(dept_name)
            div_val   = r2c3.selectbox("Division",
                                        _asn_divs if _asn_divs else ["A"],
                                        key="assign_div")

            submitted = st.form_submit_button("➕ Assign Subject",
                                              use_container_width=True,
                                              type="primary")
            if submitted:
                if not subj_name.strip():
                    st.error("Subject name is required.")
                else:
                    fac_id = fac_opts[sel_fac]
                    ok, msg = assign_subject_to_faculty(
                        fac_id, subj_name.strip(), dept_name, sem_val, div_val
                    )
                    if ok:
                        st.success(f"✅ '{subj_name}' → {sel_fac.split('(')[0].strip()}")
                    else:
                        st.error(msg)

        st.markdown("---")
        st.markdown("### 📋 All Current Assignments")

        all_assignments = get_all_faculty_assignments()
        if not all_assignments:
            st.info("No assignments yet. Use the form above.")
        else:
            # Filter by faculty
            fac_filter_opts = ["All Faculty"] + list({
                a['faculty_name'] for a in all_assignments
            })
            fac_filter = st.selectbox("Filter by Faculty",
                                       fac_filter_opts, key="assign_fac_filter")
            shown = all_assignments if fac_filter == "All Faculty" else [
                a for a in all_assignments if a['faculty_name'] == fac_filter
            ]
            assign_df = pd.DataFrame([{
                'ID'      : a['id'],
                'Faculty' : a['faculty_name'],
                'Subject' : a['subject_name'],
                'Dept'    : a['department'],
                'Semester': a['semester'],
                'Division': a['division'],
            } for a in shown])
            st.dataframe(assign_df, use_container_width=True, hide_index=True)

            with st.expander("🗑️ Remove an Assignment"):
                del_opts = {
                    f"#{a['id']} — {a['faculty_name']} | {a['subject_name']} "
                    f"| {a['department']} {a['semester']} Div-{a['division']}": a['id']
                    for a in shown
                }
                if del_opts:
                    del_sel = st.selectbox("Select to remove", list(del_opts.keys()),
                                           key="del_assign_sel")
                    if st.button("🗑️ Remove Assignment", key="del_assign_btn",
                                 type="secondary"):
                        remove_faculty_subject(del_opts[del_sel])
                        st.success("Assignment removed.")
                        st.rerun()


# ── ADMIN PAGE: WEEKLY REPORT ────────────────────────────────────────────────
def admin_weekly_report():
    st.markdown("""
    <div style='background:linear-gradient(135deg,#0077b6,#00b4d8);
                border-radius:12px;padding:20px 26px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>📅 Weekly Attendance Report</h2>
      <p style='color:#caf0f8;margin:4px 0 0'>
        Save a snapshot each week and track trends over the semester.
      </p>
    </div>
    """, unsafe_allow_html=True)

    user = st.session_state.user
    analyzed = st.session_state.get('analyzed')

    tab_gen, tab_history, tab_trend = st.tabs([
        "➕ Generate Weekly Snapshot",
        "📋 Snapshot History",
        "📈 Attendance Trend",
    ])

    # ── TAB 1: GENERATE ─────────────────────────────────────────────────────
    with tab_gen:
        st.markdown("### Save This Week's Attendance Snapshot")

        if not analyzed:
            st.info("Upload & analyze attendance first (📤 Upload & Analyze), "
                    "then come here to save the weekly snapshot.")
            return

        stats = st.session_state.get('division_stats', {})

        # Pre-fill from session
        c1, c2, c3 = st.columns(3)
        with c1:
            snap_dept = st.text_input("Department",
                                      value=user.get('department','MCA'))
            snap_div  = st.text_input("Division", placeholder="B")
            snap_sem  = st.text_input("Semester", placeholder="Sem 3 (Odd 2025)")
        with c2:
            snap_week  = st.text_input("Week Label",
                                        placeholder="Week 1 / Week 8 / Mid-Sem")
            snap_start = st.text_input("Week Start Date", placeholder="2025-08-01")
            snap_end   = st.text_input("Week End Date",   placeholder="2025-08-07")
        with c3:
            snap_notes = st.text_area("Notes (optional)",
                                       placeholder="After first internal exam...",
                                       height=100)

        high = sum(1 for s in analyzed if s['risk_level']=='High Risk')
        warn = sum(1 for s in analyzed if s['risk_level']=='Warning')
        safe = sum(1 for s in analyzed if s['risk_level']=='Safe')
        avg  = stats.get('avg_overall_pct', 0)

        st.markdown("---")
        st.markdown("#### 📊 Snapshot Preview")
        p1,p2,p3,p4,p5 = st.columns(5)
        p1.metric("Total Students",  len(analyzed))
        p2.metric("Division Avg",    f"{avg}%")
        p3.metric("🔴 High Risk",     high)
        p4.metric("🟡 Warning",       warn)
        p5.metric("🟢 Safe",          safe)

        if st.button("💾 Save Weekly Snapshot", type="primary",
                     use_container_width=True):
            if not snap_week.strip():
                st.error("Week label is required (e.g. 'Week 3')")
            else:
                uid = st.session_state.get('upload_id')
                save_weekly_report(
                    department    = snap_dept,
                    division      = snap_div,
                    semester      = snap_sem,
                    week_label    = snap_week.strip(),
                    week_start    = snap_start,
                    week_end      = snap_end,
                    upload_id     = uid,
                    total_students= len(analyzed),
                    high_risk     = high,
                    warning       = warn,
                    safe          = safe,
                    avg_pct       = avg,
                    generated_by  = user['id'],
                    notes         = snap_notes,
                )
                st.success(f"✅ Weekly snapshot '{snap_week}' saved successfully!")

                # Professional report cover
                st.markdown("---")
                st.markdown(f"""
                <div style='background:linear-gradient(135deg,#0077b6,#00b4d8);
                            border-radius:12px;padding:20px 28px;margin-bottom:16px;
                            color:white'>
                  <div style='font-size:1.4rem;font-weight:800;margin-bottom:6px'>
                    📅 Weekly Attendance Report
                  </div>
                  <table style='font-size:0.9rem;color:#caf0f8;border-collapse:collapse'>
                    <tr><td style='padding:2px 20px 2px 0'><b>University</b></td>
                        <td>LJ University</td></tr>
                    <tr><td><b>Department</b></td><td>{snap_dept}</td></tr>
                    <tr><td><b>Division</b></td><td>{snap_div}</td></tr>
                    <tr><td><b>Semester</b></td><td>{snap_sem}</td></tr>
                    <tr><td><b>Report Period</b></td>
                        <td>{snap_week} ({snap_start} – {snap_end})</td></tr>
                    <tr><td><b>Generated On</b></td>
                        <td>{datetime.now().strftime('%d %B %Y %H:%M')}</td></tr>
                    <tr><td><b>Generated By</b></td><td>{user['full_name']}</td></tr>
                  </table>
                </div>
                """, unsafe_allow_html=True)
                st.balloons()

    # ── TAB 2: HISTORY ──────────────────────────────────────────────────────
    with tab_history:
        st.markdown("### 📋 All Weekly Snapshots")

        dept_scope = admin_dept_scope() if is_super_admin() else user.get('department')

        fc1, fc2 = st.columns(2)
        with fc1:
            filt_dept = st.text_input("Filter by Department",
                                       value=dept_scope or '',
                                       placeholder="MCA")
        with fc2:
            filt_div = st.text_input("Filter by Division", placeholder="B")

        weekly = get_weekly_reports(
            department = filt_dept.strip() or None,
            division   = filt_div.strip() or None,
        )

        if not weekly:
            st.info("No weekly snapshots saved yet.")
        else:
            for w in weekly:
                bg    = "#fff0f0" if w['avg_attendance'] < 60 else \
                        "#fff8e1" if w['avg_attendance'] < 75 else "#f0fff4"
                color = "#d00000" if w['avg_attendance'] < 60 else \
                        "#856404" if w['avg_attendance'] < 75 else "#2d6a4f"
                st.markdown(f"""
                <div style='background:{bg};border-left:5px solid {color};
                            border-radius:10px;padding:14px 18px;margin-bottom:10px'>
                  <div style='display:flex;justify-content:space-between;align-items:center'>
                    <div>
                      <b style='font-size:1rem;color:#1d3557'>
                        📅 {w['week_label']}
                      </b>
                      &nbsp;|&nbsp;
                      <span style='font-size:0.85rem;color:#555'>
                        {w['department']} | Div {w['division']} | {w['semester']}
                      </span>
                    </div>
                    <b style='font-size:1.2rem;color:{color}'>
                      {w['avg_attendance']}% avg
                    </b>
                  </div>
                  <div style='font-size:0.83rem;color:#666;margin-top:8px'>
                    👨‍🎓 {w['total_students']} students &nbsp;|&nbsp;
                    🔴 {w['high_risk_count']} high risk &nbsp;|&nbsp;
                    🟡 {w['warning_count']} warning &nbsp;|&nbsp;
                    🟢 {w['safe_count']} safe &nbsp;|&nbsp;
                    📆 {(w.get('week_start_date') or '?')} – {(w.get('week_end_date') or '?')} &nbsp;|&nbsp;
                    By: {w.get('generated_by_name','—')}
                  </div>
                  {f"<div style='font-size:0.8rem;color:#888;margin-top:4px'>📝 {w['notes']}</div>" if w.get('notes') else ""}
                </div>
                """, unsafe_allow_html=True)

            # Export
            exp_df = pd.DataFrame([{
                'Week'         : w['week_label'],
                'Department'   : w['department'],
                'Division'     : w['division'],
                'Semester'     : w['semester'],
                'Start Date'   : w.get('week_start_date',''),
                'End Date'     : w.get('week_end_date',''),
                'Total Students': w['total_students'],
                'High Risk'    : w['high_risk_count'],
                'Warning'      : w['warning_count'],
                'Safe'         : w['safe_count'],
                'Avg Attendance%': w['avg_attendance'],
                'Generated At' : (w.get('generated_at','') or '')[:16],
                'By'           : w.get('generated_by_name',''),
                'Notes'        : w.get('notes',''),
            } for w in weekly])
            csv = exp_df.to_csv(index=False).encode('utf-8')
            st.download_button("📥 Download Weekly History (CSV)", csv,
                               "weekly_reports.csv", "text/csv")

    # ── TAB 3: TREND CHART ───────────────────────────────────────────────────
    with tab_trend:
        st.markdown("### 📈 Attendance Trend Across Weeks")

        t1, t2, t3 = st.columns(3)
        with t1:
            tr_dept = st.text_input("Department", placeholder="MCA", key="tr_dept")
        with t2:
            tr_div  = st.text_input("Division",   placeholder="B",   key="tr_div")
        with t3:
            tr_sem  = st.text_input("Semester",   placeholder="Sem 3 (Odd 2025)",
                                    key="tr_sem")

        if st.button("📈 Load Trend", key="load_trend_btn"):
            trend = get_attendance_trend(tr_dept.strip(), tr_div.strip(), tr_sem.strip())
            if not trend:
                st.warning("No weekly data found for these filters. "
                           "Save weekly snapshots first.")
            else:
                trend_df = pd.DataFrame(trend)

                # Line chart — avg attendance over weeks
                st.markdown("#### Division Average Attendance Over Time")
                chart_df = trend_df[['week_label','avg_attendance']].set_index('week_label')
                chart_df.columns = ['Avg Attendance %']
                st.line_chart(chart_df)

                # Stacked bar — risk composition
                st.markdown("#### Risk Composition per Week")
                risk_df = trend_df[['week_label','high_risk_count',
                                     'warning_count','safe_count']].set_index('week_label')
                risk_df.columns = ['High Risk','Warning','Safe']
                st.bar_chart(risk_df)

                # Trend direction
                if len(trend) >= 2:
                    first_avg = trend[0]['avg_attendance']
                    last_avg  = trend[-1]['avg_attendance']
                    delta     = round(last_avg - first_avg, 1)
                    if delta > 0:
                        st.success(f"📈 Attendance has **improved by {delta}%** "
                                   f"since {trend[0]['week_label']}.")
                    elif delta < 0:
                        st.error(f"📉 Attendance has **dropped by {abs(delta)}%** "
                                 f"since {trend[0]['week_label']}. Intervention needed!")
                    else:
                        st.info("Attendance is stable across weeks.")


# ── ADMIN PAGE: END-SEM REPORT ────────────────────────────────────────────────
def admin_semester_report():
    st.markdown("""
    <div style='background:linear-gradient(135deg,#7b2d8b,#c77dff);
                border-radius:12px;padding:20px 26px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>📋 End-Semester Report</h2>
      <p style='color:#e9d8fd;margin:4px 0 0'>
        Final attendance eligibility report — who can appear for exams?
      </p>
    </div>
    """, unsafe_allow_html=True)

    user = st.session_state.user

    tab_gen, tab_saved = st.tabs(["📋 Generate Report", "📁 Saved Reports"])

    # ── TAB 1: GENERATE ─────────────────────────────────────────────────────
    with tab_gen:
        st.markdown("### Generate End-Semester Report")
        st.info("This pulls the **latest** attendance data for a dept+division+semester "
                "and generates the final eligibility list.")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            rpt_dept  = st.selectbox("Department", all_dept_names(), key="rpt_dept")
        with c2:
            _rpt_divs = dept_divisions(rpt_dept)
            rpt_div   = st.selectbox("Division",
                                      _rpt_divs if _rpt_divs else ["A"],
                                      key="rpt_div")
        with c3:
            _rpt_sems = dept_semesters(rpt_dept)
            _rpt_sem_labels = [f"Sem {s}" for s in _rpt_sems] if _rpt_sems else ["Sem 1"]
            rpt_sem   = st.selectbox("Semester", _rpt_sem_labels, key="rpt_sem")
        with c4:
            rpt_cycle = st.selectbox("Academic Cycle",
                                      ["Odd 2025","Even 2025","Odd 2026","Even 2026"],
                                      key="rpt_cycle")

        rpt_title = st.text_input("Report Title",
                                   value=f"End-Sem Report — {rpt_dept} | Div {rpt_div} | {rpt_sem} ({rpt_cycle})")
        rpt_notes = st.text_area("Additional Notes", placeholder="Remarks for exam controller...",
                                  height=80)

        if st.button("📋 Generate Report", type="primary", use_container_width=True):
            sem_label = f"{rpt_sem} ({rpt_cycle})"
            students, subject_avgs = get_final_student_list(rpt_dept, rpt_div, sem_label)

            if not students:
                st.error("No data found for this department+division+semester. "
                         "Please upload attendance data first.")
                return

            # Classify
            eligible   = [s for s in students if s['total_pct'] >= 75]
            detained   = [s for s in students if s['total_pct'] < 75]
            borderline = [s for s in students if 75 <= s['total_pct'] < 80]
            avg_pct    = round(sum(s['total_pct'] for s in students)/len(students), 2)

            # Save to DB
            save_semester_report(
                report_title     = rpt_title,
                department       = rpt_dept,
                division         = rpt_div,
                semester         = sem_label,
                academic_year    = rpt_cycle,
                total            = len(students),
                eligible         = len(eligible),
                detained         = len(detained),
                borderline       = len(borderline),
                avg_pct          = avg_pct,
                generated_by     = user['id'],
                notes            = rpt_notes,
            )

            # ── Display ──────────────────────────────────────────────────────
            st.markdown("---")
            # Professional report cover
            st.markdown(f"""
            <div style='background:linear-gradient(135deg,#7b2d8b,#c77dff);
                        border-radius:12px;padding:22px 30px;margin-bottom:16px;color:white'>
              <div style='font-size:1.5rem;font-weight:800;margin-bottom:8px'>
                📋 {rpt_title}
              </div>
              <table style='font-size:0.9rem;color:#e9d8fd;border-collapse:collapse'>
                <tr><td style='padding:2px 24px 2px 0'><b>University</b></td>
                    <td>LJ University</td></tr>
                <tr><td><b>Department</b></td><td>{rpt_dept}</td></tr>
                <tr><td><b>Division</b></td><td>{rpt_div}</td></tr>
                <tr><td><b>Semester</b></td><td>{sem_label}</td></tr>
                <tr><td><b>Report Type</b></td>
                    <td>End-Semester Attendance Eligibility Report</td></tr>
                <tr><td><b>Generated On</b></td>
                    <td>{datetime.now().strftime('%d %B %Y %H:%M')}</td></tr>
                <tr><td><b>Generated By</b></td><td>{user['full_name']}</td></tr>
              </table>
            </div>
            """, unsafe_allow_html=True)

            # Summary cards
            st.markdown("### 📊 Summary")
            s1,s2,s3,s4,s5 = st.columns(5)
            s1.metric("Total Students",      len(students))
            s2.metric("Division Avg",         f"{avg_pct}%")
            s3.metric("✅ Eligible (≥75%)",    len(eligible),
                      delta=f"{round(len(eligible)/len(students)*100)}%")
            s4.metric("❌ Detained (<75%)",    len(detained),
                      delta=f"-{round(len(detained)/len(students)*100)}%",
                      delta_color="inverse")
            s5.metric("⚠️ Borderline (75–80%)", len(borderline))

            # Visual bar
            pct_eligible = round(len(eligible)/len(students)*100)
            st.markdown(f"""
            <div style='background:#eee;border-radius:10px;height:32px;margin:10px 0'>
              <div style='background:linear-gradient(to right, #2d6a4f {pct_eligible}%,
                          #f48c06 {pct_eligible}% {pct_eligible + round(len(borderline)/len(students)*100)}%,
                          #d00000 {pct_eligible + round(len(borderline)/len(students)*100)}%);
                          height:32px;border-radius:10px;display:flex;align-items:center;
                          padding-left:12px;color:white;font-weight:700;font-size:0.9rem'>
                ✅ {pct_eligible}% Eligible &nbsp;|&nbsp;
                ⚠️ {round(len(borderline)/len(students)*100)}% Borderline &nbsp;|&nbsp;
                ❌ {round(len(detained)/len(students)*100)}% Detained
              </div>
            </div>
            """, unsafe_allow_html=True)

            st.markdown("---")

            # ── DETAINED LIST ────────────────────────────────────────────────
            st.markdown("### ❌ Detained Students (Below 75%)")
            if detained:
                det_df = pd.DataFrame([{
                    'Adm No'        : s['adm_no'],
                    'Student Name'  : (s.get('student_name') or '').title(),
                    'Attendance %'  : float(s['total_pct']),
                    'Risk Score'    : int(s['risk_score']),
                    'Risk Level'    : risk_icon(s['risk_level'])+' '+s['risk_level'],
                    'Worst Subject' : (s.get('worst_subject') or '')[:35],
                    'Recommendation': (s.get('recommendation') or '')[:60],
                } for s in sorted(detained, key=lambda x: x['total_pct'])])
                st.dataframe(det_df, use_container_width=True, hide_index=True,
                    column_config={
                        "Attendance %" : st.column_config.ProgressColumn(
                            format="%.1f%%", min_value=0, max_value=100),
                        "Risk Score"   : st.column_config.ProgressColumn(
                            format="%d",   min_value=0, max_value=100),
                    })
            else:
                st.success("🎉 No students detained! All above 75%.")

            # ── BORDERLINE LIST ──────────────────────────────────────────────
            if borderline:
                st.markdown("### ⚠️ Borderline Students (75–80%) — Monitor Closely")
                bd_df = pd.DataFrame([{
                    'Adm No'      : s['adm_no'],
                    'Student Name': (s.get('student_name') or '').title(),
                    'Attendance %': float(s['total_pct']),
                    'Margin'      : f"+{round(s['total_pct']-75,1)}%",
                } for s in sorted(borderline, key=lambda x: x['total_pct'])])
                st.dataframe(bd_df, use_container_width=True, hide_index=True,
                    column_config={
                        "Attendance %": st.column_config.ProgressColumn(
                            format="%.1f%%", min_value=0, max_value=100),
                    })

            # ── ELIGIBLE LIST ────────────────────────────────────────────────
            st.markdown("### ✅ Eligible Students (≥75%)")
            elig_df = pd.DataFrame([{
                'Adm No'      : s['adm_no'],
                'Student Name': (s.get('student_name') or '').title(),
                'Attendance %': float(s['total_pct']),
                'Risk Level'  : s.get('risk_level','Safe'),
            } for s in sorted(eligible, key=lambda x: -x['total_pct'])])
            st.dataframe(elig_df, use_container_width=True, hide_index=True,
                column_config={
                    "Attendance %": st.column_config.ProgressColumn(
                        format="%.1f%%", min_value=0, max_value=100),
                })

            # ── SUBJECT AVERAGES ─────────────────────────────────────────────
            if subject_avgs:
                st.markdown("---")
                st.markdown("### 📚 Subject-wise Final Averages")
                sub_df = pd.DataFrame([{
                    'Subject'            : s['subject_name'][:45],
                    'Class Average %'    : round(float(s['avg_pct']),1),
                    'Students Enrolled'  : s['student_count'],
                    'Below 75%'          : s['below_threshold'],
                    'Status'             : ("🔴 Problem" if s['avg_pct']<60
                                            else "🟡 Watch" if s['avg_pct']<75
                                            else "🟢 Good"),
                } for s in subject_avgs])
                st.dataframe(sub_df, use_container_width=True, hide_index=True,
                    column_config={
                        "Class Average %": st.column_config.ProgressColumn(
                            format="%.1f%%", min_value=0, max_value=100),
                    })

            # ── EXCEL EXPORT ─────────────────────────────────────────────────
            st.markdown("---")
            st.markdown("### 📥 Download Full Report (Excel)")

            import io
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                # Sheet 0: Report Cover
                cover_df = pd.DataFrame([
                    {'Field': 'University',        'Value': 'LJ University'},
                    {'Field': 'Department',         'Value': rpt_dept},
                    {'Field': 'Division',           'Value': rpt_div},
                    {'Field': 'Semester',           'Value': sem_label},
                    {'Field': 'Academic Cycle',     'Value': rpt_cycle},
                    {'Field': 'Report Type',        'Value': 'End-Semester Attendance Eligibility Report'},
                    {'Field': 'Report Title',       'Value': rpt_title},
                    {'Field': 'Generated On',       'Value': datetime.now().strftime('%d %B %Y %H:%M')},
                    {'Field': 'Generated By',       'Value': user['full_name']},
                ])
                cover_df.to_excel(writer, sheet_name='Report Cover', index=False)

                # Sheet 1: Summary
                summary_df = pd.DataFrame([{
                    'Field': k, 'Value': v
                } for k,v in {
                    'Report Title'       : rpt_title,
                    'Department'         : rpt_dept,
                    'Division'           : rpt_div,
                    'Semester'           : sem_label,
                    'Generated On'       : datetime.now().strftime('%d %B %Y %H:%M'),
                    'Generated By'       : user['full_name'],
                    'Total Students'     : len(students),
                    'Division Average %' : avg_pct,
                    'Eligible (≥75%)'    : len(eligible),
                    'Detained (<75%)'    : len(detained),
                    'Borderline (75-80%)': len(borderline),
                    'Notes'              : rpt_notes,
                }.items()])
                summary_df.to_excel(writer, sheet_name='Summary', index=False)

                # Sheet 2: All Students
                all_df = pd.DataFrame([{
                    'Adm No'       : s['adm_no'],
                    'Name'         : (s.get('student_name') or '').title(),
                    'Attendance %' : round(float(s['total_pct']),1),
                    'Risk Level'   : s.get('risk_level',''),
                    'Risk Score'   : s.get('risk_score',0),
                    'Status'       : 'Eligible' if s['total_pct']>=75 else 'Detained',
                    'Worst Subject': s.get('worst_subject',''),
                    'Recommendation': s.get('recommendation',''),
                } for s in sorted(students, key=lambda x: x['total_pct'])])
                all_df.to_excel(writer, sheet_name='All Students', index=False)

                # Sheet 3: Detained
                if detained:
                    det_xls = pd.DataFrame([{
                        'Adm No'       : s['adm_no'],
                        'Name'         : (s.get('student_name') or '').title(),
                        'Attendance %' : round(float(s['total_pct']),1),
                        'Shortfall'    : round(75 - float(s['total_pct']),1),
                    } for s in sorted(detained, key=lambda x: x['total_pct'])])
                    det_xls.to_excel(writer, sheet_name='Detained', index=False)

                # Sheet 4: Eligible
                elig_xls = pd.DataFrame([{
                    'Adm No'       : s['adm_no'],
                    'Name'         : (s.get('student_name') or '').title(),
                    'Attendance %' : round(float(s['total_pct']),1),
                } for s in sorted(eligible, key=lambda x: -x['total_pct'])])
                elig_xls.to_excel(writer, sheet_name='Eligible', index=False)

                # Sheet 5: Subject Averages
                if subject_avgs:
                    sub_xls = pd.DataFrame([{
                        'Subject'     : s['subject_name'],
                        'Avg %'       : round(float(s['avg_pct']),1),
                        'Enrolled'    : s['student_count'],
                        'Below 75%'   : s['below_threshold'],
                    } for s in subject_avgs])
                    sub_xls.to_excel(writer, sheet_name='Subject Averages', index=False)

            buf.seek(0)
            fname = f"EndSem_{rpt_dept}_Div{rpt_div}_{rpt_sem.replace(' ','')}.xlsx"
            st.download_button(
                "📥 Download Full Excel Report",
                data       = buf.getvalue(),
                file_name  = fname,
                mime       = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
            st.success(f"✅ Report saved to database and ready for download!")

    # ── TAB 2: SAVED REPORTS ─────────────────────────────────────────────────
    with tab_saved:
        st.markdown("### 📁 Previously Generated End-Sem Reports")

        dept_scope = admin_dept_scope() if is_super_admin() else user.get('department')
        saved = get_semester_reports(department=dept_scope)

        if not saved:
            st.info("No end-semester reports generated yet.")
        else:
            for r in saved:
                pct_e = round(r['eligible_count']/r['total_students']*100) if r['total_students'] else 0
                pct_d = round(r['detained_count']/r['total_students']*100) if r['total_students'] else 0

                col_bg = "#f0fff4" if r['detained_count'] == 0 else \
                         "#fff8e1" if pct_d < 20 else "#fff0f0"
                col_bd = "#2d6a4f" if r['detained_count'] == 0 else \
                         "#856404" if pct_d < 20 else "#d00000"

                st.markdown(f"""
                <div style='background:{col_bg};border-left:5px solid {col_bd};
                            border-radius:10px;padding:16px 20px;margin-bottom:12px'>
                  <div style='font-weight:800;font-size:1rem;color:#1d3557'>
                    📋 {r['report_title']}
                  </div>
                  <div style='font-size:0.83rem;color:#666;margin-top:6px'>
                    {r['department']} | Div {r['division']} | {r['semester']} &nbsp;|&nbsp;
                    Generated: {(r.get('generated_at') or '')[:16]} by {r.get('generated_by_name','—')}
                  </div>
                  <div style='display:flex;gap:24px;margin-top:10px;font-size:0.88rem'>
                    <span>👨‍🎓 <b>{r['total_students']}</b> students</span>
                    <span style='color:#2d6a4f'>✅ <b>{r['eligible_count']}</b> eligible ({pct_e}%)</span>
                    <span style='color:#d00000'>❌ <b>{r['detained_count']}</b> detained ({pct_d}%)</span>
                    <span style='color:#856404'>⚠️ <b>{r['borderline_count']}</b> borderline</span>
                    <span>📊 Avg: <b>{r['avg_attendance']}%</b></span>
                  </div>
                  {f"<div style='font-size:0.8rem;color:#888;margin-top:6px'>📝 {r['notes']}</div>" if r.get('notes') else ""}
                </div>
                """, unsafe_allow_html=True)


# ── ADMIN PAGE: DATE-RANGE ATTENDANCE REPORT ─────────────────────────────────
def admin_date_range_report():
    import datetime as dt

    st.markdown("""
    <div style='background:linear-gradient(135deg,#023e8a,#0096c7);
                border-radius:12px;padding:20px 26px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>🗓️ Date Range Attendance Report</h2>
      <p style='color:#caf0f8;margin:4px 0 0'>
        View student attendance for any week, month, or custom date range.
      </p>
    </div>
    """, unsafe_allow_html=True)

    user = st.session_state.user

    # ── FILTER PANEL ──────────────────────────────────────────────────────────
    with st.container():
        st.markdown("### 🔎 Select Report Parameters")

        # Quick presets
        today     = dt.date.today()
        presets   = {
            "Custom Range"        : (None, None),
            "This Week"           : (today - dt.timedelta(days=today.weekday()), today),
            "Last Week"           : (today - dt.timedelta(days=today.weekday()+7),
                                     today - dt.timedelta(days=today.weekday()+1)),
            "This Month"          : (today.replace(day=1), today),
            "Last Month"          : ((today.replace(day=1) - dt.timedelta(days=1)).replace(day=1),
                                      today.replace(day=1) - dt.timedelta(days=1)),
            "Last 3 Months"       : (today - dt.timedelta(days=90), today),
            "This Semester (All)" : (None, None),
        }

        pr1, pr2 = st.columns([2, 3])
        with pr1:
            preset = st.selectbox("Quick Range", list(presets.keys()))

        pre_start, pre_end = presets[preset]

        fc1, fc2, fc3, fc4, fc5 = st.columns([2, 1, 1, 1.2, 1.2])
        with fc1:
            dept_opts_all = (get_all_departments_with_stats() or
                             ["MCA","MSc IT","Integrated MCA","BSc IT","BSc CS","BCA"])
            if not is_super_admin():
                dept_opts_all = [user.get('department','MCA')]
            rpt_dept = st.selectbox("Department", dept_opts_all)
        with fc2:
            _dr_divs = dept_divisions(rpt_dept) if rpt_dept else []
            _dr_div_opts = ["All"] + _dr_divs if _dr_divs else ["All"]
            _dr_div_sel  = st.selectbox("Division", _dr_div_opts, key="dr_div")
            rpt_div = None if _dr_div_sel == "All" else _dr_div_sel
        with fc3:
            _dr_sems = dept_semesters(rpt_dept) if rpt_dept else []
            _dr_sem_opts = ["All"] + [f"Sem {s}" for s in _dr_sems] if _dr_sems else ["All"]
            _dr_sem_sel  = st.selectbox("Semester", _dr_sem_opts, key="dr_sem")
            rpt_sem = None if _dr_sem_sel == "All" else _dr_sem_sel
        with fc4:
            if pre_start:
                date_from = st.date_input("From Date", value=pre_start)
            else:
                date_from = st.date_input("From Date",
                                          value=today - dt.timedelta(days=30)
                                          if preset == "Custom Range" else today)
        with fc5:
            if pre_end:
                date_to = st.date_input("To Date", value=pre_end)
            else:
                date_to = st.date_input("To Date", value=today)

        use_dates = (preset != "This Semester (All)")
        run_btn   = st.button("📊 Generate Report", type="primary",
                              use_container_width=True, key="dr_run_btn")

    if not run_btn:
        st.info("Select your filters above and click **Generate Report**.")
        return

    # ── FETCH DATA ────────────────────────────────────────────────────────────
    start_str = str(date_from) if use_dates else None
    end_str   = str(date_to)   if use_dates else None
    div_arg   = rpt_div.strip() or None
    sem_arg   = rpt_sem.strip() or None

    with st.spinner("Loading attendance data..."):
        uploads = get_uploads_in_range(rpt_dept, div_arg, sem_arg, start_str, end_str)
        students, all_rpts, sub_avgs = get_student_attendance_in_range(
            rpt_dept, div_arg, sem_arg, start_str, end_str
        )

    if not uploads:
        st.warning("No uploads found for the selected filters. "
                   "Upload attendance data for this period first.")
        return

    # ── HEADER ────────────────────────────────────────────────────────────────
    range_label = (f"{date_from.strftime('%d %b %Y')} → {date_to.strftime('%d %b %Y')}"
                   if use_dates else "Full Semester")
    div_label   = f"Div {rpt_div.strip()}" if rpt_div.strip() else "All Divisions"
    sem_label   = rpt_sem.strip() if rpt_sem.strip() else "All Semesters"

    st.markdown(f"""
    <div style='background:#f0f4ff;border-left:5px solid #023e8a;
                border-radius:10px;padding:14px 20px;margin-bottom:16px'>
      <b style='font-size:1.05rem;color:#023e8a'>
        📋 {rpt_dept} | {div_label} | {sem_label} | {range_label}
      </b><br>
      <span style='font-size:0.85rem;color:#555'>
        {len(uploads)} upload(s) found in this range | {len(students)} unique students
      </span>
    </div>
    """, unsafe_allow_html=True)

    # ── SUMMARY METRICS ───────────────────────────────────────────────────────
    if students:
        high  = sum(1 for s in students if s.get('risk_level') == 'High Risk')
        warn  = sum(1 for s in students if s.get('risk_level') == 'Warning')
        safe  = sum(1 for s in students if s.get('risk_level') == 'Safe')
        avg   = round(sum(s['total_pct'] for s in students) / len(students), 1)
        det   = sum(1 for s in students if s['total_pct'] < 75)

        m1,m2,m3,m4,m5,m6 = st.columns(6)
        m1.metric("👨‍🎓 Students",      len(students))
        m2.metric("📊 Avg Attendance", f"{avg}%")
        m3.metric("🔴 High Risk",      high)
        m4.metric("🟡 Warning",        warn)
        m5.metric("🟢 Safe",           safe)
        m6.metric("❌ Below 75%",      det)

    st.markdown("---")

    tab_stu, tab_uploads, tab_subjects, tab_monthly = st.tabs([
        "👨‍🎓 Student Report",
        "📁 Uploads in Range",
        "📚 Subject Summary",
        "📈 Monthly Trend",
    ])

    # ── TAB 1: STUDENT REPORT ────────────────────────────────────────────────
    with tab_stu:
        st.markdown("### 👨‍🎓 Student Attendance Report")

        if not students:
            st.info("No student data in this range.")
        else:
            # Filters
            sf1, sf2, sf3 = st.columns([2, 2, 1])
            with sf1:
                stu_search = st.text_input("🔍 Search name / adm no", key="dr_stu_search")
            with sf2:
                lvl_filter = st.multiselect("Risk Level",
                                            ["High Risk","Warning","Safe"],
                                            default=["High Risk","Warning","Safe"],
                                            key="dr_lvl")
            with sf3:
                sort_col   = st.selectbox("Sort by",
                                          ["Attendance %","Risk Score","Name"],
                                          key="dr_sort")

            filtered = [s for s in students if s.get('risk_level','') in lvl_filter]
            if stu_search:
                sl       = stu_search.lower()
                filtered = [s for s in filtered
                            if sl in (s.get('student_name') or '').lower()
                            or sl in str(s.get('adm_no','')).lower()]

            sort_map = {
                "Attendance %" : lambda x: x['total_pct'],
                "Risk Score"   : lambda x: x.get('risk_score', 0),
                "Name"         : lambda x: (x.get('student_name') or ''),
            }
            filtered.sort(key=sort_map[sort_col],
                          reverse=(sort_col != "Name"))

            st.markdown(f"**Showing {len(filtered)} of {len(students)} students**")

            rows = [{
                'Adm No'        : s['adm_no'],
                'Student Name'  : (s.get('student_name') or '').title(),
                'Attendance %'  : float(s['total_pct']),
                'Risk Score'    : int(s.get('risk_score') or 0),
                'Risk Level'    : risk_icon(s.get('risk_level','')) + ' ' + (s.get('risk_level') or ''),
                'Worst Subject' : (s.get('worst_subject') or '')[:35],
                'Absent Classes': int(s.get('total_absent') or 0),
                'Recommendation': (s.get('recommendation') or '')[:60],
            } for s in filtered]

            df = pd.DataFrame(rows)
            st.dataframe(df, use_container_width=True, hide_index=True,
                column_config={
                    "Attendance %": st.column_config.ProgressColumn(
                        format="%.1f%%", min_value=0, max_value=100),
                    "Risk Score"  : st.column_config.ProgressColumn(
                        format="%d",    min_value=0, max_value=100),
                })

            # Download
            import io
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name='Students', index=False)
                if sub_avgs:
                    sub_df = pd.DataFrame([{
                        'Subject'   : s['subject_name'],
                        'Avg %'     : round(float(s['avg_pct']),1),
                        'Enrolled'  : s['students'],
                        'Below 75%' : s['below_threshold'],
                    } for s in sub_avgs])
                    sub_df.to_excel(writer, sheet_name='Subjects', index=False)
            buf.seek(0)

            c_dl1, c_dl2 = st.columns(2)
            with c_dl1:
                csv = df.to_csv(index=False).encode('utf-8')
                st.download_button("📥 Download CSV", csv,
                                   f"attendance_{rpt_dept}_{range_label.replace(' ','_')}.csv",
                                   "text/csv", use_container_width=True)
            with c_dl2:
                st.download_button("📥 Download Excel", buf.getvalue(),
                                   f"attendance_{rpt_dept}.xlsx",
                                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   use_container_width=True)

            # Individual student detail cards
            if st.checkbox("Show Detailed Student Cards", key="dr_cards"):
                at_risk = [s for s in filtered if s.get('risk_level') != 'Safe']
                for s in at_risk[:25]:
                    lvl  = s.get('risk_level','Warning')
                    with st.expander(
                        f"{risk_icon(lvl)}  {(s.get('student_name') or '').title()}  |  "
                        f"Adm: {s['adm_no']}  |  {s['total_pct']}%  |  {lvl}"
                    ):
                        c1,c2,c3,c4 = st.columns(4)
                        c1.metric("Attendance",  f"{s['total_pct']}%")
                        c2.metric("Risk Score",  f"{s.get('risk_score',0)}/100")
                        c3.metric("Absent",      s.get('total_absent','—'))
                        c4.metric("Worst Sub %", f"{s.get('worst_pct',0)}%")
                        st.info(f"💡 {s.get('recommendation','Consult faculty.')}")

    # ── TAB 2: UPLOADS IN RANGE ───────────────────────────────────────────────
    with tab_uploads:
        st.markdown("### 📁 Uploads Found in This Range")

        rows_u = [{
            'Upload ID'   : u['id'],
            'Department'  : u['department'],
            'Division'    : u['division'],
            'Semester'    : u['semester'],
            'Period From' : u.get('period_start','—'),
            'Period To'   : u.get('period_end','—'),
            'Label'       : u.get('academic_cycle',''),
            'Students'    : u['total_students'],
            'Uploaded By' : u.get('uploader_name','—'),
            'Uploaded At' : (u.get('uploaded_at','') or '')[:16],
        } for u in uploads]
        st.dataframe(pd.DataFrame(rows_u), use_container_width=True, hide_index=True)

        # Load specific upload detail
        st.markdown("---")
        sel_uid = st.selectbox("View full report for upload ID",
                               [u['id'] for u in uploads], key="dr_sel_uid")
        if st.button("Load Upload Report", key="dr_load_uid"):
            rpts = get_risk_report_for_upload(sel_uid)
            if rpts:
                rpt_df = pd.DataFrame([{
                    'Name'        : r['student_name'].title(),
                    'Adm No'      : r['adm_no'],
                    'Attendance %': float(r['total_pct']),
                    'Risk Score'  : int(r['risk_score']),
                    'Risk Level'  : risk_icon(r['risk_level'])+' '+r['risk_level'],
                    'Worst Subject': (r['worst_subject'] or '')[:35],
                } for r in rpts])
                st.dataframe(rpt_df, use_container_width=True, hide_index=True,
                    column_config={
                        "Attendance %": st.column_config.ProgressColumn(
                            format="%.1f%%", min_value=0, max_value=100),
                        "Risk Score"  : st.column_config.ProgressColumn(
                            format="%d",    min_value=0, max_value=100),
                    })

    # ── TAB 3: SUBJECT SUMMARY ────────────────────────────────────────────────
    with tab_subjects:
        st.markdown("### 📚 Subject-wise Attendance Summary")

        if not sub_avgs:
            st.info("No subject data in this range.")
        else:
            sub_df = pd.DataFrame([{
                'Subject'         : s['subject_name'][:45],
                'Class Average %' : round(float(s['avg_pct']),1),
                'Students'        : s['students'],
                'Below 75%'       : s['below_threshold'],
                'Status'          : ("🔴 Problem" if s['avg_pct'] < 60
                                     else "🟡 Watch" if s['avg_pct'] < 75
                                     else "🟢 Good"),
            } for s in sub_avgs])
            st.dataframe(sub_df, use_container_width=True, hide_index=True,
                column_config={
                    "Class Average %": st.column_config.ProgressColumn(
                        format="%.1f%%", min_value=0, max_value=100),
                })

            # Bar chart
            chart_df = sub_df[['Subject','Class Average %']].set_index('Subject')
            st.bar_chart(chart_df)

    # ── TAB 4: MONTHLY TREND ──────────────────────────────────────────────────
    with tab_monthly:
        st.markdown("### 📈 Monthly Upload Trend")

        monthly = get_monthly_upload_summary(department=rpt_dept)
        if not monthly:
            st.info("No monthly data yet.")
        else:
            mon_df = pd.DataFrame([{
                'Month'     : m['month_label'],
                'Department': m['department'],
                'Division'  : m['division'],
                'Semester'  : m['semester'],
                'Uploads'   : m['upload_count'],
                'Students'  : m['total_students'],
            } for m in monthly])
            st.dataframe(mon_df, use_container_width=True, hide_index=True)

            # Upload count trend
            if len(monthly) > 1:
                trend_df = mon_df.groupby('Month')[['Uploads','Students']].sum()
                st.line_chart(trend_df)


# ── ADMIN PAGE: MASTER DATA MANAGEMENT ───────────────────────────────────────
def admin_master_data():
    st.markdown("""
    <div style='background:linear-gradient(135deg,#1d3557,#457b9d);
                border-radius:12px;padding:20px 26px;margin-bottom:20px'>
      <h2 style='color:white;margin:0'>🏫 Master Data Management</h2>
      <p style='color:#a8dadc;margin:4px 0 0'>
        Set up Departments → Semesters → Divisions → Students
      </p>
    </div>
    """, unsafe_allow_html=True)

    tab1, tab2, tab3, tab4 = st.tabs([
        "🏛️  Departments",
        "📅  Semesters",
        "🔤  Divisions",
        "👨‍🎓  Students",
    ])

    # ── TAB 1: DEPARTMENTS ──────────────────────────────────────────────────
    with tab1:
        st.markdown("### 🏛️ Departments")
        st.caption("Add all departments offered by the university.")

        with st.form("add_dept_form", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 1, 1])
            dept_name = c1.text_input("Department Name",
                                      placeholder="e.g. MCA, BSc IT, Integrated MCA")
            total_sem = c2.number_input("Total Semesters",
                                        min_value=2, max_value=12, value=4)
            c3.markdown("<br>", unsafe_allow_html=True)
            submitted = c3.form_submit_button("➕ Add Department",
                                              use_container_width=True,
                                              type="primary")
            if submitted:
                if not dept_name.strip():
                    st.error("Department name is required.")
                else:
                    ok, msg = add_department(dept_name, total_sem)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)

        st.markdown("---")
        depts = get_all_departments()
        if not depts:
            st.info("No departments added yet. Add one above.")
        else:
            st.markdown(f"**{len(depts)} department(s) registered:**")
            for d in depts:
                col1, col2, col3, col4 = st.columns([3, 1, 1, 1])
                col1.markdown(f"**{d['name']}**")
                col2.markdown(f"{d['total_semesters']} semesters")
                col3.markdown("🟢 Active" if d['is_active'] else "🔴 Inactive")
                if col4.button("🗑️ Delete", key=f"del_dept_{d['id']}"):
                    ok, msg = delete_department(d['id'])
                    if ok:
                        st.success(f"'{d['name']}' deleted.")
                        st.rerun()
                    else:
                        st.error(msg)

    # ── TAB 2: SEMESTERS ────────────────────────────────────────────────────
    with tab2:
        st.markdown("### 📅 Semesters")

        depts = get_all_departments()
        if not depts:
            st.warning("⚠️ Add departments first (go to Departments tab).")
        else:
            # Step 1 — Pick department
            dept_map = {d['name']: d for d in depts}
            sel_dept_sem = st.selectbox(
                "1️⃣  Select Department",
                list(dept_map.keys()),
                key="sem_dept_sel"
            )
            chosen_dept = dept_map[sel_dept_sem]

            st.markdown(f"""
            <div style='background:#eaf2ff;border-radius:8px;padding:10px 16px;
                        margin:8px 0 16px;font-size:0.88rem;color:#1d3557'>
              <b>🏛️ {chosen_dept['name']}</b> — {chosen_dept['total_semesters']} semesters
              &nbsp;|&nbsp; Add each semester you want to track below.
            </div>
            """, unsafe_allow_html=True)

            # Step 2 — Add semester form
            with st.form("add_sem_form", clear_on_submit=True):
                c1, c2, c3, c4 = st.columns([1, 2, 1.5, 1.5])
                sem_num  = c1.number_input("Sem No.", min_value=1,
                                           max_value=chosen_dept['total_semesters'],
                                           value=1, step=1)
                cycle    = c2.text_input("Academic Cycle (optional)",
                                         placeholder="e.g. 2025-26, Odd 2026",
                                         value="2025-26")
                start_dt = c3.date_input("Start Date", value=None,
                                          format="YYYY-MM-DD")
                end_dt   = c4.date_input("End Date",   value=None,
                                          format="YYYY-MM-DD")
                add_sem_btn = st.form_submit_button("➕ Add Semester",
                                                    use_container_width=True,
                                                    type="primary")
                if add_sem_btn:
                    s_str = str(start_dt) if start_dt else ''
                    e_str = str(end_dt)   if end_dt   else ''
                    ok, msg = add_semester(chosen_dept['id'], sem_num,
                                           cycle.strip() or "2025-26",
                                           s_str, e_str)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)

            # Step 3 — Show existing semesters for this dept
            st.markdown("---")
            sems_for_dept = get_semesters(chosen_dept['id'])
            if not sems_for_dept:
                st.info(f"No semesters added for **{chosen_dept['name']}** yet.")
            else:
                st.markdown(f"**Semesters in {chosen_dept['name']}:**")
                sem_df = pd.DataFrame([{
                    'ID'    : s['id'],
                    'Sem No': f"Sem {s['semester_number']}",
                    'Cycle' : s['cycle'],
                    'Start' : s.get('start_date') or '—',
                    'End'   : s.get('end_date')   or '—',
                } for s in sems_for_dept])
                st.dataframe(sem_df, use_container_width=True, hide_index=True)

                with st.expander("🗑️ Delete a Semester"):
                    del_opts = {
                        f"Sem {s['semester_number']} ({s['cycle']})": s['id']
                        for s in sems_for_dept
                    }
                    del_sem_sel = st.selectbox("Select Semester to Delete",
                                               list(del_opts.keys()),
                                               key="del_sem_sel")
                    if st.button("🗑️ Delete Selected Semester", key="del_sem_btn",
                                 type="secondary"):
                        ok, msg = delete_semester(del_opts[del_sem_sel])
                        if ok:
                            st.success(msg)
                        else:
                            st.error(msg)
                        if ok: st.rerun()

    # ── TAB 3: DIVISIONS ────────────────────────────────────────────────────
    with tab3:
        st.markdown("### 🔤 Divisions")

        depts = get_all_departments()
        if not depts:
            st.warning("⚠️ Add departments first.")
        else:
            dept_map3 = {d['name']: d for d in depts}

            # Step 1 — Pick department
            sel_dept_div = st.selectbox(
                "1️⃣  Select Department",
                list(dept_map3.keys()),
                key="div_dept_sel"
            )
            chosen_dept3 = dept_map3[sel_dept_div]

            # Step 2 — Pick semester (filtered to chosen dept)
            sems_for_div = get_semesters(chosen_dept3['id'])
            if not sems_for_div:
                st.warning(f"⚠️ No semesters in **{chosen_dept3['name']}**. "
                            "Add semesters first (Semesters tab).")
            else:
                sem_map3 = {
                    f"Sem {s['semester_number']} ({s['cycle']})": s['id']
                    for s in sems_for_div
                }
                sel_sem_div = st.selectbox(
                    "2️⃣  Select Semester",
                    list(sem_map3.keys()),
                    key="div_sem_sel"
                )
                chosen_sem_id = sem_map3[sel_sem_div]

                st.markdown(f"""
                <div style='background:#eaf2ff;border-radius:8px;padding:10px 16px;
                            margin:8px 0 16px;font-size:0.88rem;color:#1d3557'>
                  Adding divisions for: <b>{chosen_dept3['name']} — {sel_sem_div}</b>
                </div>
                """, unsafe_allow_html=True)

                # Step 3 — Add division
                with st.form("add_div_form", clear_on_submit=True):
                    dc1, dc2, dc3 = st.columns([2, 2, 1])
                    div_name = dc1.text_input(
                        "Division Name",
                        placeholder="A  (or enter multiple: A,B,C)"
                    )
                    dc2.markdown("<br>", unsafe_allow_html=True)
                    dc2.caption("Tip: type A,B,C to add multiple at once")
                    dc3.markdown("<br>", unsafe_allow_html=True)
                    add_div_btn = dc3.form_submit_button("➕ Add",
                                                          use_container_width=True,
                                                          type="primary")
                    if add_div_btn:
                        if not div_name.strip():
                            st.error("Division name required.")
                        else:
                            # Support comma-separated: A,B,C
                            names = [n.strip() for n in div_name.split(',')
                                     if n.strip()]
                            for nm in names:
                                ok, msg = add_division(chosen_sem_id, nm)
                                if ok:
                                    st.success(f"✅ Division '{nm}' added.")
                                else:
                                    st.error(f"'{nm}': {msg}")

                # Step 4 — Show existing divisions for this sem
                st.markdown("---")
                divs_for_sem = get_divisions(chosen_sem_id)
                if not divs_for_sem:
                    st.info(f"No divisions yet for {chosen_dept3['name']} — {sel_sem_div}. "
                            "Add above ↑")
                else:
                    st.markdown(f"**{len(divs_for_sem)} division(s) in "
                                f"{chosen_dept3['name']} — {sel_sem_div}:**")
                    div_cols = st.columns(min(len(divs_for_sem), 6))
                    for i, d in enumerate(divs_for_sem):
                        with div_cols[i % 6]:
                            st.markdown(f"""
                            <div style='background:#f0fff4;border:2px solid #28a745;
                                        border-radius:10px;padding:12px;text-align:center;
                                        margin-bottom:8px'>
                              <div style='font-size:1.4rem;font-weight:800;color:#1d3557'>
                                {d['name']}
                              </div>
                              <div style='font-size:0.7rem;color:#888'>ID:{d['id']}</div>
                            </div>
                            """, unsafe_allow_html=True)
                            if st.button("🗑️", key=f"del_div_{d['id']}",
                                         help=f"Delete Division {d['name']}",
                                         use_container_width=True):
                                ok, msg = delete_division(d['id'])
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

                # All divisions summary across all semesters for this dept
                with st.expander("📋 View all divisions for this department"):
                    all_divs = get_divisions()
                    dept_divs = [d for d in all_divs
                                 if d['dept_name'] == chosen_dept3['name']]
                    if dept_divs:
                        df_all_div = pd.DataFrame([{
                            'Semester' : f"Sem {d['semester_number']} ({d['cycle']})",
                            'Division' : d['name'],
                            'ID'       : d['id'],
                        } for d in dept_divs])
                        st.dataframe(df_all_div, use_container_width=True,
                                     hide_index=True)
                    else:
                        st.info("No divisions registered for this department.")

    # ── TAB 4: STUDENTS ─────────────────────────────────────────────────────
    with tab4:
        st.markdown("### 👨‍🎓 Students")

        depts      = get_all_departments()
        depts_list = [d['name'] for d in depts] if depts else ["MCA"]
        sems_all   = get_semesters()
        divs_all   = get_divisions()

        # ── Filter row (all dropdowns) ────────────────────────────────────────
        fc1, fc2, fc3, fc4 = st.columns([2, 2, 2, 2])
        dept_opts = ["All"] + depts_list
        f_dept = fc1.selectbox("🏛️ Department", dept_opts, key="stu_f_dept")

        # Division dropdown — filtered by selected dept
        if f_dept != "All":
            _fdivs = dept_divisions(f_dept)
        else:
            _fdivs = sorted(set(d['name'] for d in divs_all))
        f_div = fc2.selectbox("🔤 Division", ["All"] + _fdivs, key="stu_f_div")

        # Semester dropdown — filtered by selected dept
        if f_dept != "All":
            _fsems = dept_semesters(f_dept)
            _fsem_labels = [f"Sem {s}" for s in _fsems]
        else:
            _fsem_labels = sorted(set(
                f"Sem {s['semester_number']}" for s in sems_all
            ), key=lambda x: int(x.split()[-1]))
        f_sem = fc3.selectbox("📅 Semester", ["All"] + _fsem_labels, key="stu_f_sem")

        search_stu = fc4.text_input("🔍 Search Name / Adm No", key="stu_search")

        students = get_all_students(
            dept = None if f_dept == "All" else f_dept,
            div  = None if f_div  == "All" else f_div,
            sem  = None if f_sem  == "All" else f_sem,
        )
        if search_stu:
            sl = search_stu.lower()
            students = [s for s in students
                        if sl in s['full_name'].lower()
                        or sl in s['adm_no'].lower()]

        st.markdown(f"**{len(students)} student(s) found**")
        if students:
            stu_df = pd.DataFrame([{
                'ID'        : s['id'],
                'Adm No'    : s['adm_no'],
                'Name'      : s['full_name'].title(),
                'Department': s['department'],
                'Division'  : s['division'],
                'Semester'  : s['semester'],
                'Active'    : '✅' if s['is_active'] else '❌',
            } for s in students])
            st.dataframe(stu_df, use_container_width=True, hide_index=True)
            csv = stu_df.to_csv(index=False).encode('utf-8')
            st.download_button("📥 Download Student List", csv,
                               "students.csv", "text/csv")

        st.markdown("---")

        # ── SMART IMPORT — Your Attendance Sheet Format ───────────────────────
        with st.expander("📂 Import from Your Attendance Excel File (LJK format)",
                         expanded=True):
            st.markdown("""
            <div style='background:#e8f4fd;border-radius:8px;padding:12px 16px;
                        margin-bottom:12px;font-size:0.88rem'>
              <b>✅ Supports your exact file format:</b><br>
              • Each sheet = one Division (Div-A, Div-B, Div-C…)<br>
              • Auto-reads: Department, Semester, Division, Enrollment No, Student Name<br>
              • Imports <b>all divisions at once</b> — no manual selection needed!
            </div>
            """, unsafe_allow_html=True)

            smart_file = st.file_uploader(
                "Upload your Attendance Excel file (.xlsx)",
                type=["xlsx"], key="smart_stu_file"
            )

            if smart_file:
                import io as _io
                # Roman numeral → int
                _roman = {'I':1,'II':2,'III':3,'IV':4,'V':5,
                          'VI':6,'VII':7,'VIII':8,'IX':9,'X':10}

                def _parse_roman(text):
                    t = str(text).strip().upper()
                    for r, n in sorted(_roman.items(), key=lambda x:-len(x[0])):
                        if t.endswith(r):
                            return n
                    return 1

                def _extract_dept(raw):
                    raw = str(raw).upper()
                    if 'MCA' in raw:        return 'MCA'
                    if 'MSC' in raw:        return 'MSc IT'
                    if 'BCA' in raw:        return 'BCA'
                    if 'BSC' in raw:        return 'BSc IT'
                    return raw.strip()[:20]

                xf = pd.ExcelFile(smart_file)
                preview_data = {}

                for sheet in xf.sheet_names:
                    df_s = pd.read_excel(xf, sheet_name=sheet,
                                         header=None, dtype=str)
                    df_s = df_s.fillna('')

                    # Extract metadata from header rows
                    dept_raw  = df_s.iloc[1, 0] if len(df_s) > 1 else 'MCA'
                    sem_raw   = df_s.iloc[2, 0] if len(df_s) > 2 else 'SEMESTER - I'
                    department = _extract_dept(dept_raw)
                    sem_num   = _parse_roman(sem_raw)
                    semester  = f"Sem {sem_num}"

                    # Division from sheet name (Div-A → A)
                    div_part = sheet.split('-')[-1].strip()
                    division = div_part[0].upper() if div_part else sheet[0].upper()

                    # Data starts at row 9 (index 9)
                    # Col 2 = Enrollment No, Col 3 = Name
                    students_in_sheet = []
                    for i in range(9, len(df_s)):
                        adm_no = str(df_s.iloc[i, 2]).strip()
                        name   = str(df_s.iloc[i, 3]).strip()
                        # Skip empty / header rows
                        if (not adm_no or adm_no in ('', 'nan', 'Enrollment\nNo')
                                or not name or name in ('', 'nan', 'Name of Student')):
                            continue
                        # Only numeric enrollment numbers
                        if not adm_no.replace(' ', '').isdigit():
                            continue
                        students_in_sheet.append({
                            'adm_no'    : adm_no,
                            'full_name' : name.upper(),
                            'department': department,
                            'division'  : division,
                            'semester'  : semester,
                        })
                    if students_in_sheet:
                        preview_data[sheet] = {
                            'division'  : division,
                            'semester'  : semester,
                            'department': department,
                            'students'  : students_in_sheet,
                        }

                if not preview_data:
                    st.error("Could not read student data from this file.")
                else:
                    # Preview
                    total_found = sum(len(v['students']) for v in preview_data.values())
                    st.markdown(f"**📋 Preview — {total_found} students across "
                                f"{len(preview_data)} division(s):**")

                    prev_cols = st.columns(min(len(preview_data), 5))
                    for i, (sheet, info) in enumerate(preview_data.items()):
                        prev_cols[i % 5].markdown(f"""
                        <div style='background:#f0fff4;border:2px solid #28a745;
                                    border-radius:10px;padding:12px;text-align:center'>
                          <div style='font-weight:800;color:#1d3557;font-size:1.1rem'>
                            Division {info['division']}
                          </div>
                          <div style='font-size:0.8rem;color:#555'>
                            {info['department']} | {info['semester']}
                          </div>
                          <div style='font-size:1.4rem;font-weight:800;color:#28a745'>
                            {len(info['students'])}
                          </div>
                          <div style='font-size:0.72rem;color:#888'>students</div>
                        </div>
                        """, unsafe_allow_html=True)

                    # Show sample
                    with st.expander("👁️ Preview first 5 students per division"):
                        for sheet, info in preview_data.items():
                            st.markdown(f"**Division {info['division']}:**")
                            st.dataframe(
                                pd.DataFrame(info['students'][:5]),
                                use_container_width=True, hide_index=True
                            )

                    st.markdown("<br>", unsafe_allow_html=True)
                    if st.button("✅ Import All Students Now",
                                 type="primary", key="smart_import_btn",
                                 use_container_width=True):
                        all_to_add = []
                        for info in preview_data.values():
                            all_to_add.extend(info['students'])
                        ins, skp, errs = add_students_bulk(all_to_add)
                        st.success(
                            f"✅ **{ins} students imported** | "
                            f"{skp} duplicates skipped"
                        )
                        if errs:
                            st.warning(f"⚠️ {len(errs)} errors: "
                                       + "; ".join(errs[:3]))
                        st.rerun()

        # ── Standard Bulk Upload (simple format) ─────────────────────────────
        with st.expander("📤 Bulk Upload (Simple Format — 5 column Excel)", expanded=False):
            st.markdown("""
**Required columns in your Excel:**

| adm_no | full_name | department | division | semester |
|--------|-----------|-----------|---------|---------|
| 25004401110001 | PATEL RAJ | MCA | A | Sem 2 |
            """)
            bulk_file = st.file_uploader("Upload .xlsx", type=["xlsx"],
                                          key="bulk_stu_file")
            if bulk_file:
                b1, b2, b3 = st.columns(3)
                bulk_dept = b1.selectbox("Default Dept",
                                          depts_list if depts_list else ["MCA"],
                                          key="bulk_dept")
                _bd_divs = dept_divisions(bulk_dept)
                bulk_div = b2.selectbox("Default Division",
                                         _bd_divs if _bd_divs else ["A","B"],
                                         key="bulk_div")
                _bd_sems = dept_semesters(bulk_dept)
                _bd_sem_labels = ([f"Sem {s}" for s in _bd_sems]
                                  if _bd_sems else ["Sem 1","Sem 2","Sem 3","Sem 4"])
                bulk_sem = b3.selectbox("Default Semester",
                                         _bd_sem_labels, key="bulk_sem")

                if st.button("📥 Import", key="bulk_import_btn", type="primary"):
                    import openpyxl as _opxl
                    wb  = _opxl.load_workbook(bulk_file)
                    ws  = wb.active
                    rows_list = list(ws.iter_rows(min_row=2, values_only=True))
                    students_to_add = []
                    for row in rows_list:
                        if not row or row[0] is None:
                            continue
                        adm_no   = str(row[0]).strip() if row[0] else None
                        name     = str(row[1]).strip() if len(row)>1 and row[1] else None
                        dept_val = str(row[2]).strip() if len(row)>2 and row[2] else bulk_dept
                        div_val  = str(row[3]).strip() if len(row)>3 and row[3] else bulk_div
                        sem_val  = str(row[4]).strip() if len(row)>4 and row[4] else bulk_sem
                        if adm_no and name:
                            students_to_add.append({
                                'adm_no':adm_no,'full_name':name,
                                'department':dept_val,'division':div_val,'semester':sem_val,
                            })
                    if students_to_add:
                        ins, skp, errs = add_students_bulk(students_to_add)
                        st.success(f"✅ {ins} imported | {skp} skipped")
                        if errs:
                            st.warning("; ".join(errs[:5]))
                        st.rerun()
                    else:
                        st.error("No valid rows found.")

        # ── Add Manually ──────────────────────────────────────────────────────
        st.markdown("#### ➕ Add Single Student Manually")
        with st.form("add_stu_form", clear_on_submit=True):
            sc1, sc2 = st.columns(2)
            with sc1:
                s_adm  = st.text_input("Admission Number *",
                                        placeholder="25004401110999")
                s_name = st.text_input("Full Name *",
                                        placeholder="PATEL RAJ KUMAR")
                s_dept = st.selectbox("Department *",
                                       depts_list if depts_list else ["MCA"])
            with sc2:
                dept_id_map = {d['name']: d['id'] for d in depts}
                dept_sems   = [s for s in sems_all
                               if s['department_id'] == dept_id_map.get(s_dept)]
                sem_opts    = ([f"Sem {s['semester_number']}"
                                for s in dept_sems]
                               or ["Sem 1","Sem 2","Sem 3","Sem 4"])
                s_sem  = st.selectbox("Semester *", sem_opts)
                sem_id_match = next(
                    (s['id'] for s in dept_sems
                     if f"Sem {s['semester_number']}" == s_sem), None
                )
                div_opts = ([d['name'] for d in divs_all
                             if d['semester_id'] == sem_id_match]
                            or ["A","B","C","D","E"])
                s_div  = st.selectbox("Division *", div_opts)

            add_stu_btn = st.form_submit_button("➕ Add Student",
                                                use_container_width=True,
                                                type="primary")
            if add_stu_btn:
                if not s_adm.strip() or not s_name.strip():
                    st.error("Admission number and name are required.")
                else:
                    ok, msg = add_student_manual(s_adm, s_name, s_dept, s_div, s_sem)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)

        # ── Delete student ────────────────────────────────────────────────────
        with st.expander("🗑️ Remove a Student"):
            del_stu_id = st.number_input("Enter Student ID to delete",
                                         min_value=1, step=1, key="del_stu_id")
            if st.button("Delete Student", key="del_stu_btn", type="secondary"):
                ok, msg = delete_student(int(del_stu_id))
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)


# =============================================================================
# ── BLACKLIST / DEFAULTER ENGINE HELPERS ──────────────────────────────────────
# =============================================================================

def _bl_category(pct, critical, blacklist, warning):
    """Classify a student into a defaulter category."""
    if pct < critical:   return "Critical Defaulter"
    if pct < blacklist:  return "High Risk"
    if pct < warning:    return "Warning Zone"
    return "Safe"

def _bl_color(cat):
    return {"Critical Defaulter": "#dc3545",
            "High Risk"         : "#fd7e14",
            "Warning Zone"      : "#ffc107",
            "Safe"              : "#28a745"}.get(cat, "#6c757d")

def _bl_bg(cat):
    return {"Critical Defaulter": "#fff0f0",
            "High Risk"         : "#fff3e0",
            "Warning Zone"      : "#fff8e1",
            "Safe"              : "#f0fff4"}.get(cat, "#f8f9fa")

def _bl_icon(cat):
    return {"Critical Defaulter": "🔴",
            "High Risk"         : "🟠",
            "Warning Zone"      : "🟡",
            "Safe"              : "🟢"}.get(cat, "⚪")

def _bl_kpi_card(label, value, color, bg, icon, sub=""):
    return f"""
    <div style='background:{bg};border-left:5px solid {color};border-radius:12px;
                padding:16px 20px;text-align:center;box-shadow:0 2px 6px rgba(0,0,0,0.07)'>
      <div style='font-size:2rem'>{icon}</div>
      <div style='font-size:1.9rem;font-weight:800;color:{color}'>{value}</div>
      <div style='font-size:0.82rem;color:#555;font-weight:600;margin-top:2px'>{label}</div>
      {f"<div style='font-size:0.72rem;color:#888;margin-top:4px'>{sub}</div>" if sub else ""}
    </div>"""


# =============================================================================
# ── ADMIN PAGE: BLACKLIST & DEFAULTER MANAGEMENT ENGINE ──────────────────────
# =============================================================================
def admin_blacklist():
    import io, urllib.parse
    import pandas as pd

    is_super, dept = get_scope()
    active_dept = st.session_state.get('scope_dept') or (None if is_super else dept)
    user = st.session_state.user
    uid  = user.get('id', 1)

    # ── Get threshold config ──────────────────────────────────────────────────
    threshold    = get_dept_threshold(active_dept or 'ALL')
    CRITICAL_PCT = threshold['critical_pct']
    BLACKLIST_PCT = threshold['blacklist_pct']
    WARNING_PCT  = threshold['warning_pct']

    # ── Page Header ──────────────────────────────────────────────────────────
    title_dept = active_dept or "All Departments"
    st.markdown(f"""
    <div style='background:linear-gradient(135deg,#6a0572 0%,#c0392b 100%);
                border-radius:16px;padding:26px 36px;margin-bottom:24px'>
      <div style='display:flex;justify-content:space-between;align-items:center'>
        <div>
          <div style='color:#f8d7da;font-size:0.85rem;letter-spacing:1.5px;
                      text-transform:uppercase;font-weight:600'>
            Blacklist & Defaulter Management
          </div>
          <h2 style='color:white;margin:6px 0 0;font-size:1.6rem'>
            🚫 {title_dept} — Attendance Defaulter Engine
          </h2>
          <div style='color:#ffcdd2;font-size:0.82rem;margin-top:4px'>
            Blacklist threshold: &lt;{BLACKLIST_PCT}% &nbsp;|&nbsp;
            Critical: &lt;{CRITICAL_PCT}% &nbsp;|&nbsp;
            Warning: &lt;{WARNING_PCT}%
          </div>
        </div>
        <div style='text-align:right;color:#ffcdd2;font-size:0.82rem'>
          🕐 {datetime.now().strftime('%d %b %Y, %I:%M %p')}
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Tabs ─────────────────────────────────────────────────────────────────
    tabs = st.tabs(["📊 Overview", "📋 Defaulter List", "📚 Subject-wise",
                    "📐 Division Analysis", "🏛️ Dept Comparison", "⚙️ Configuration",
                    "📁 Snapshot History"])

    # ════════════════════════════════════════════════════════════════════════
    # TAB 1 — OVERVIEW
    # ════════════════════════════════════════════════════════════════════════
    with tabs[0]:
        stats = get_blacklist_dashboard_stats(active_dept)
        total = stats['total']
        crit  = stats['critical']
        bl    = stats['blacklisted']
        warn  = stats['warning']
        safe  = stats['safe']
        def_total = crit + bl

        c1, c2, c3, c4, c5 = st.columns(5)
        cards = [
            (c1, "Total Students",       total,     "#1d3557", "#eaf2ff",  "🎓", "In system"),
            (c2, "Critical Defaulters",  crit,      "#dc3545", "#fff0f0",  "🔴", f"< {CRITICAL_PCT}%"),
            (c3, "Blacklisted",          bl,         "#fd7e14", "#fff3e0",  "🟠", f"{CRITICAL_PCT}–{BLACKLIST_PCT}%"),
            (c4, "Warning Zone",         warn,       "#ffc107", "#fff8e1",  "🟡", f"{BLACKLIST_PCT}–{WARNING_PCT}%"),
            (c5, "Safe",                 safe,       "#28a745", "#f0fff4",  "🟢", f"≥ {WARNING_PCT}%"),
        ]
        for col, label, val, color, bg, icon, sub in cards:
            col.markdown(_bl_kpi_card(label, val, color, bg, icon, sub),
                         unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)

        # Category breakdown bar
        if total > 0:
            col_l, col_r = st.columns([3, 2])
            with col_l:
                st.markdown("#### 📊 Category Breakdown")
                cats   = ["Critical Defaulter", "High Risk", "Warning Zone", "Safe"]
                counts = [crit, bl, warn, safe]
                colors = ["#dc3545", "#fd7e14", "#ffc107", "#28a745"]
                df_cat = pd.DataFrame({'Category': cats, 'Count': counts})
                st.bar_chart(df_cat.set_index('Category'))

            with col_r:
                st.markdown("#### 📈 Attendance Health")
                for cat, cnt, col_hex in zip(cats, counts, colors):
                    pct_bar = (cnt / total * 100) if total > 0 else 0
                    st.markdown(f"""
                    <div style='margin-bottom:10px'>
                      <div style='display:flex;justify-content:space-between;
                                  font-size:0.85rem;color:#444'>
                        <span>{_bl_icon(cat)} {cat}</span>
                        <span style='font-weight:700;color:{col_hex}'>{cnt}</span>
                      </div>
                      <div style='background:#eee;border-radius:8px;height:10px;margin-top:4px'>
                        <div style='background:{col_hex};width:{pct_bar:.1f}%;
                                    height:10px;border-radius:8px'></div>
                      </div>
                    </div>
                    """, unsafe_allow_html=True)

                if total > 0:
                    st.markdown(f"""
                    <div style='background:#f8d7da;border-radius:10px;padding:12px;
                                margin-top:16px;border-left:4px solid #dc3545'>
                      <b>⚠️ Total Defaulters:</b> {def_total}
                      <span style='font-size:0.8rem;color:#666'>
                       ({def_total/total*100:.1f}% of class)</span>
                    </div>
                    """, unsafe_allow_html=True)

        st.markdown("---")

        # Save Snapshot
        with st.expander("💾 Save Snapshot (Audit Trail)", expanded=False):
            st.info("Saving a snapshot records the current defaulter counts for "
                    "historical tracking and compliance reporting.")
            sc1, sc2, sc3 = st.columns(3)
            snap_div = sc1.text_input("Division (optional)", key="snap_div")
            snap_sem = sc2.text_input("Semester (optional)", key="snap_sem")
            snap_note = sc3.text_input("Note", placeholder="e.g. End of Sem 4",
                                        key="snap_note")
            if st.button("💾 Save Snapshot Now", type="primary", key="save_snap_btn"):
                save_blacklist_snapshot(
                    department    = active_dept or "All",
                    division      = snap_div or "All",
                    semester      = snap_sem or "All",
                    threshold_pct = BLACKLIST_PCT,
                    critical_count= crit,
                    blacklist_count= bl,
                    warning_count = warn,
                    safe_count    = safe,
                    total         = total,
                    generated_by  = uid,
                    notes         = snap_note
                )
                st.success("✅ Snapshot saved successfully!")

    # ════════════════════════════════════════════════════════════════════════
    # TAB 2 — DEFAULTER LIST
    # ════════════════════════════════════════════════════════════════════════
    with tabs[1]:
        st.markdown("#### 📋 Defaulter & Blacklist Register")

        # Filters
        fc1, fc2, fc3, fc4, fc5 = st.columns([2, 2, 2, 2, 2])
        cat_filter = fc1.selectbox("Category", [
            "All", "Critical Defaulter", "High Risk", "Warning Zone", "Safe"
        ], key="bl_cat_filter")

        dept_for_filter = active_dept
        div_opts  = ["All"] + dept_divisions(dept_for_filter) if dept_for_filter else ["All"]
        sem_opts  = ["All"] + [f"Sem {s}" for s in dept_semesters(dept_for_filter)] if dept_for_filter else ["All"]
        div_filter = fc2.selectbox("Division", div_opts, key="bl_div_filter")
        sem_filter = fc3.selectbox("Semester",  sem_opts, key="bl_sem_filter")
        pct_max   = fc4.slider("Max Attendance %", 0, 100, 75, key="bl_pct_max")
        search    = fc5.text_input("Search Name / Adm#", key="bl_search")

        div_val = None if div_filter == "All" else div_filter
        sem_val = None if sem_filter == "All" else sem_filter.replace("Sem ", "")

        students = get_defaulters_list(
            department   = active_dept,
            division     = div_val,
            semester     = sem_val,
            critical_pct = CRITICAL_PCT,
            blacklist_pct= BLACKLIST_PCT,
            warning_pct  = WARNING_PCT,
        )

        # Apply local filters
        if cat_filter != "All":
            students = [s for s in students if s['bl_category'] == cat_filter]
        if search:
            q = search.lower()
            students = [s for s in students
                        if q in s['student_name'].lower()
                        or q in s['adm_no'].lower()]
        students = [s for s in students if s['total_pct'] <= pct_max]
        students = sorted(students, key=lambda x: x['total_pct'])

        if not students:
            st.info("No students match the current filters.")
        else:
            st.markdown(f"**{len(students)} student(s) found.**")

            # Build display DataFrame with Select column
            rows_data = []
            for s in students:
                cat  = s['bl_category']
                rows_data.append({
                    "Select"    : False,
                    "Adm No"    : s['adm_no'],
                    "Name"      : s['student_name'],
                    "Dept"      : s['department'],
                    "Div"       : s['division'],
                    "Sem"       : s['semester'],
                    "Overall %" : round(s['total_pct'], 1),
                    "Present"   : s['total_present'],
                    "Absent"    : s['total_absent'],
                    "Worst Subj": s.get('worst_subject', '—') or '—',
                    "Category"  : cat,
                    "Phone"     : s['phone_number'] or '—',
                })

            df_bl = pd.DataFrame(rows_data)
            edited = st.data_editor(
                df_bl,
                column_config={
                    "Select": st.column_config.CheckboxColumn("✅", width="small"),
                    "Overall %": st.column_config.NumberColumn(format="%.1f %%"),
                },
                hide_index=True,
                use_container_width=True,
                key="bl_list_editor"
            )

            selected_rows = edited[edited["Select"] == True]

            # ── WhatsApp bulk send ────────────────────────────────────────
            st.markdown("---")
            wa_col1, wa_col2 = st.columns([1, 3])
            with wa_col1:
                if st.button("☑️ Select ALL", key="bl_sel_all"):
                    df_bl["Select"] = True
                    st.rerun()
            with wa_col2:
                if len(selected_rows) > 0:
                    st.markdown(f"**{len(selected_rows)} selected** — Send WhatsApp alerts:")

            if len(selected_rows) > 0:
                wa_tpl = st.text_area(
                    "Message Template",
                    value=("⚠️ ATTENDANCE ALERT — LJ University\n\n"
                           "Dear {name},\n"
                           "Your current attendance is *{pct}%* "
                           "({present} present / {absent} absent).\n"
                           "Status: *{category}*\n\n"
                           "Minimum required: 75%. Immediate improvement is necessary.\n"
                           "— LJ University Attendance System"),
                    height=140, key="bl_wa_tpl"
                )
                wa_c1, wa_c2 = st.columns(2)
                with wa_c1:
                    st.markdown("**Student WhatsApp Links:**")
                    for _, row in selected_rows.iterrows():
                        phone = row['Phone'].replace(" ", "").replace("-", "")
                        msg   = wa_tpl.format(
                            name     = row['Name'],
                            pct      = row['Overall %'],
                            present  = row['Present'],
                            absent   = row['Absent'],
                            category = row['Category']
                        )
                        enc = urllib.parse.quote(msg)
                        if phone and phone != "—":
                            st.markdown(
                                f"[📱 WhatsApp {row['Name'][:20]}](https://wa.me/{phone}?text={enc})",
                                unsafe_allow_html=True
                            )
                        else:
                            st.caption(f"⚠️ {row['Name'][:25]} — no phone number")
                with wa_c2:
                    st.markdown("**Parent WhatsApp Links:**")
                    for _, row in selected_rows.iterrows():
                        # get parent phone from original data
                        orig = next((s for s in students if s['adm_no'] == row['Adm No']), {})
                        parent_ph = orig.get('parent_phone','').replace(" ","").replace("-","")
                        msg = ("🔔 Dear Parent/Guardian,\n"
                               f"Your ward *{row['Name']}* has attendance of "
                               f"*{row['Overall %']}%* ({row['Category']}).\n"
                               "Please ensure regular attendance.\n"
                               "— LJ University")
                        enc = urllib.parse.quote(msg)
                        if parent_ph:
                            st.markdown(
                                f"[📱 Parent of {row['Name'][:18]}](https://wa.me/{parent_ph}?text={enc})",
                                unsafe_allow_html=True
                            )
                        else:
                            st.caption(f"⚠️ {row['Name'][:20]} — no parent phone")

            st.markdown("---")
            # Export Excel
            if st.button("📥 Export Defaulter List (Excel)", key="bl_export_excel"):
                import io as _io
                buf = _io.BytesIO()
                with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                    df_export = df_bl.drop(columns=['Select'])
                    df_export.to_excel(writer, sheet_name="All Defaulters", index=False)
                    # Sheet per category
                    for cat in ["Critical Defaulter", "High Risk", "Warning Zone"]:
                        subset = df_export[df_export['Category'] == cat]
                        if not subset.empty:
                            subset.to_excel(writer, sheet_name=cat[:30], index=False)
                st.download_button(
                    "⬇️ Download Blacklist Register",
                    data=buf.getvalue(),
                    file_name=f"blacklist_{active_dept or 'All'}_{datetime.now():%Y%m%d}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="bl_dl_btn"
                )

    # ════════════════════════════════════════════════════════════════════════
    # TAB 3 — SUBJECT-WISE DEFAULTERS
    # ════════════════════════════════════════════════════════════════════════
    with tabs[2]:
        st.markdown("#### 📚 Subject-wise Defaulter Analysis")

        sc1, sc2 = st.columns(2)
        sdiv = sc1.selectbox("Division", ["All"] + (dept_divisions(active_dept) if active_dept else []),
                              key="bl_subj_div")
        ssem = sc2.selectbox("Semester",
                             ["All"] + ([f"Sem {s}" for s in dept_semesters(active_dept)] if active_dept else []),
                             key="bl_subj_sem")
        sdiv_val = None if sdiv == "All" else sdiv
        ssem_val = None if ssem == "All" else ssem.replace("Sem ", "")

        subj_data = get_subject_wise_defaulters(
            department   = active_dept,
            division     = sdiv_val,
            semester     = ssem_val,
            critical_pct = CRITICAL_PCT,
            blacklist_pct= BLACKLIST_PCT,
            warning_pct  = WARNING_PCT,
        )

        if not subj_data:
            st.info("No subject data available. Upload attendance files first.")
        else:
            # Summary cards for top defaulter subjects
            top_subj = [s for s in subj_data if s['defaulter_count'] > 0][:3]
            if top_subj:
                st.markdown("**🚨 Highest Defaulter Subjects:**")
                cols = st.columns(min(len(top_subj), 3))
                for i, sub in enumerate(top_subj):
                    total_s = sub['total_students'] or 1
                    def_pct  = sub['defaulter_count'] / total_s * 100
                    cols[i].markdown(f"""
                    <div style='background:#fff0f0;border-left:5px solid #dc3545;
                                border-radius:10px;padding:14px;text-align:center'>
                      <div style='font-size:0.75rem;color:#555;font-weight:600'>
                        {sub['subject_name'][:30]}
                      </div>
                      <div style='font-size:1.6rem;font-weight:800;color:#dc3545'>
                        {sub['defaulter_count']}
                      </div>
                      <div style='font-size:0.72rem;color:#888'>
                        of {total_s} students ({def_pct:.0f}%)
                      </div>
                      <div style='font-size:0.75rem;color:#c0392b;margin-top:4px'>
                        Avg: {sub['avg_pct']}% | Min: {sub['min_pct']}%
                      </div>
                    </div>
                    """, unsafe_allow_html=True)
                st.markdown("<br>", unsafe_allow_html=True)

            # Full subject table
            df_subj = pd.DataFrame([{
                "Subject"        : s['subject_name'],
                "Total Students" : s['total_students'],
                "🔴 Critical"    : s['critical_count'],
                "🟠 High Risk"   : s['high_risk_count'],
                "🟡 Warning"     : s['warning_count'],
                "🟢 Safe"        : s['safe_count'],
                "Total Defaulters": s['defaulter_count'],
                "Avg %"          : s['avg_pct'],
                "Min %"          : s['min_pct'],
                "Defaulter %"    : round(s['defaulter_count']/(s['total_students'] or 1)*100, 1),
            } for s in subj_data])
            st.dataframe(df_subj, use_container_width=True, hide_index=True)

            if st.button("📥 Export Subject Report", key="bl_subj_export"):
                buf = io.BytesIO()
                df_subj.to_excel(buf, index=False,
                                 sheet_name="Subject Defaulters",
                                 engine='openpyxl')
                st.download_button(
                    "⬇️ Download",
                    buf.getvalue(),
                    file_name=f"subject_defaulters_{datetime.now():%Y%m%d}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="bl_subj_dl"
                )

    # ════════════════════════════════════════════════════════════════════════
    # TAB 4 — DIVISION ANALYSIS
    # ════════════════════════════════════════════════════════════════════════
    with tabs[3]:
        st.markdown("#### 📐 Division-wise Defaulter Analysis")

        if not active_dept:
            st.info("Select a specific department from the sidebar to see division analysis.")
        else:
            divs = dept_divisions(active_dept)
            if not divs:
                st.info("No divisions configured for this department.")
            else:
                all_div_data = []
                for dv in divs:
                    div_students = get_defaulters_list(
                        department=active_dept, division=dv,
                        critical_pct=CRITICAL_PCT, blacklist_pct=BLACKLIST_PCT,
                        warning_pct=WARNING_PCT
                    )
                    all_div_data.append({
                        'division' : dv,
                        'total'    : len(div_students),
                        'critical' : sum(1 for s in div_students if s['bl_category'] == 'Critical Defaulter'),
                        'high_risk': sum(1 for s in div_students if s['bl_category'] == 'High Risk'),
                        'warning'  : sum(1 for s in div_students if s['bl_category'] == 'Warning Zone'),
                        'safe'     : sum(1 for s in div_students if s['bl_category'] == 'Safe'),
                        'avg_pct'  : round(sum(s['total_pct'] for s in div_students) / max(len(div_students),1), 1),
                    })

                # Division cards
                cols = st.columns(min(len(all_div_data), 4))
                for i, dv in enumerate(all_div_data):
                    tot = dv['total'] or 1
                    def_ct = dv['critical'] + dv['high_risk']
                    badge_col = "#dc3545" if def_ct/tot > 0.3 else ("#fd7e14" if def_ct/tot > 0.15 else "#28a745")
                    cols[i % 4].markdown(f"""
                    <div style='background:white;border-top:5px solid {badge_col};
                                border-radius:12px;padding:16px;box-shadow:0 2px 8px rgba(0,0,0,0.08);
                                margin-bottom:12px;text-align:center'>
                      <div style='font-size:1.5rem;font-weight:800;color:{badge_col}'>
                        Division {dv['division']}
                      </div>
                      <div style='font-size:0.8rem;color:#555;margin:6px 0'>
                        {dv['total']} students | Avg {dv['avg_pct']}%
                      </div>
                      <div style='display:grid;grid-template-columns:1fr 1fr;gap:6px;
                                  margin-top:10px;font-size:0.78rem'>
                        <div style='background:#fff0f0;padding:6px;border-radius:6px'>
                          🔴 {dv['critical']}<br><span style='color:#888'>Critical</span>
                        </div>
                        <div style='background:#fff3e0;padding:6px;border-radius:6px'>
                          🟠 {dv['high_risk']}<br><span style='color:#888'>High Risk</span>
                        </div>
                        <div style='background:#fff8e1;padding:6px;border-radius:6px'>
                          🟡 {dv['warning']}<br><span style='color:#888'>Warning</span>
                        </div>
                        <div style='background:#f0fff4;padding:6px;border-radius:6px'>
                          🟢 {dv['safe']}<br><span style='color:#888'>Safe</span>
                        </div>
                      </div>
                    </div>
                    """, unsafe_allow_html=True)

                # Comparison chart
                st.markdown("#### Division Comparison Chart")
                df_div = pd.DataFrame([{
                    'Division'        : d['division'],
                    '🔴 Critical'     : d['critical'],
                    '🟠 High Risk'    : d['high_risk'],
                    '🟡 Warning'      : d['warning'],
                    '🟢 Safe'         : d['safe'],
                    'Avg Attendance %': d['avg_pct'],
                } for d in all_div_data])
                st.bar_chart(df_div.set_index('Division')[['🔴 Critical','🟠 High Risk','🟡 Warning']])

    # ════════════════════════════════════════════════════════════════════════
    # TAB 5 — DEPT COMPARISON (super admin)
    # ════════════════════════════════════════════════════════════════════════
    with tabs[4]:
        if not is_super:
            st.info("🔒 Department comparison is available for Super Admin only.")
        else:
            st.markdown("#### 🏛️ Department-wise Defaulter Comparison")
            all_dept_stats = []
            for dn in all_dept_names():
                s = get_blacklist_dashboard_stats(dn)
                all_dept_stats.append({
                    'Department'    : dn,
                    'Total'         : s['total'],
                    '🔴 Critical'   : s['critical'],
                    '🟠 High Risk'  : s['blacklisted'],
                    '🟡 Warning'    : s['warning'],
                    '🟢 Safe'       : s['safe'],
                    'Total Defaulters': s['defaulter_total'],
                    'Defaulter %'   : round(s['defaulter_total'] / max(s['total'],1)*100, 1),
                })

            dept_cols = st.columns(min(len(all_dept_stats), 3))
            for i, d in enumerate(all_dept_stats):
                tot = d['Total'] or 1
                sev_pct = d['Total Defaulters'] / tot * 100
                border = ("#dc3545" if sev_pct > 30 else
                          "#fd7e14" if sev_pct > 15 else "#28a745")
                dept_cols[i % 3].markdown(f"""
                <div style='background:white;border-left:6px solid {border};
                            border-radius:12px;padding:18px;
                            box-shadow:0 2px 8px rgba(0,0,0,0.08);margin-bottom:14px'>
                  <div style='font-size:1rem;font-weight:800;color:{border}'>
                    🏛️ {d['Department']}
                  </div>
                  <div style='font-size:0.8rem;color:#555;margin:4px 0'>
                    {d['Total']} students &nbsp;|&nbsp;
                    <b style='color:{border}'>{d['Defaulter %']}% defaulters</b>
                  </div>
                  <div style='display:flex;gap:8px;margin-top:10px;font-size:0.78rem'>
                    <span style='background:#fff0f0;padding:4px 8px;border-radius:6px'>
                      🔴 {d["🔴 Critical"]}
                    </span>
                    <span style='background:#fff3e0;padding:4px 8px;border-radius:6px'>
                      🟠 {d["🟠 High Risk"]}
                    </span>
                    <span style='background:#fff8e1;padding:4px 8px;border-radius:6px'>
                      🟡 {d["🟡 Warning"]}
                    </span>
                    <span style='background:#f0fff4;padding:4px 8px;border-radius:6px'>
                      🟢 {d["🟢 Safe"]}
                    </span>
                  </div>
                </div>
                """, unsafe_allow_html=True)

            st.markdown("#### Cross-department Chart")
            df_depts = pd.DataFrame(all_dept_stats)
            if not df_depts.empty:
                st.bar_chart(df_depts.set_index('Department')[
                    ['🔴 Critical', '🟠 High Risk', '🟡 Warning']])

    # ════════════════════════════════════════════════════════════════════════
    # TAB 6 — CONFIGURATION
    # ════════════════════════════════════════════════════════════════════════
    with tabs[5]:
        st.markdown("#### ⚙️ Attendance Threshold Configuration")
        st.info("These thresholds determine how students are classified into defaulter categories. "
                "You can configure global defaults or per-department overrides.")

        cfg_col1, cfg_col2 = st.columns([1, 1])
        with cfg_col1:
            st.markdown("##### Set Thresholds")
            if is_super:
                dept_opts_cfg = ["ALL (Global Default)"] + all_dept_names()
                cfg_dept_sel  = st.selectbox("Apply to Department", dept_opts_cfg,
                                              key="cfg_dept_sel")
                cfg_dept = "ALL" if "Global" in cfg_dept_sel else cfg_dept_sel
            else:
                cfg_dept = active_dept or "ALL"
                st.markdown(f"**Configuring for: {cfg_dept}**")

            # Load current values
            cur_cfg = get_dept_threshold(cfg_dept)
            new_critical  = st.slider("🔴 Critical Defaulter threshold (%)",
                                       5, 40, int(cur_cfg['critical_pct']),
                                       key="cfg_critical",
                                       help="Students below this % are 'Critical Defaulters'")
            new_blacklist = st.slider("🟠 Blacklist threshold (%)",
                                       new_critical + 1, 65,
                                       int(cur_cfg['blacklist_pct']),
                                       key="cfg_blacklist",
                                       help="Students between Critical and this % are 'High Risk'")
            new_warning   = st.slider("🟡 Warning threshold (%)",
                                       new_blacklist + 1, 90,
                                       int(cur_cfg['warning_pct']),
                                       key="cfg_warning",
                                       help="Students between Blacklist and this % are in 'Warning Zone'")

            st.markdown(f"""
            <div style='background:#f8f9fa;border-radius:10px;padding:14px;
                        margin-top:12px;font-size:0.85rem'>
              <b>Preview:</b><br>
              🔴 Critical Defaulter: below <b>{new_critical}%</b><br>
              🟠 High Risk: {new_critical}% – {new_blacklist}%<br>
              🟡 Warning Zone: {new_blacklist}% – {new_warning}%<br>
              🟢 Safe: {new_warning}% and above
            </div>
            """, unsafe_allow_html=True)

            if st.button("💾 Save Threshold Config", type="primary", key="cfg_save_btn"):
                set_dept_threshold(cfg_dept, new_critical, new_blacklist,
                                   new_warning, uid)
                st.success(f"✅ Thresholds saved for **{cfg_dept}**!")
                st.rerun()

        with cfg_col2:
            st.markdown("##### Current Configuration")
            all_cfgs = get_all_thresholds()
            if all_cfgs:
                df_cfg = pd.DataFrame([{
                    "Scope"           : c['department'],
                    "Critical < %"    : c['critical_pct'],
                    "Blacklist < %"   : c['blacklist_pct'],
                    "Warning < %"     : c['warning_pct'],
                    "Last Updated"    : c.get('updated_at','')[:16],
                    "Updated By"      : c.get('updated_by_name') or '—',
                } for c in all_cfgs])
                st.dataframe(df_cfg, use_container_width=True, hide_index=True)
            else:
                st.markdown("""
                <div style='background:#fff3e0;border-radius:10px;padding:16px'>
                  <b>Using system defaults:</b><br>
                  🔴 Critical: &lt; 30% &nbsp; 🟠 Blacklist: &lt; 50% &nbsp;
                  🟡 Warning: &lt; 75%<br>
                  <small style='color:#888'>No custom thresholds configured yet.</small>
                </div>
                """, unsafe_allow_html=True)

            st.markdown("<br>", unsafe_allow_html=True)
            st.markdown("**Category Guide:**")
            guide = [
                ("Critical Defaulter", "Below critical %",       "#dc3545", "#fff0f0",
                 "At serious risk of detention. Immediate parent alert required."),
                ("High Risk",          "Critical% – Blacklist%",  "#fd7e14", "#fff3e0",
                 "On the blacklist. Faculty counselling needed."),
                ("Warning Zone",       "Blacklist% – Warning%",   "#ffc107", "#fff8e1",
                 "Close to threshold. Must attend consistently."),
                ("Safe",               "Above warning %",         "#28a745", "#f0fff4",
                 "Good attendance. Continue regular attendance."),
            ]
            for cat, rng, col, bg, desc in guide:
                st.markdown(f"""
                <div style='background:{bg};border-left:4px solid {col};
                            border-radius:8px;padding:10px 14px;margin-bottom:8px'>
                  <b style='color:{col}'>{cat}</b>
                  <span style='font-size:0.78rem;color:#666'> · {rng}</span><br>
                  <span style='font-size:0.8rem;color:#555'>{desc}</span>
                </div>
                """, unsafe_allow_html=True)

    # ════════════════════════════════════════════════════════════════════════
    # TAB 7 — SNAPSHOT HISTORY
    # ════════════════════════════════════════════════════════════════════════
    with tabs[6]:
        st.markdown("#### 📁 Blacklist Snapshot History (Audit Trail)")
        snapshots = get_blacklist_snapshots(active_dept)
        if not snapshots:
            st.info("No snapshots saved yet. Use the Overview tab to save snapshots.")
        else:
            df_snap = pd.DataFrame([{
                "Date / Time"      : s['generated_at'][:16],
                "Department"       : s['department'],
                "Division"         : s['division'],
                "Semester"         : s['semester'],
                "Threshold %"      : s['threshold_pct'],
                "Total"            : s['total_students'],
                "🔴 Critical"      : s['critical_count'],
                "🟠 Blacklisted"   : s['blacklist_count'],
                "🟡 Warning"       : s['warning_count'],
                "🟢 Safe"          : s['safe_count'],
                "Generated By"     : s.get('generated_by_name') or '—',
                "Notes"            : s.get('notes') or '',
            } for s in snapshots])
            st.dataframe(df_snap, use_container_width=True, hide_index=True)

            if st.button("📥 Export History", key="snap_history_export"):
                buf = io.BytesIO()
                df_snap.to_excel(buf, index=False, engine='openpyxl',
                                 sheet_name="Snapshot History")
                st.download_button(
                    "⬇️ Download",
                    buf.getvalue(),
                    file_name=f"blacklist_history_{datetime.now():%Y%m%d}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="snap_hist_dl"
                )


# =============================================================================
# ── ADMIN PAGE: GENERATE REPORT (Dept + Sem + Div + Subject + Duration) ───────
# =============================================================================
def admin_generate_report():
    import io, urllib.parse

    st.markdown("""
    <div style='background:linear-gradient(135deg,#1d3557,#457b9d);
                border-radius:14px;padding:22px 28px;margin-bottom:20px;color:white'>
      <div style='font-size:1.4rem;font-weight:700'>📋 Generate Attendance Report</div>
      <div style='font-size:0.9rem;margin-top:4px;opacity:0.9'>
        Filter by Department · Semester · Division · Subject · Date Range.
        Download as Excel or PDF-ready table.
      </div>
    </div>
    """, unsafe_allow_html=True)

    is_super = (st.session_state.user.get('username') == 'admin')
    # Pre-fill from global sidebar scope
    pre_dept = st.session_state.get('scope_dept')
    pre_div  = st.session_state.get('scope_div')
    pre_sem  = st.session_state.get('scope_sem')

    # ── Filters ──────────────────────────────────────────────────────────────
    st.markdown("### 🔍 Report Filters")
    fc1, fc2, fc3 = st.columns(3)

    with fc1:
        if is_super:
            dept_opts = ["All Departments"] + all_dept_names()
            try:    dept_idx = dept_opts.index(pre_dept) if pre_dept else 0
            except: dept_idx = 0
            sel_dept = st.selectbox("🏛️ Department", dept_opts,
                                     index=dept_idx, key="gr_dept")
            rpt_dept = None if sel_dept == "All Departments" else sel_dept
        else:
            rpt_dept = st.session_state.user.get('department','')
            st.markdown(f"**🏛️ Department:** {rpt_dept}")

    with fc2:
        _gr_sems = dept_semesters(rpt_dept) if rpt_dept else []
        sem_labels = ["All Semesters"] + [f"Sem {s}" for s in _gr_sems]
        try:    sem_idx = sem_labels.index(pre_sem) if pre_sem else 0
        except: sem_idx = 0
        sel_sem  = st.selectbox("📅 Semester", sem_labels,
                                 index=sem_idx, key="gr_sem")
        rpt_sem  = None if sel_sem == "All Semesters" else sel_sem

    with fc3:
        _gr_divs = dept_divisions(rpt_dept) if rpt_dept else []
        div_labels = ["All Divisions"] + _gr_divs
        try:    div_idx = div_labels.index(pre_div) if pre_div else 0
        except: div_idx = 0
        sel_div  = st.selectbox("🔤 Division", div_labels,
                                 index=div_idx, key="gr_div")
        rpt_div  = None if sel_div == "All Divisions" else sel_div

    # Subject filter — pull from uploads for scope
    conn = get_connection()
    subj_q = "SELECT DISTINCT subject_name FROM subject_attendance sa JOIN uploads u ON sa.upload_id=u.id WHERE 1=1"
    subj_args = []
    if rpt_dept: subj_q += " AND u.department=?"; subj_args.append(rpt_dept)
    if rpt_div:  subj_q += " AND u.division=?";   subj_args.append(rpt_div)
    if rpt_sem:  subj_q += " AND u.semester LIKE ?"; subj_args.append(f"%{rpt_sem}%")
    subj_q += " ORDER BY subject_name"
    subj_rows = conn.execute(subj_q, subj_args).fetchall()
    conn.close()
    subj_list = ["All Subjects"] + [r['subject_name'] for r in subj_rows]

    fc4, fc5, fc6 = st.columns(3)
    with fc4:
        sel_subj = st.selectbox("📚 Subject", subj_list, key="gr_subj")
        rpt_subj = None if sel_subj == "All Subjects" else sel_subj
    with fc5:
        from datetime import date as dt_date, timedelta
        rpt_from = st.date_input("📆 From Date",
                                  value=dt_date.today() - timedelta(days=90),
                                  key="gr_from")
    with fc6:
        rpt_to   = st.date_input("📆 To Date",
                                  value=dt_date.today(), key="gr_to")

    threshold_pct = st.slider("⚠️ Highlight students below (%)",
                               min_value=0, max_value=100, value=75, key="gr_thresh")

    st.markdown("---")
    if not st.button("📊 Generate Report", type="primary",
                     use_container_width=True, key="gr_run"):
        st.info("Set filters above and click **Generate Report**.")
        return

    # ── Query data ────────────────────────────────────────────────────────────
    conn  = get_connection()
    q     = """
        SELECT
            s.full_name        AS student_name,
            s.adm_no,
            s.department,
            s.division,
            s.semester,
            sa.subject_name,
            sa.present,
            sa.absent,
            sa.pct             AS subject_pct,
            u.period_start,
            u.period_end,
            u.uploaded_at,
            rr.total_pct,
            rr.risk_level
        FROM subject_attendance sa
        JOIN uploads u   ON sa.upload_id = u.id
        JOIN students s  ON sa.adm_no    = s.adm_no
        LEFT JOIN risk_reports rr
               ON rr.adm_no    = sa.adm_no
              AND rr.upload_id = sa.upload_id
        WHERE 1=1
    """
    args = []
    if rpt_dept: q += " AND u.department=?";            args.append(rpt_dept)
    if rpt_div:  q += " AND u.division=?";              args.append(rpt_div)
    if rpt_sem:  q += " AND u.semester LIKE ?";         args.append(f"%{rpt_sem}%")
    if rpt_subj: q += " AND sa.subject_name=?";         args.append(rpt_subj)
    q += (" AND (u.period_start >= ? OR u.period_end >= ? OR u.uploaded_at >= ?)")
    d_from = str(rpt_from)
    q += (" AND (u.period_end <= ? OR u.period_start <= ? OR u.uploaded_at <= ?)")
    d_to   = str(rpt_to)
    args += [d_from, d_from, d_from, d_to, d_to, d_to]
    q += " ORDER BY s.department, s.division, s.semester, sa.subject_name, sa.pct"

    rows = conn.execute(q, args).fetchall()
    conn.close()

    if not rows:
        st.warning("No data found for the selected filters and date range. "
                   "Try widening the date range or removing filters.")
        return

    df = pd.DataFrame([dict(r) for r in rows])

    # ── Summary banner ────────────────────────────────────────────────────────
    n_students = df['adm_no'].nunique()
    n_subjects = df['subject_name'].nunique()
    below_thresh = (df['subject_pct'] < threshold_pct).sum()
    avg_pct = round(df['subject_pct'].mean(), 1)

    s1,s2,s3,s4 = st.columns(4)
    s1.metric("👨‍🎓 Students",            n_students)
    s2.metric("📚 Subjects",             n_subjects)
    s3.metric(f"⚠️ Below {threshold_pct}%", below_thresh)
    s4.metric("📊 Avg Attendance",       f"{avg_pct}%")

    # Report period display
    min_date = df['period_start'].dropna().min() or str(rpt_from)
    max_date = df['period_end'].dropna().max()   or str(rpt_to)
    st.info(f"📆 Report Period: **{min_date}** to **{max_date}**  |  "
            f"🏛️ {rpt_dept or 'All Departments'}  |  "
            f"📅 {rpt_sem or 'All Semesters'}  |  "
            f"🔤 {rpt_div or 'All Divisions'}  |  "
            f"📚 {rpt_subj or 'All Subjects'}")

    # ── Subject-wise breakdown tabs ───────────────────────────────────────────
    st.markdown("### 📚 Subject-wise Attendance Breakdown")
    subjects_in_data = df['subject_name'].unique().tolist()

    if len(subjects_in_data) <= 8:
        sub_tabs = st.tabs([s[:30] for s in subjects_in_data])
        for tab, subj in zip(sub_tabs, subjects_in_data):
            with tab:
                _render_subject_report(df, subj, threshold_pct)
    else:
        sel_tab_subj = st.selectbox("Select Subject to View",
                                     subjects_in_data, key="gr_tab_subj")
        _render_subject_report(df, sel_tab_subj, threshold_pct)

    # ── Full student summary table ────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### 🧾 All Students Summary")

    # Pivot: one row per student, one col per subject
    pivot = df.pivot_table(
        index=['student_name','adm_no','department','division','semester'],
        columns='subject_name',
        values='subject_pct',
        aggfunc='mean'
    ).reset_index()
    pivot.columns.name = None
    pivot['Overall Avg %'] = pivot[subjects_in_data].mean(axis=1).round(1)
    pivot = pivot.sort_values('Overall Avg %')

    # Colour-code below threshold
    def _style_pct(v):
        try:
            v = float(v)
            if v < 50:  return 'background-color:#ffe0e0;color:#c00000'
            if v < threshold_pct: return 'background-color:#fff3cd;color:#856404'
            return ''
        except: return ''

    styled = pivot.style.applymap(_style_pct,
        subset=[c for c in pivot.columns if c in subjects_in_data or c=='Overall Avg %'])
    st.dataframe(styled, use_container_width=True, hide_index=True)

    # ── Download ──────────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("### 📥 Download Report")

    dl1, dl2 = st.columns(2)
    with dl1:
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            # Sheet 1: Summary pivot
            pivot.to_excel(writer, sheet_name='Student Summary', index=False)
            # Sheet 2: Raw data
            display_df = df[['student_name','adm_no','department','division',
                              'semester','subject_name','present','absent',
                              'subject_pct','total_pct','risk_level',
                              'period_start','period_end']].copy()
            display_df.columns = ['Student','Adm No','Dept','Div','Semester',
                                   'Subject','Present','Absent','Subject %',
                                   'Overall %','Risk Level','Period From','Period To']
            display_df.to_excel(writer, sheet_name='Detailed Data', index=False)
            # Sheet 3: Below threshold only
            below_df = display_df[display_df['Subject %'] < threshold_pct]
            below_df.to_excel(writer, sheet_name=f'Below {threshold_pct}%', index=False)
            # Sheet 4: Subject averages
            subj_avg = df.groupby('subject_name')['subject_pct'].agg(
                ['mean','min','max','count']
            ).reset_index()
            subj_avg.columns = ['Subject','Avg %','Min %','Max %','Records']
            subj_avg['Avg %'] = subj_avg['Avg %'].round(1)
            subj_avg.to_excel(writer, sheet_name='Subject Averages', index=False)
            # Sheet 5: Report info
            pd.DataFrame([{
                'Department'   : rpt_dept or 'All',
                'Division'     : rpt_div  or 'All',
                'Semester'     : rpt_sem  or 'All',
                'Subject'      : rpt_subj or 'All',
                'Period From'  : str(rpt_from),
                'Period To'    : str(rpt_to),
                'Threshold'    : f'< {threshold_pct}%',
                'Total Students': n_students,
                'Generated By' : st.session_state.user['full_name'],
                'Generated On' : datetime.now().strftime('%d %B %Y %H:%M'),
            }]).to_excel(writer, sheet_name='Report Info', index=False)
        buf.seek(0)
        st.download_button(
            "⬇️ Download Full Excel Report (5 sheets)",
            data=buf.getvalue(),
            file_name=(f"attendance_report_{rpt_dept or 'all'}_{rpt_div or 'all'}"
                       f"_{rpt_sem or 'all'}_{datetime.now().strftime('%Y%m%d')}.xlsx"),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

    with dl2:
        csv_buf = display_df.to_csv(index=False).encode('utf-8')
        st.download_button(
            "⬇️ Download CSV",
            data=csv_buf,
            file_name=f"attendance_report_{datetime.now().strftime('%Y%m%d')}.csv",
            mime="text/csv",
            use_container_width=True
        )


def _render_subject_report(df, subj, threshold_pct):
    """Render one subject's attendance table inside the report."""
    sdf = df[df['subject_name'] == subj].copy()
    sdf = sdf.sort_values('subject_pct')

    avg = round(sdf['subject_pct'].mean(), 1)
    below = (sdf['subject_pct'] < threshold_pct).sum()
    crit  = (sdf['subject_pct'] < 50).sum()

    m1,m2,m3,m4 = st.columns(4)
    m1.metric("👨‍🎓 Students",     sdf['adm_no'].nunique())
    m2.metric("📊 Class Average", f"{avg}%")
    m3.metric(f"⚠️ Below {threshold_pct}%", below)
    m4.metric("🔴 Below 50%",     crit)

    # Colour helper
    def _bg(v):
        if v < 50:           return "🔴"
        if v < threshold_pct: return "🟡"
        return "🟢"

    tbl = sdf[['student_name','adm_no','division','semester',
               'present','absent','subject_pct','period_start','period_end']].copy()
    tbl.columns = ['Student','Adm No','Div','Semester',
                   'Present','Absent','Attendance %','Period From','Period To']
    tbl.insert(0, 'Status', tbl['Attendance %'].apply(_bg))

    st.dataframe(tbl, use_container_width=True, hide_index=True,
        column_config={
            'Attendance %': st.column_config.ProgressColumn(
                format="%.1f%%", min_value=0, max_value=100)
        })


# =============================================================================
# ── MAIN ROUTER ───────────────────────────────────────────────────────────────
# =============================================================================
def main():
    if not st.session_state.logged_in:
        page_login()
        return

    portal = st.session_state.portal

    if portal == 'student':
        student_portal()
        return

    if portal == 'faculty':
        faculty_portal()
        return

    # Admin portal
    page, scope_dept, scope_div, scope_sem = admin_sidebar()

    if   "Dashboard"        in page: admin_dashboard()
    elif "Master Data"      in page: admin_master_data()
    elif "Upload"           in page: admin_upload()
    elif "All Students"     in page: admin_all_students()
    elif "At-Risk"          in page: admin_at_risk()
    elif "Blacklist"        in page: admin_blacklist()
    elif "Division Summary" in page: admin_division_summary()
    elif "Date Range"       in page: admin_date_range_report()
    elif "Weekly"           in page: admin_weekly_report()
    elif "End-Sem"          in page: admin_semester_report()
    elif "Generate Report"  in page: admin_generate_report()
    elif "WhatsApp"         in page: admin_whatsapp_alerts()
    elif "Communication"    in page: admin_communication()
    elif "History"          in page: admin_history()
    elif "User"             in page: admin_users()


if __name__ == "__main__":
    main()
