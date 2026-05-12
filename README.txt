==========================================================
  AI-DRIVEN ATTENDANCE EARLY WARNING SYSTEM
  LJ University — MCA Department
==========================================================

PROJECT OVERVIEW
----------------
An AI-powered attendance monitoring system that:
- Tracks student attendance across all divisions
- Calculates risk scores using intelligent rules
- Identifies at-risk / blacklisted students early
- Sends WhatsApp alerts to students and parents
- Supports multi-division LJK Excel import
- Provides faculty and admin dashboards

TECH STACK
----------
- Python 3.x
- Streamlit (Web UI)
- SQLite (Database)
- Pandas + OpenPyXL (Excel processing)
- Plotly (Charts)

HOW TO RUN
----------
OPTION 1 (Easy):
  Double-click  start.bat

OPTION 2 (Manual):
  1. Open Command Prompt
  2. cd /d "D:\jinal\claude project"
  3. pip install -r requirements.txt
  4. python -m streamlit run app.py

OPTION 3 (From start menu):
  Search "Command Prompt", run:
  python -m streamlit run "D:\jinal\claude projectpp.py"

The app opens in your browser at:  http://localhost:8501

DEFAULT LOGIN CREDENTIALS
--------------------------
  Username : admin
  Password : admin123
  Role     : Super Admin

KEY FEATURES
------------
1. ADMIN PORTAL
   - Master Data: Departments, Semesters, Divisions, Students
   - Upload Attendance: Standard format OR LJK multi-division Excel
   - At-Risk Report: Real-time risk classification
   - Blacklist Engine: Configurable defaulter thresholds
   - Faculty Management: Add faculty, assign subjects
   - WhatsApp Alerts: One-click student/parent messages
   - Division Summary & Analytics

2. FACULTY PORTAL
   - View assigned subjects and divisions
   - Upload attendance for their subjects
   - See at-risk students for their classes
   - Defaulter list for their division

3. ATTENDANCE IMPORT FORMATS
   a) Standard Format: Row 3=Subjects, Row 5+=Students
   b) LJK Format: Multi-sheet Excel (Div-A to Div-E)
      Auto-detects: Dept, Semester, Division from each sheet

FILE STRUCTURE
--------------
  app.py           - Main Streamlit application
  database.py      - SQLite database layer
  parser.py        - Excel file parser (Standard + LJK format)
  analyzer.py      - Risk score engine
  validator.py     - Data validation
  patterns.py      - Absence pattern detection
  communication.py - WhatsApp/email message generator
  config.py        - System configuration
  start.bat        - Windows quick launcher
  requirements.txt - Python package list

DATABASE
--------
  attendance_system.db (auto-created on first run)
  Contains: students, attendance, risk reports, 
            faculty, uploads, blacklist data

==========================================================
