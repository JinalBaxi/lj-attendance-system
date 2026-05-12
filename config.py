# =============================================================================
# config.py — Central settings for the Early Warning System
# Change values here to adjust system behaviour without touching other files
# =============================================================================

# --- Attendance Thresholds ---
THRESHOLD_SAFE     = 75   # % and above → student is Safe
THRESHOLD_WARNING  = 60   # % between 60-74 → Warning zone
# Below 60% → automatically High Risk

# --- Risk Score Boundaries ---
# Each rule adds points; final score determines the risk label
SCORE_SAFE      = 30   # 0-29  → Safe
SCORE_WARNING   = 50   # 30-49 → Warning
                       # 50+   → High Risk

# --- Risk Scoring Rules (points added per condition) ---
SCORE_RULES = {
    "below_75_overall"       : 20,   # Overall attendance < 75%
    "below_60_overall"       : 15,   # Additionally below 60%  (stacks with above)
    "below_50_overall"       : 15,   # Additionally below 50%  (stacks with above)
    "subject_below_75"       : 5,    # Per subject that is below 75%
    "subject_below_50"       : 10,   # Per subject critically low (replaces above 5)
    "three_or_more_subjects" : 10,   # Bonus: 3+ subjects below threshold
}

# --- University / Department Info ---
UNIVERSITY_NAME = "LJ University"
DEPARTMENT      = "MCA"             # Default department shown in reports
DIVISION        = "B"               # Will be overridden when filename is parsed

# --- Column positions in the Excel file (0-indexed) ---
# These match YOUR actual file structure exactly
COL_SERIAL   = 0    # '#' column
COL_NAME     = 1    # Student Name
COL_ADM_NO   = 2    # Admission Number
COL_SUBJECTS_START = 3   # First subject's Present column
COLS_PER_SUBJECT   = 3   # Each subject has: Present, Absent, %
COL_TOTAL_PRESENT  = 24  # Last 3 cols: Total Present
COL_TOTAL_ABSENT   = 25  # Total Absent
COL_TOTAL_PCT      = 26  # Total %

# --- Excel Header Row Numbers (1-indexed, as in Excel) ---
ROW_SUBJECT_NAMES = 3   # Row containing subject names
ROW_DATA_START    = 5   # First row with actual student data

# --- Output Settings ---
REPORT_FILENAME   = "at_risk_report.csv"
SUMMARY_FILENAME  = "summary_report.txt"
