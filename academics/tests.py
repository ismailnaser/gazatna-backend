import os
import shutil
import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from academics.analytics_services import _students_registered_in_year
from academics.models import AcademicYear, Grade, SchoolClass, Student
from academics.services import delete_school_class
from accounts.models import User
from assignments.models import Homework, HomeworkAttachment, SubjectMaterial, SubjectMaterialFile
from staff.models import StaffType, TeacherProfile


class AnalyticsRegistrationTests(TestCase):
    def test_active_year_counts_current_students(self):
        year = AcademicYear.objects.create(
            name="2026/2027",
            start_date=date(2026, 9, 1),
            end_date=date(2027, 6, 30),
            is_active=True,
        )
        Student.objects.create(
            name="طالب تجريبي",
            student_number="100001",
            grade_level="الأول",
            section="أ",
        )
        self.assertEqual(_students_registered_in_year(year).count(), 1)


class AcademicDeletionTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="delete_admin",
            password="StrongPass123",
            role="admin",
            status="active",
        )
        self.client.force_authenticate(user=self.admin)
        self.grade = Grade.objects.create(name="السابع", sections_count=1)
        self.school_class = SchoolClass.objects.create(
            name="السابع (أ)",
            grade_level="السابع",
            section="أ",
        )
        self.student = Student.objects.create(
            name="طالب للحذف",
            student_number="DEL001",
            grade_level="السابع",
            section="أ",
            school_class=self.school_class,
        )

    def test_delete_class_unlinks_students_and_deletes_class(self):
        res = self.client.delete(f"/api/admin/classes/{self.school_class.id}/")
        self.assertEqual(res.status_code, 204)
        self.assertFalse(SchoolClass.objects.filter(id=self.school_class.id).exists())
        self.student.refresh_from_db()
        self.assertIsNone(self.student.school_class_id)

    def test_delete_grade_deletes_its_classes_and_keeps_students(self):
        second = SchoolClass.objects.create(
            name="السابع (ب)",
            grade_level="السابع",
            section="ب",
        )
        res = self.client.delete(f"/api/admin/grades/{self.grade.id}/")
        self.assertEqual(res.status_code, 204)
        self.assertFalse(Grade.objects.filter(id=self.grade.id).exists())
        self.assertFalse(
            SchoolClass.objects.filter(id__in=[self.school_class.id, second.id]).exists()
        )
        self.student.refresh_from_db()
        self.assertIsNone(self.student.school_class_id)

    def test_delete_class_removes_linked_attachments(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        with override_settings(MEDIA_ROOT=media_root):
            staff_type = StaffType.objects.create(name="معلم حذف", is_teacher=True)
            teacher = TeacherProfile.objects.create(
                staff_type=staff_type,
                name="معلم اختبار",
                national_id="123456789",
            )
            homework = Homework.objects.create(
                school_class=self.school_class,
                teacher=teacher,
                title="واجب",
                description="وصف",
                due_date=date(2026, 12, 28),
            )
            attachment = HomeworkAttachment.objects.create(
                homework=homework,
                file=SimpleUploadedFile("homework.txt", b"homework"),
            )
            material = SubjectMaterial.objects.create(
                school_class=self.school_class,
                teacher=teacher,
                title="مادة",
            )
            material_file = SubjectMaterialFile.objects.create(
                material=material,
                file=SimpleUploadedFile("material.txt", b"material"),
            )
            attachment_path = attachment.file.path
            material_path = material_file.file.path
            self.assertTrue(os.path.exists(attachment_path))
            self.assertTrue(os.path.exists(material_path))

            delete_school_class(self.school_class)

            self.assertFalse(os.path.exists(attachment_path))
            self.assertFalse(os.path.exists(material_path))
            self.assertFalse(Homework.objects.filter(id=homework.id).exists())
            self.assertFalse(SubjectMaterial.objects.filter(id=material.id).exists())

