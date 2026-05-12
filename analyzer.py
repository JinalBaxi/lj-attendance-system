# =============================================================================
# analyzer.py — The brain of the system
#
# What it does:
#   • Calculates a Risk Score (0–100) for every student
#   • Applies multiple rules from config.py
#   • Generates a human-readable explanation for each student
#   • Labels students: Safe / Warning / High Risk
# =============================================================================

from config import (
    THRESHOLD_SAFE, THRESHOLD_WARNING,
    SCORE_SAFE, SCORE_WARNING,
    SCORE_RULES
)


def analyze_student(student):
    """
    Runs all risk rules on a single student and returns an enriched dict.

    Input : student dict from parser.py
    Output: same dict + added keys:
        risk_score   : int (0–100)
        risk_level   : str ('Safe' / 'Warning' / 'High Risk')
        reasons      : list of human-readable explanation strings
        worst_subject: name of subject with lowest attendance %
    """
    score   = 0       # Risk score starts at 0 (no risk)
    reasons = []      # List of explanation strings

    total_pct = student['total_pct']
    subjects  = student['subjects']

    # -------------------------------------------------------------------------
    # RULE 1: Overall attendance below 75%
    # -------------------------------------------------------------------------
    if total_pct < THRESHOLD_SAFE:
        score += SCORE_RULES['below_75_overall']
        reasons.append(
            f"Overall attendance is {total_pct}% — below the required {THRESHOLD_SAFE}%"
        )

        # RULE 2: Extra points for being below 60%
        if total_pct < THRESHOLD_WARNING:
            score += SCORE_RULES['below_60_overall']
            reasons.append(f"Severely low attendance — below {THRESHOLD_WARNING}%")

            # RULE 3: Extra points for being below 50%
            if total_pct < 50:
                score += SCORE_RULES['below_50_overall']
                reasons.append("Critically low attendance — below 50%")

    # -------------------------------------------------------------------------
    # RULE 4: Subject-wise analysis — check each subject individually
    # -------------------------------------------------------------------------
    subjects_below_threshold = []   # Track which subjects are weak
    worst_pct     = 100
    worst_subject = None

    for subject_name, data in subjects.items():
        sub_pct = data['pct']

        # Track the subject with lowest attendance
        if sub_pct < worst_pct:
            worst_pct     = sub_pct
            worst_subject = subject_name

        if sub_pct < THRESHOLD_SAFE:
            subjects_below_threshold.append(subject_name)

            if sub_pct < 50:
                # Critical in this subject — higher penalty
                score += SCORE_RULES['subject_below_50']
                reasons.append(
                    f"Critically low in '{subject_name}': {sub_pct}%"
                )
            else:
                # Below 75% but not critical
                score += SCORE_RULES['subject_below_75']
                reasons.append(
                    f"Below threshold in '{subject_name}': {sub_pct}%"
                )

    # -------------------------------------------------------------------------
    # RULE 5: Bonus penalty if 3 or more subjects are below threshold
    # -------------------------------------------------------------------------
    if len(subjects_below_threshold) >= 3:
        score += SCORE_RULES['three_or_more_subjects']
        count = len(subjects_below_threshold)
        reasons.append(
            f"Weak in {count} subjects simultaneously — indicates a pattern"
        )

    # -------------------------------------------------------------------------
    # Cap score at 100 (just in case multiple rules stack very high)
    # -------------------------------------------------------------------------
    score = min(score, 100)

    # -------------------------------------------------------------------------
    # Determine Risk Level based on final score
    # -------------------------------------------------------------------------
    if score < SCORE_SAFE:
        risk_level = "Safe"
    elif score < SCORE_WARNING:
        risk_level = "Warning"
    else:
        risk_level = "High Risk"

    # If no reasons were added, student is genuinely safe
    if not reasons:
        reasons.append(f"Attendance is {total_pct}% — above required threshold.")

    # Add results back to the student dict
    student['risk_score']    = score
    student['risk_level']    = risk_level
    student['reasons']       = reasons
    student['worst_subject'] = worst_subject
    student['worst_pct']     = worst_pct
    student['subjects_below_threshold'] = subjects_below_threshold

    return student


def analyze_all_students(students):
    """
    Runs analyze_student() on every student and returns sorted results.
    Students are sorted by risk_score descending (highest risk first).
    """
    print("\n[ANALYZER] Running risk analysis on all students...")

    analyzed = [analyze_student(s) for s in students]

    # Sort: highest risk score at the top
    analyzed.sort(key=lambda s: s['risk_score'], reverse=True)

    # Print quick summary counts
    counts = {'High Risk': 0, 'Warning': 0, 'Safe': 0}
    for s in analyzed:
        counts[s['risk_level']] += 1

    print(f"[ANALYZER] Results:")
    print(f"           High Risk : {counts['High Risk']} students")
    print(f"           Warning   : {counts['Warning']} students")
    print(f"           Safe      : {counts['Safe']} students")

    return analyzed


def compute_division_stats(students, subject_names):
    """
    Computes class-wide (division-level) statistics:
        - Average overall attendance %
        - Per-subject average %
        - % of students at risk

    Used for the summary dashboard section.
    """
    total_students = len(students)
    if total_students == 0:
        return {}

    # Overall average
    avg_overall = sum(s['total_pct'] for s in students) / total_students

    # Per-subject averages
    subject_avgs = {}
    for subj in subject_names:
        values = [s['subjects'][subj]['pct'] for s in students if subj in s['subjects']]
        subject_avgs[subj] = round(sum(values) / len(values), 1) if values else 0

    # At-risk count
    at_risk_count = sum(1 for s in students if s['risk_level'] != 'Safe')

    return {
        'total_students'  : total_students,
        'avg_overall_pct' : round(avg_overall, 1),
        'subject_averages': subject_avgs,
        'at_risk_count'   : at_risk_count,
        'at_risk_pct'     : round((at_risk_count / total_students) * 100, 1),
    }
