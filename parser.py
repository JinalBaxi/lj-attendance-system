# =============================================================================
# parser.py — Reads your Excel attendance file and converts it to a clean
#             Python list of dictionaries (one dict per student)
# =============================================================================

import openpyxl                  # Library to read .xlsx files
from config import (             # Import our settings
    COL_NAME, COL_ADM_NO,
    COL_SUBJECTS_START, COLS_PER_SUBJECT,
    COL_TOTAL_PRESENT, COL_TOTAL_ABSENT, COL_TOTAL_PCT,
    ROW_SUBJECT_NAMES, ROW_DATA_START
)


def extract_subject_names(worksheet):
    """
    Reads Row 3 of the Excel file and returns a list of subject names.

    Your file has subjects spread across every 3rd column starting at col 4
    (index 3). We skip None values to get only the real subject names.

    Example output:
        ['Python Programming', 'Communication and Technical Report Writing', ...]
    """
    subject_names = []

    # Get every cell in row 3 (ROW_SUBJECT_NAMES = 3)
    row = list(worksheet.iter_rows(
        min_row=ROW_SUBJECT_NAMES,
        max_row=ROW_SUBJECT_NAMES,
        values_only=True
    ))[0]

    # Subject names appear at columns: 3, 6, 9, 12 ... (0-indexed)
    # We step through every 3rd column starting from COL_SUBJECTS_START
    col = COL_SUBJECTS_START
    while col < COL_TOTAL_PRESENT:  # Stop before the Total column
        cell_value = row[col]
        if cell_value is not None:
            # Clean up the name: remove trailing parentheses like "()"
            clean_name = str(cell_value).replace("()", "").strip()
            subject_names.append(clean_name)
        col += COLS_PER_SUBJECT   # Move to the next subject (3 columns ahead)

    return subject_names


def parse_student_row(row, subject_names):
    """
    Converts one row of Excel data into a clean dictionary for one student.

    Input  (row): tuple like (1, 'DHRUVA ...', 25004401110006, 54, 13, 80, ...)
    Output (dict): {
        'name': 'DHRUVA JAGDISHKUMAR THAKKAR',
        'adm_no': '25004401110006',
        'subjects': {
            'Python Programming': {'present': 54, 'absent': 13, 'pct': 80},
            ...
        },
        'total_present': 236,
        'total_absent': 63,
        'total_pct': 78
    }
    """
    student = {}

    # Basic identity fields
    student['name'] = str(row[COL_NAME]).strip() if row[COL_NAME] else None
    # Admission number can be numeric (int) or alphanumeric — handle both safely
    try:
        student['adm_no'] = str(int(row[COL_ADM_NO])) if row[COL_ADM_NO] else None
    except (TypeError, ValueError):
        student['adm_no'] = str(row[COL_ADM_NO]).strip() if row[COL_ADM_NO] else None

    # Subject-wise attendance — loop through each subject
    student['subjects'] = {}
    for i, subject_name in enumerate(subject_names):
        # Calculate column positions for this subject
        present_col = COL_SUBJECTS_START + (i * COLS_PER_SUBJECT)      # e.g. 3, 6, 9...
        absent_col  = present_col + 1                                    # e.g. 4, 7, 10...
        pct_col     = present_col + 2                                    # e.g. 5, 8, 11...

        student['subjects'][subject_name] = {
            'present': int(row[present_col]) if row[present_col] is not None else 0,
            'absent' : int(row[absent_col])  if row[absent_col]  is not None else 0,
            'pct'    : float(row[pct_col])   if row[pct_col]     is not None else 0.0,
        }

    # Overall totals (last 3 columns of the row)
    student['total_present'] = int(row[COL_TOTAL_PRESENT])   if row[COL_TOTAL_PRESENT] is not None else 0
    student['total_absent']  = int(row[COL_TOTAL_ABSENT])    if row[COL_TOTAL_ABSENT]  is not None else 0
    student['total_pct']     = float(row[COL_TOTAL_PCT])     if row[COL_TOTAL_PCT]     is not None else 0.0

    return student


# =============================================================================
# LJK FORMAT PARSER
# =============================================================================

def _parse_roman_numeral(text):
    """Extract first Roman numeral found in text and convert to integer."""
    import re
    text = str(text).upper()
    roman_map = [
        ('XVIII',18),('XVII',17),('XVI',16),('XV',15),('XIV',14),
        ('XIII',13),('XII',12),('XI',11),('XIX',19),('XX',20),
        ('VIII',8),('VII',7),('VI',6),('IV',4),('IX',9),
        ('III',3),('II',2),('I',1),('X',10),('V',5),
    ]
    # Try to find a Roman numeral token
    pattern = r'\b(X{0,2}(?:IX|IV|V?I{0,3}))\b'
    matches = re.findall(pattern, text)
    for m in reversed(matches):
        m = m.strip()
        if not m:
            continue
        for r, n in roman_map:
            if m == r:
                return n
    return 1


def _extract_dept_from_text(text):
    """Guess department abbreviation from cell text."""
    t = str(text).upper()
    if 'MCA' in t:  return 'MCA'
    if 'MSC' in t or 'M.SC' in t: return 'MSc IT'
    if 'BCA' in t:  return 'BCA'
    if 'BSC' in t or 'B.SC' in t: return 'BSc IT'
    return t.strip()[:20]


def parse_ljk_format(filepath):
    """
    Parses LJK University multi-sheet attendance Excel format.

    Sheet layout (0-indexed rows):
        Row 0  : University name
        Row 1  : Department name  (e.g. "MCA Department")
        Row 2  : Semester info    (e.g. "SEM-II / Sem II")
        Row 3  : (misc)
        Row 4  : Division info    (e.g. "DIV-A")
        Row 5  : Subject Name     (blank → "Overall Attendance")
        Row 6  : (misc)
        Row 7  : Lecture numbers  (cols 4+ = 1, 2, 3 … N)
        Row 8  : Column headers
        Row 9+ : Student data
                   col 2 = Enrollment / Adm No
                   col 3 = Student Name
                   col 4+ = Roll No string if Present, empty if Absent

    Returns a list of dicts — one per sheet — each containing:
        {
          'sheet_name'    : str,
          'department'    : str,
          'semester'      : int,
          'division'      : str,
          'subject_name'  : str,
          'total_lectures': int,
          'students'      : [
              {
                'adm_no'       : str,
                'name'         : str,
                'total_present': int,
                'total_absent' : int,
                'total_pct'    : float,
                'subjects'     : { subject_name: {'present':int,'absent':int,'pct':float} }
              }, ...
          ]
        }
    """
    import openpyxl

    wb = openpyxl.load_workbook(filepath, data_only=True)
    results = []

    for sheet_name in wb.sheetnames:
        ws  = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))

        if len(rows) < 10:
            print(f"[LJK] Skipping sheet '{sheet_name}' — fewer than 10 rows")
            continue

        # ── Metadata extraction ─────────────────────────────────────────────
        dept_raw  = rows[1][0] if len(rows[1]) > 0 else ''
        sem_raw   = rows[2][0] if len(rows[2]) > 0 else ''
        subj_raw  = rows[5][0] if len(rows) > 5 and len(rows[5]) > 0 else ''

        department   = _extract_dept_from_text(dept_raw or '')
        semester_num = _parse_roman_numeral(sem_raw or '')

        subject_name = str(subj_raw).strip() if subj_raw else ''
        if not subject_name or subject_name.lower() in ('none', 'nan', ''):
            subject_name = 'Overall Attendance'

        # Division from sheet name: "Div-A" → "A", "B" → "B"
        raw_div = sheet_name.strip().split('-')[-1].strip()
        division = raw_div[0].upper() if raw_div else sheet_name[0].upper()

        # ── Count lecture columns ───────────────────────────────────────────
        # Lecture numbers are in row 7 (0-indexed), cols 4 onward
        lecture_row = rows[7] if len(rows) > 7 else []
        total_lectures = sum(
            1 for i, v in enumerate(lecture_row)
            if i >= 4 and v is not None and str(v).strip() not in ('', 'None')
        )
        if total_lectures == 0:
            # Fallback: count non-None cols in header row (row 8)
            header_row = rows[8] if len(rows) > 8 else []
            total_lectures = sum(
                1 for i, v in enumerate(header_row)
                if i >= 4 and v is not None and str(v).strip() not in ('', 'None')
            )
        if total_lectures == 0:
            total_lectures = max(0, (ws.max_column or 4) - 4)

        print(f"[LJK] Sheet '{sheet_name}' → Dept={department}, Sem={semester_num}, "
              f"Div={division}, Subject='{subject_name}', Lectures={total_lectures}")

        # ── Parse student rows ──────────────────────────────────────────────
        students = []
        for row in rows[9:]:
            if not row or len(row) < 4:
                continue

            adm_raw  = row[2]
            name_raw = row[3]

            # Skip rows with no enrollment number
            if adm_raw is None:
                continue
            try:
                adm_no = str(int(float(str(adm_raw)))).strip()
            except (ValueError, TypeError):
                adm_no = str(adm_raw).strip()
            if not adm_no or adm_no.lower() in ('none', 'nan', ''):
                continue

            # Skip rows with no name
            if not name_raw or str(name_raw).strip().lower() in ('none', 'nan', ''):
                continue
            name = str(name_raw).strip().upper()

            # Count present lectures
            if total_lectures > 0:
                lecture_cells = row[4: 4 + total_lectures]
            else:
                lecture_cells = row[4:]

            present = sum(
                1 for v in lecture_cells
                if v is not None and str(v).strip() not in ('', 'None', 'nan')
            )
            absent  = (total_lectures - present) if total_lectures > 0 else 0
            pct     = round(present / total_lectures * 100, 2) if total_lectures > 0 else 0.0

            students.append({
                'adm_no'        : adm_no,
                'name'          : name,
                'total_present' : present,
                'total_absent'  : absent,
                'total_pct'     : pct,
                'subjects'      : {
                    subject_name: {
                        'present': present,
                        'absent' : absent,
                        'pct'    : pct,
                    }
                },
            })

        print(f"[LJK]   → {len(students)} students parsed")
        results.append({
            'sheet_name'    : sheet_name,
            'department'    : department,
            'semester'      : semester_num,
            'division'      : division,
            'subject_name'  : subject_name,
            'total_lectures': total_lectures,
            'students'      : students,
        })

    return results


def parse_attendance_file(filepath):
    """
    Main function: opens the Excel file, reads all students, and returns:
        - subject_names : list of subject strings
        - students      : list of student dictionaries

    Usage:
        subjects, students = parse_attendance_file("Div-B OOPJ attendance.xlsx")
    """
    print(f"\n[PARSER] Opening file: {filepath}")

    # Load the workbook (read_only=False so merged cells are handled)
    workbook  = openpyxl.load_workbook(filepath)
    worksheet = workbook.active      # Use the first (active) sheet

    # Step 1: Get subject names from row 3
    subject_names = extract_subject_names(worksheet)
    print(f"[PARSER] Detected {len(subject_names)} subjects:")
    for name in subject_names:
        print(f"         • {name}")

    # Step 2: Read all student rows (starting from ROW_DATA_START = row 5)
    students = []
    skipped  = 0

    for row in worksheet.iter_rows(min_row=ROW_DATA_START, values_only=True):
        # Skip completely empty rows
        if row[0] is None:
            continue

        # Skip rows where the first column is NOT a number
        # (catches extra header rows like "Student Name", "Sr No", etc.)
        try:
            int(row[0])
        except (TypeError, ValueError):
            skipped += 1
            continue

        # Skip rows where student name is missing
        if row[COL_NAME] is None:
            skipped += 1
            continue

        student = parse_student_row(row, subject_names)
        students.append(student)

    print(f"[PARSER] Parsed {len(students)} students. Skipped {skipped} empty rows.")
    return subject_names, students
