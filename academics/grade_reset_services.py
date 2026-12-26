from academics.models import SubjectGrade, SubjectGradeScheme, SubjectGradeSchemeEntry


def reset_grade_inputs_for_term(term, *, force=False):
    """Prepare a term for fresh grade entry: remove schemes, entries, and stored grades.

    Refuses to wipe a term that already holds grades/schemes unless force=True.
    Returns True when the term was reset, False when existing data was preserved.
    """
    has_existing = (
        SubjectGrade.objects.filter(academic_term=term).exists()
        or SubjectGradeScheme.objects.filter(academic_term=term).exists()
    )
    if has_existing and not force:
        return False
    schemes = SubjectGradeScheme.objects.filter(academic_term=term)
    SubjectGradeSchemeEntry.objects.filter(scheme__in=schemes).delete()
    schemes.delete()
    SubjectGrade.objects.filter(academic_term=term).delete()
    return True


def strip_subject_details_from_preview_row(row):
    """Hide per-subject breakdown in term/year-end previews."""
    if not row:
        return row
    return {
        **row,
        "subjects": [],
        "passedSubjectsCount": 0,
        "totalSubjectsCount": 0,
    }
