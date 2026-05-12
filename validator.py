# =============================================================================
# validator.py — Cleans and validates parsed student data before analysis
#
# What it does:
#   1. Checks every student record for missing or invalid data
#   2. Cross-verifies that % matches Present/(Present+Absent)*100
#   3. Flags duplicate admission numbers
#   4. Returns clean records + a list of issues found
# =============================================================================

from config import THRESHOLD_SAFE   # 75% threshold


def validate_students(students):
    """
    Takes the raw list of student dicts from parser.py
    Returns:
        valid_students  : list of clean, usable records
        invalid_records : list of (student_name, issue_description)
    """
    valid_students  = []
    invalid_records = []
    seen_adm_nos    = set()    # To catch duplicate admission numbers

    for student in students:
        issues = []   # Issues found for this particular student

        # --- Check 1: Name must not be blank ---
        if not student.get('name'):
            invalid_records.append(('UNKNOWN', 'Student name is missing'))
            continue    # Skip this record entirely

        name = student['name']

        # --- Check 2: Admission number must exist ---
        if not student.get('adm_no'):
            issues.append('Missing admission number')

        # --- Check 3: No duplicate admission numbers ---
        elif student['adm_no'] in seen_adm_nos:
            issues.append(f"Duplicate admission number: {student['adm_no']}")
        else:
            seen_adm_nos.add(student['adm_no'])

        # --- Check 4: Total % must be between 0 and 100 ---
        total_pct = student.get('total_pct', -1)
        if not (0 <= total_pct <= 100):
            issues.append(f"Invalid total attendance %: {total_pct}")

        # --- Check 5: Cross-verify total % using Present and Absent counts ---
        total_p = student.get('total_present', 0)
        total_a = student.get('total_absent', 0)
        total_classes = total_p + total_a

        if total_classes > 0:
            calculated_pct = round((total_p / total_classes) * 100)
            # Allow ±2% difference due to rounding in the source system
            if abs(calculated_pct - total_pct) > 2:
                issues.append(
                    f"% mismatch: file says {total_pct}% "
                    f"but calculated {calculated_pct}% "
                    f"(P={total_p}, AB={total_a})"
                )

        # --- Check 6: Each subject % must be 0–100 ---
        for subject_name, data in student.get('subjects', {}).items():
            pct = data.get('pct', -1)
            if not (0 <= pct <= 100):
                issues.append(f"Invalid % in '{subject_name}': {pct}")

        # --- Record the outcome ---
        if issues:
            # Still include the student in valid list but flag the issues
            student['validation_issues'] = issues
            invalid_records.append((name, ' | '.join(issues)))
            # We still analyse this student — don't discard, just flag
            valid_students.append(student)
        else:
            student['validation_issues'] = []
            valid_students.append(student)

    return valid_students, invalid_records


def print_validation_summary(valid_students, invalid_records):
    """Prints a human-readable validation report to the console."""
    print(f"\n[VALIDATOR] Total records processed : {len(valid_students)}")

    if not invalid_records:
        print("[VALIDATOR] All records are clean — no issues found.")
        return

    print(f"[VALIDATOR] Records with issues     : {len(invalid_records)}")
    print("[VALIDATOR] Issues found:")
    for name, issue in invalid_records:
        print(f"   ⚠  {name}: {issue}")
