# =============================================================================
# main.py — Entry point. Run this file to execute the full Phase 1 pipeline.
#
# Usage:
#   python main.py
#   python main.py "path/to/your/file.xlsx"
#
# Pipeline:
#   1. Parse Excel file      (parser.py)
#   2. Validate data         (validator.py)
#   3. Analyze risk          (analyzer.py)
#   4. Generate reports      (report.py)
# =============================================================================

import sys
import os

# Import our own modules
from parser    import parse_attendance_file
from validator import validate_students, print_validation_summary
from analyzer  import analyze_all_students, compute_division_stats
from report    import (
    print_at_risk_report,
    print_division_summary,
    save_csv_report,
    save_summary_text
)
from config import DIVISION, DEPARTMENT


def run_pipeline(filepath):
    """
    Runs the complete Phase 1 pipeline on the given Excel file.

    Steps:
        1. Parse  → Read the Excel, extract subjects and students
        2. Validate → Check for missing/invalid data
        3. Analyze  → Calculate risk scores and reasons
        4. Report   → Print to console, save CSV and TXT
    """

    # ------------------------------------------------------------------
    # STEP 1: Parse the Excel file
    # ------------------------------------------------------------------
    if not os.path.exists(filepath):
        print(f"\n[ERROR] File not found: {filepath}")
        print("Please check the file path and try again.")
        return

    subject_names, raw_students = parse_attendance_file(filepath)

    if not raw_students:
        print("[ERROR] No student records found in the file.")
        return

    # ------------------------------------------------------------------
    # STEP 2: Validate and clean the data
    # ------------------------------------------------------------------
    valid_students, invalid_records = validate_students(raw_students)
    print_validation_summary(valid_students, invalid_records)

    # ------------------------------------------------------------------
    # STEP 3: Analyze — compute risk scores for all students
    # ------------------------------------------------------------------
    analyzed_students = analyze_all_students(valid_students)

    # Compute division-level statistics for the summary section
    division_stats = compute_division_stats(analyzed_students, subject_names)

    # ------------------------------------------------------------------
    # STEP 4: Generate Reports
    # ------------------------------------------------------------------

    # 4a. Print division summary (class-wide stats)
    print_division_summary(division_stats, subject_names)

    # 4b. Print at-risk student list with explanations
    print_at_risk_report(analyzed_students)

    # 4c. Save CSV report (open with Excel)
    save_csv_report(analyzed_students)

    # 4d. Save plain text summary
    save_summary_text(division_stats, analyzed_students)

    print("\n[DONE] Phase 1 complete. Check the output files in this folder.\n")


# =============================================================================
# Entry point — this block runs when you type: python main.py
# =============================================================================
if __name__ == "__main__":

    # Accept file path as a command-line argument, OR use the default path
    if len(sys.argv) > 1:
        # User passed a path: python main.py "C:/path/to/file.xlsx"
        input_file = sys.argv[1]
    else:
        # Default: use the file you shared with us
        input_file = r"C:\Users\Administrator\Downloads\Div-B OOPJ attendance.xlsx"

    print("\n" + "=" * 70)
    print("  AI-Driven Attendance Pattern Early Warning System")
    print(f"  {DEPARTMENT} Department | Division {DIVISION}")
    print("=" * 70)

    run_pipeline(input_file)
