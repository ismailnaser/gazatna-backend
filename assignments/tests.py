from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from academics.models import (
    AcademicTerm,
    AcademicYear,
    ClassSubjectAssignment,
    SchoolClass,
    Student,
    Subject,
)
from accounts.models import User
from assignments.models import (
    QuestionType,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    QuizSubmission,
)
from assignments.quiz_services import _score_question, recalculate_quiz_submission_score
from staff.models import StaffType, TeacherClassAssignment, TeacherProfile


class QuizScoringTests(SimpleTestCase):
    def test_matching_dict_ignores_whitespace(self):
        question = SimpleNamespace(
            question_type=QuestionType.MATCHING,
            pairs=[{"left": "A", "right": "1"}],
            points=2,
            correct_index=None,
        )
        self.assertEqual(_score_question(question, {" A ": " 1 "}), Decimal("2"))

    def test_manual_score_ignores_invalid_decimal(self):
        submission = SimpleNamespace(auto_score="3", manual_scores={"1": "abc"})
        question = SimpleNamespace(id=1, question_type=QuestionType.ESSAY)
        self.assertEqual(recalculate_quiz_submission_score(submission, [question]), Decimal("3"))


def _create_current_term():
    today = timezone.localdate()
    year = AcademicYear.objects.create(
        name="2026/2027",
        start_date=today - timedelta(days=30),
        end_date=today + timedelta(days=300),
        is_active=True,
    )
    return AcademicTerm.objects.create(
        academic_year=year,
        name="الفصل الأول",
        start_date=today - timedelta(days=30),
        end_date=today + timedelta(days=120),
        is_current=True,
    )


class QuizAttemptWorkflowTests(APITestCase):
    def setUp(self):
        self.term = _create_current_term()
        self.parent_user = User.objects.create_user(
            username="quiz_parent",
            password="StrongPass123",
            role="parent",
            status="active",
        )
        self.client.force_authenticate(user=self.parent_user)
        staff_type = StaffType.objects.create(name="معلم اختبارات", is_teacher=True)
        self.teacher = TeacherProfile.objects.create(
            staff_type=staff_type,
            name="معلم اختبارات",
            national_id="111111111",
        )
        self.school_class = SchoolClass.objects.create(
            name="العاشر (أ)",
            grade_level="العاشر",
            section="أ",
        )
        self.student = Student.objects.create(
            name="طالب اختبار",
            student_number="QZ001",
            grade_level="العاشر",
            section="أ",
            school_class=self.school_class,
            parent=self.parent_user,
        )
        now = timezone.now()
        self.quiz = Quiz.objects.create(
            school_class=self.school_class,
            teacher=self.teacher,
            subject="رياضيات",
            title="اختبار مؤقت",
            due_date=now.date(),
            start_at=now - timedelta(minutes=1),
            end_at=now + timedelta(hours=2),
            duration_minutes=15,
            max_attempts=1,
            academic_term=self.term,
        )
        self.question = QuizQuestion.objects.create(
            quiz=self.quiz,
            prompt="سؤال",
            question_type=QuestionType.CHOICE,
            options=["أ", "ب"],
            correct_index=0,
            points=1,
            order=0,
        )

    def test_start_resumes_existing_attempt_without_resetting_timer(self):
        res = self.client.post(
            f"/api/parent/quizzes/{self.quiz.id}/start/",
            {},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["attemptNumber"], 1)
        attempt = QuizAttempt.objects.get(quiz=self.quiz, student=self.student)
        attempted_seven_minutes_ago = timezone.now() - timedelta(minutes=7)
        QuizAttempt.objects.filter(id=attempt.id).update(started_at=attempted_seven_minutes_ago)
        attempt.refresh_from_db()

        resumed = self.client.post(
            f"/api/parent/quizzes/{self.quiz.id}/start/",
            {},
            format="json",
        )
        self.assertEqual(resumed.status_code, 200, resumed.data)
        self.assertEqual(resumed.data["attemptNumber"], 1)
        self.assertEqual(resumed.data["startedAt"], attempt.started_at.isoformat())
        self.assertEqual(QuizAttempt.objects.filter(quiz=self.quiz, student=self.student).count(), 1)
        started_at = datetime.fromisoformat(resumed.data["startedAt"])
        expires_at = datetime.fromisoformat(resumed.data["expiresAt"])
        self.assertEqual(expires_at - started_at, timedelta(minutes=15))

    def test_cannot_edit_answers_after_submission(self):
        start = self.client.post(
            f"/api/parent/quizzes/{self.quiz.id}/start/",
            {},
            format="json",
        )
        self.assertEqual(start.status_code, 200, start.data)
        first = self.client.post(
            "/api/parent/quizzes/",
            {"quizId": str(self.quiz.id), "answers": [0], "timeSpentSeconds": 120},
            format="json",
        )
        self.assertEqual(first.status_code, 201, first.data)
        submission = QuizSubmission.objects.get(quiz=self.quiz, student=self.student)
        self.assertEqual(submission.answers, [0])

        QuizAttempt.objects.filter(quiz=self.quiz, student=self.student).update(
            submitted_at=None
        )
        second = self.client.post(
            "/api/parent/quizzes/",
            {"quizId": str(self.quiz.id), "answers": [1], "timeSpentSeconds": 130},
            format="json",
        )
        self.assertEqual(second.status_code, 400)
        self.assertIn("تم تسليم إجاباتك مسبقاً", second.data["detail"])
        submission.refresh_from_db()
        self.assertEqual(submission.answers, [0])
        self.assertEqual(
            QuizSubmission.objects.filter(quiz=self.quiz, student=self.student).count(), 1
        )


class TeacherQuizAccessTests(APITestCase):
    def setUp(self):
        self.term = _create_current_term()
        self.teacher_user = User.objects.create_user(
            username="quiz_teacher",
            password="StrongPass123",
            role="teacher",
            status="active",
        )
        self.client.force_authenticate(user=self.teacher_user)
        staff_type = StaffType.objects.create(name="معلم مواد", is_teacher=True)
        self.teacher = TeacherProfile.objects.create(
            user=self.teacher_user,
            staff_type=staff_type,
            name="معلم مواد",
            national_id="222222222",
        )
        self.math = Subject.objects.create(name="رياضيات")
        self.science = Subject.objects.create(name="علوم")
        self.teacher.teaching_subjects.add(self.math, self.science)
        self.class_a = SchoolClass.objects.create(
            name="التاسع (أ)",
            grade_level="التاسع",
            section="أ",
        )
        self.class_b = SchoolClass.objects.create(
            name="التاسع (ب)",
            grade_level="التاسع",
            section="ب",
        )
        TeacherClassAssignment.objects.create(teacher=self.teacher, school_class=self.class_a)
        TeacherClassAssignment.objects.create(teacher=self.teacher, school_class=self.class_b)
        ClassSubjectAssignment.objects.create(subject=self.math, school_class=self.class_a)
        ClassSubjectAssignment.objects.create(subject=self.science, school_class=self.class_b)

    def _payload(self, subject, class_ids):
        now = timezone.now()
        return {
            "subject": subject,
            "title": "اختبار",
            "dueDate": now.date().isoformat(),
            "startAt": (now + timedelta(hours=1)).isoformat(),
            "endAt": (now + timedelta(hours=2)).isoformat(),
            "durationMinutes": 15,
            "maxAttempts": 1,
            "classIds": [str(class_id) for class_id in class_ids],
            "questions": [
                {
                    "prompt": "سؤال",
                    "questionType": "choice",
                    "options": ["أ", "ب"],
                    "correctIndex": 0,
                    "points": 1,
                }
            ],
        }

    def test_teacher_cannot_create_quiz_for_unassigned_class(self):
        res = self.client.post(
            "/api/teacher/quizzes/",
            self._payload("رياضيات", [self.class_b.id]),
            format="json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertFalse(Quiz.objects.filter(teacher=self.teacher).exists())

    def test_teacher_cannot_create_quiz_for_unassigned_subject(self):
        res = self.client.post(
            "/api/teacher/quizzes/",
            self._payload("تاريخ", [self.class_a.id]),
            format="json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertFalse(Quiz.objects.filter(teacher=self.teacher).exists())

    def test_teacher_can_create_quiz_for_assigned_subject_and_class(self):
        res = self.client.post(
            "/api/teacher/quizzes/",
            self._payload("رياضيات", [self.class_a.id]),
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        quiz = Quiz.objects.get(teacher=self.teacher)
        self.assertEqual(quiz.school_class_id, self.class_a.id)
        self.assertEqual(quiz.subject, "رياضيات")

