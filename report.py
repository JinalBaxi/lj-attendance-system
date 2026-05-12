# =============================================================================
# report.py — Generates all output: console display, CSV file, summary text
# =============================================================================

import csv
import os
from datetime import datetime
from config import (
    UNIVERSITY_NAME, DEPARTMENT, DIVISION,
    THRESHOLD_SAFE, REPORT_FILENAME, SUMMARY_FILENAME
)


# Risk level display symbols for the console
RISK_SYMBOLS = {
    'High Risk': '[HIGH RISK]',
    'Warning'  : '[WARNING]  ',
    'Safe'     : '[SAFE]     ',
}


def print_at_risk_report(analyzed_students):
    """
    Prints a formatted at-risk report to the console.
    Shows only Warning and High Risk students in detail.
    Safe students are summarised at the end.
    """
    at_risk = [s for s in analyzed_students if s['risk_level'] != 'Safe']
    safe    = [s for s in analyzed_students if s['risk_level'] == 'Safe']

    print("\n")
    print("=" * 70)
    print(f"  {UNIVERSITY_NAME} — Attendance Early Warning Report")
    print(f"  Department: {DEPARTMENT}  |  Division: {DIVISION}")
    print(f"  Generated : {datetime.now().strftime('%d %B %Y, %I:%M %p')}")
    print("=" * 70)

    if not at_risk:
        print("\n  All students are above the attendance threshold. No alerts.")
    else:
        print(f"\n  AT-RISK STUDENTS ({len(at_risk)} flagged)\n")
        print(f"  {'#':<4} {'Name':<38} {'Adm No':<16} {'%':>5} {'Score':>6} {'Level'}")
        print(f"  {'-'*4} {'-'*38} {'-'*16} {'-'*5} {'-'*6} {'-'*12}")

        for i, student in enumerate(at_risk, 1):
            symbol = RISK_SYMBOLS[student['risk_level']]
            print(
                f"  {i:<4} {student['name'][:38]:<38} "
                f"{student['adm_no']:<16} "
                f"{student['total_pct']:>4}% "
                f"{student['risk_score']:>5}  "
                f"{symbol}"
            )

        # Detail block — full explanation per at-risk student
        print(f"\n{'=' * 70}")
        print("  DETAILED RISK EXPLANATIONS")
        print(f"{'=' * 70}")

        for student in at_risk:
            print(f"\n  Student : {student['name']}")
            print(f"  Adm No  : {student['adm_no']}")
            print(f"  Overall : {student['total_pct']}%   "
                  f"(P={student['total_present']}, AB={student['total_absent']})")
            print(f"  Score   : {student['risk_score']}/100  "
                  f"-> {student['risk_level']}")
            print(f"  Reasons :")
            for reason in student['reasons']:
                print(f"    • {reason}")
            print(f"  Worst Subject : {student['worst_subject']} "
                  f"({student['worst_pct']}%)")
            print(f"  {'-' * 60}")

    # Safe students — just a count, no details cluttering the report
    print(f"\n  SAFE STUDENTS: {len(safe)} students are above {THRESHOLD_SAFE}%")
    print("=" * 70 + "\n")


def print_division_summary(stats, subject_names):
    """Prints the division-wide statistics block."""
    print("=" * 70)
    print("  DIVISION SUMMARY")
    print("=" * 70)
    print(f"  Total Students      : {stats['total_students']}")
    print(f"  Division Average    : {stats['avg_overall_pct']}%")
    print(f"  Students At Risk    : {stats['at_risk_count']} "
          f"({stats['at_risk_pct']}% of class)")
    print(f"\n  Subject-wise Averages:")

    for subj, avg in stats['subject_averages'].items():
        # Show a warning marker if the class average is below threshold
        flag = " <-- DEPT AVERAGE BELOW 75%" if avg < THRESHOLD_SAFE else ""
        short_name = subj[:40]
        print(f"    {short_name:<42} {avg:>5}%{flag}")
    print("=" * 70 + "\n")


def save_csv_report(analyzed_students, output_path=None):
    """
    Saves the full at-risk list to a CSV file.
    Each row = one student, with all subject %s included.
    """
    if output_path is None:
        output_path = REPORT_FILENAME

    with open(output_path, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)

        # --- Header Row ---
        header = [
            'Name', 'Adm No', 'Overall %',
            'Total Present', 'Total Absent',
            'Risk Score', 'Risk Level', 'Worst Subject', 'Worst %',
            'Reasons'
        ]
        # Add one column per subject
        if analyzed_students:
            for subj in analyzed_students[0]['subjects']:
                header.append(subj + ' %')
        writer.writerow(header)

        # --- Data Rows ---
        for s in analyzed_students:
            reasons_text = ' | '.join(s['reasons'])
            row = [
                s['name'],
                s['adm_no'],
                s['total_pct'],
                s['total_present'],
                s['total_absent'],
                s['risk_score'],
                s['risk_level'],
                s['worst_subject'],
                s['worst_pct'],
                reasons_text,
            ]
            for subj_data in s['subjects'].values():
                row.append(subj_data['pct'])
            writer.writerow(row)

    print(f"[REPORT] CSV saved to: {os.path.abspath(output_path)}")


def save_summary_text(stats, analyzed_students, output_path=None):
    """
    Saves a plain text summary report — ready to share with HOD or print.
    """
    if output_path is None:
        output_path = SUMMARY_FILENAME

    at_risk = [s for s in analyzed_students if s['risk_level'] != 'Safe']

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(f"{UNIVERSITY_NAME}\n")
        f.write(f"Attendance Early Warning Report\n")
        f.write(f"Department: {DEPARTMENT} | Division: {DIVISION}\n")
        f.write(f"Generated: {datetime.now().strftime('%d %B %Y, %I:%M %p')}\n")
        f.write("=" * 60 + "\n\n")

        f.write(f"SUMMARY\n")
        f.write(f"Total Students    : {stats['total_students']}\n")
        f.write(f"Division Average  : {stats['avg_overall_pct']}%\n")
        f.write(f"Students At Risk  : {stats['at_risk_count']}\n\n")

        f.write("AT-RISK STUDENTS\n")
        f.write("-" * 60 + "\n")
        for s in at_risk:
            f.write(f"\nName     : {s['name']}\n")
            f.write(f"Adm No   : {s['adm_no']}\n")
            f.write(f"Overall  : {s['total_pct']}%\n")
            f.write(f"Risk     : {s['risk_level']} (Score: {s['risk_score']}/100)\n")
            f.write(f"Reasons  :\n")
            for r in s['reasons']:
                f.write(f"  - {r}\n")

    print(f"[REPORT] Summary saved to: {os.path.abspath(output_path)}")
