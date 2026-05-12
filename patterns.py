# =============================================================================
# patterns.py — Phase 2: Advanced pattern detection beyond simple thresholds
#
# Detects:
#   1. Boundary students (75–80%) — at risk of falling below soon
#   2. Subject weakness profile — which subject drags them down most
#   3. Uniform vs selective absenteeism — absent in all vs specific subjects
#   4. Division-level subject problem detection
#   5. Peer comparison — how far below class average each student is
# =============================================================================

from config import THRESHOLD_SAFE


def detect_boundary_students(students):
    """
    Finds students who are just above 75% — they are one bad week away from
    being flagged. These are 'Early Warning' students to watch closely.

    Returns list of students with 75% <= total_pct <= 80%
    """
    boundary = []
    for s in students:
        pct = s['total_pct']
        if THRESHOLD_SAFE <= pct <= 80:
            s['boundary_flag'] = True
            s['boundary_margin'] = round(pct - THRESHOLD_SAFE, 1)
            boundary.append(s)
        else:
            s['boundary_flag'] = False
            s['boundary_margin'] = None
    return boundary


def classify_absence_pattern(student):
    """
    Determines whether a student's absenteeism is:
        - 'uniform'   : absent roughly equally across all subjects
        - 'selective' : mostly absent in specific subjects only
        - 'critical'  : below 50% in one or more subjects

    This is important for recommendations:
        Uniform   → general motivation / personal issue
        Selective → subject-specific difficulty or scheduling clash
        Critical  → immediate intervention needed
    """
    subjects  = student['subjects']
    pct_values = [data['pct'] for data in subjects.values()]

    if not pct_values:
        return 'unknown'

    min_pct = min(pct_values)
    max_pct = max(pct_values)
    spread  = max_pct - min_pct   # How spread out the attendance is

    # Critical: any subject below 50%
    if min_pct < 50:
        pattern = 'critical'
    # Selective: large spread between subjects (>20%)
    elif spread > 20:
        pattern = 'selective'
    # Uniform: all subjects roughly similar attendance
    else:
        pattern = 'uniform'

    student['absence_pattern'] = pattern
    return pattern


def compute_peer_comparison(student, division_avg_pct):
    """
    Compares a student's overall % to the division average.
    Adds 'peer_gap' field: negative means below average, positive means above.

    Example: student 52%, division avg 72.6% → peer_gap = -20.6
    """
    peer_gap = round(student['total_pct'] - division_avg_pct, 1)
    student['peer_gap'] = peer_gap
    student['peer_status'] = 'below average' if peer_gap < 0 else 'above average'
    return peer_gap


def find_division_problem_subjects(students, subject_names, threshold=75):
    """
    Identifies subjects where the DIVISION AVERAGE is below threshold.
    These are structural problems — not just individual student issues.

    Returns list of (subject_name, avg_pct) tuples sorted by avg_pct ascending.
    """
    problem_subjects = []
    for subj in subject_names:
        values = [s['subjects'][subj]['pct'] for s in students if subj in s['subjects']]
        if not values:
            continue
        avg = round(sum(values) / len(values), 1)
        if avg < threshold:
            problem_subjects.append((subj, avg))

    # Sort: worst subject first
    problem_subjects.sort(key=lambda x: x[1])
    return problem_subjects


def build_weakness_profile(student):
    """
    For each student, rank their subjects from worst to best attendance.
    Returns a list of (subject_name, pct) sorted ascending (worst first).

    Used to generate targeted recommendations like:
        "Focus on improving attendance in Data Structure Lab (14%)"
    """
    subjects = student['subjects']
    ranked   = sorted(subjects.items(), key=lambda x: x[1]['pct'])
    profile  = [(name, data['pct']) for name, data in ranked]
    student['weakness_profile'] = profile
    return profile


def generate_recommendation(student):
    """
    Generates a plain-English recommendation for each student
    based on their pattern, score, and worst subject.

    Example outputs:
        "Attend all remaining classes. Focus urgently on Data Structure Lab."
        "Your attendance is borderline. One absent week will trigger a warning."
        "Discuss with your subject teacher for Python Programming immediately."
    """
    pattern   = student.get('absence_pattern', 'uniform')
    pct       = student['total_pct']
    level     = student['risk_level']
    worst_sub = student.get('worst_subject', 'N/A')
    worst_pct = student.get('worst_pct', 0)

    if level == 'Safe':
        if student.get('boundary_flag'):
            return (
                f"Your attendance ({pct}%) is just above the required 75%. "
                f"Attend all classes consistently to stay safe."
            )
        return f"Attendance is satisfactory ({pct}%). Keep it up."

    if level == 'High Risk':
        if pattern == 'critical':
            return (
                f"URGENT: Overall attendance is {pct}%. "
                f"Critically low in '{worst_sub}' ({worst_pct}%). "
                f"Meet your HOD immediately and attend all remaining classes."
            )
        elif pattern == 'selective':
            return (
                f"Attendance is {pct}%. Absence is concentrated in specific subjects. "
                f"Focus especially on '{worst_sub}' ({worst_pct}%). "
                f"Speak to the subject teacher for support."
            )
        else:
            return (
                f"Attendance is {pct}% — uniformly low across all subjects. "
                f"This indicates a general attendance problem. "
                f"Immediate counselling and parental communication recommended."
            )

    # Warning level
    return (
        f"Attendance ({pct}%) is below the required 75%. "
        f"Weakest subject: '{worst_sub}' ({worst_pct}%). "
        f"Improve attendance immediately to avoid being detained."
    )


def run_pattern_analysis(students, subject_names, division_avg_pct):
    """
    Runs all pattern detection functions on every student.
    Enriches each student dict with pattern fields.
    Returns the enriched student list.
    """
    print("\n[PATTERNS] Running Phase 2 pattern detection...")

    boundary_count = 0
    pattern_counts = {'critical': 0, 'selective': 0, 'uniform': 0, 'unknown': 0}

    for student in students:
        # 1. Subject weakness profile (rank subjects worst to best)
        build_weakness_profile(student)

        # 2. Classify absence pattern
        pattern = classify_absence_pattern(student)
        pattern_counts[pattern] += 1

        # 3. Peer comparison
        compute_peer_comparison(student, division_avg_pct)

        # 4. Generate recommendation
        student['recommendation'] = generate_recommendation(student)

    # 5. Boundary detection (safe students near the edge)
    boundary_students = detect_boundary_students(students)
    boundary_count = len(boundary_students)

    # 6. Division-wide problem subjects
    problem_subjects = find_division_problem_subjects(students, subject_names)

    print(f"[PATTERNS] Absence patterns: {pattern_counts}")
    print(f"[PATTERNS] Boundary students (75-80%): {boundary_count}")
    print(f"[PATTERNS] Division problem subjects  : {len(problem_subjects)}")
    for subj, avg in problem_subjects:
        print(f"           • {subj[:50]}: {avg}%")

    return students, problem_subjects, boundary_students
