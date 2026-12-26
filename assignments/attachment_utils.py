from django.core.files.base import ContentFile

from rest_framework.exceptions import ValidationError

from config.media_access import build_media_url
from config.upload_limits import ALLOWED_UPLOAD_EXTENSIONS

from assignments.models import Homework, HomeworkAttachment, QuizAnswerAttachment, SubjectMaterial, SubjectMaterialFile

MAX_UPLOAD_BYTES = 25 * 1024 * 1024

# Minimal magic-byte checks (no external lib) — blocks extension spoofing for common types.
_MAGIC_PREFIXES: list[tuple[bytes, frozenset[str]]] = [
    (b"\xff\xd8\xff", frozenset({".jpg", ".jpeg"})),
    (b"\x89PNG\r\n\x1a\n", frozenset({".png"})),
    (b"GIF87a", frozenset({".gif"})),
    (b"GIF89a", frozenset({".gif"})),
    (b"%PDF", frozenset({".pdf"})),
    (b"BM", frozenset({".bmp"})),
    (b"PK\x03\x04", frozenset({".zip", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt"})),
]


def _sniff_matches_extension(header: bytes, ext: str) -> bool:
    if ext in {".txt", ".webp"}:
        # Plain text has no reliable magic; WebP is RIFF....WEBP (checked below).
        if ext == ".webp":
            return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
        return True
    for magic, allowed_exts in _MAGIC_PREFIXES:
        if header.startswith(magic):
            return ext in allowed_exts
    # Unknown magic for a typed binary extension → reject.
    if ext in {".jpg", ".jpeg", ".png", ".gif", ".pdf", ".bmp", ".zip", ".docx", ".xlsx", ".pptx"}:
        return False
    return True


def validate_uploaded_file(uploaded):
    size = getattr(uploaded, "size", 0) or 0
    if size > MAX_UPLOAD_BYTES:
        raise ValidationError("حجم الملف يتجاوز الحد المسموح (25 ميغابايت)")
    name = (getattr(uploaded, "name", "") or "").lower()
    ext = ""
    if "." in name:
        ext = "." + name.rsplit(".", 1)[-1]
    # Require a known extension — bare names previously bypassed the allowlist.
    if not ext or ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValidationError("نوع الملف غير مسموح")

    header = b""
    try:
        pos = uploaded.tell() if hasattr(uploaded, "tell") else None
        header = uploaded.read(16) or b""
        if hasattr(uploaded, "seek"):
            uploaded.seek(pos or 0)
    except Exception:
        header = b""
    if header and not _sniff_matches_extension(header, ext):
        raise ValidationError("محتوى الملف لا يطابق نوع الامتداد")


def collect_uploaded_files(request):
    files = list(request.FILES.getlist("attachments"))
    legacy = request.FILES.get("attachment")
    if legacy:
        files.append(legacy)
    validated = []
    for uploaded in files:
        if not uploaded:
            continue
        validate_uploaded_file(uploaded)
        validated.append(uploaded)
    return validated


def _file_bytes_list(files):
    return [(f.read(), f.name) for f in files]


def add_attachments_to_homework(homework, file_items, start_order=0):
    """file_items: list of (bytes, original_name)"""
    for offset, (data, name) in enumerate(file_items):
        att = HomeworkAttachment(
            homework=homework,
            original_name=name,
            sort_order=start_order + offset,
        )
        att.file.save(name, ContentFile(data), save=True)


def copy_attachments_from_homework(source_hw, target_hw):
    for att in source_hw.attachment_files.all():
        data = att.file.read()
        add_attachments_to_homework(
            target_hw,
            [(data, att.original_name or att.file.name.split("/")[-1])],
            start_order=att.sort_order,
        )


def remove_attachments(homework, attachment_ids, apply_to_group=False):
    if not attachment_ids:
        return
    ids = {str(i) for i in attachment_ids}
    targets = [homework]
    if apply_to_group and homework.group_id:
        targets = list(Homework.objects.filter(group_id=homework.group_id))

    names_to_remove = set()
    for hw in targets:
        for att in hw.attachment_files.filter(id__in=ids):
            names_to_remove.add(att.original_name or att.file.name.split("/")[-1])

    for hw in targets:
        for att in list(hw.attachment_files.all()):
            label = att.original_name or att.file.name.split("/")[-1]
            if str(att.id) in ids or label in names_to_remove:
                att.file.delete(save=False)
                att.delete()


def attachment_payload(att, request=None):
    url = att.file.url
    if request:
        url = build_media_url(request, att.file) or request.build_absolute_uri(att.file.url)
    name = att.original_name or att.file.name.split("/")[-1]
    return {"id": str(att.id), "url": url, "name": name}


def homework_attachments_payload(homework, request=None):
    return [attachment_payload(att, request) for att in homework.attachment_files.all()]


def add_attachments_to_material(material, file_items, start_order=0):
    for offset, (data, name) in enumerate(file_items):
        att = SubjectMaterialFile(
            material=material,
            original_name=name,
            sort_order=start_order + offset,
        )
        att.file.save(name, ContentFile(data), save=True)


def copy_attachments_from_material(source_material, target_material):
    for att in source_material.files.all():
        data = att.file.read()
        add_attachments_to_material(
            target_material,
            [(data, att.original_name or att.file.name.split("/")[-1])],
            start_order=att.sort_order,
        )


def material_attachments_payload(material, request=None):
    return [attachment_payload(att, request) for att in material.files.all()]


def remove_material_attachments(material, attachment_ids, apply_to_group=False):
    if not attachment_ids:
        return
    ids = {str(i) for i in attachment_ids}
    targets = [material]
    if apply_to_group and material.group_id:
        targets = list(SubjectMaterial.objects.filter(group_id=material.group_id))

    names_to_remove = set()
    for row in targets:
        for att in row.files.filter(id__in=ids):
            names_to_remove.add(att.original_name or att.file.name.split("/")[-1])

    for row in targets:
        for att in list(row.files.all()):
            label = att.original_name or att.file.name.split("/")[-1]
            if str(att.id) in ids or label in names_to_remove:
                att.file.delete(save=False)
                att.delete()


def collect_quiz_essay_files(request):
    """Returns {question_id: uploaded_file} from multipart keys essayFile_<questionId>."""
    mapping = {}
    for key, uploaded in request.FILES.items():
        if not key.startswith("essayFile_"):
            continue
        qid = key[len("essayFile_") :].strip()
        if qid and uploaded:
            validate_uploaded_file(uploaded)
            mapping[qid] = uploaded
    return mapping


def save_quiz_answer_attachments(submission, essay_files_by_question):
    submission.answer_attachments.all().delete()
    for qid, uploaded in essay_files_by_question.items():
        if not str(qid).isdigit():
            continue
        att = QuizAnswerAttachment(
            submission=submission,
            question_id=int(qid),
            original_name=getattr(uploaded, "name", "") or "",
        )
        att.file.save(att.original_name or "attachment", uploaded, save=True)


def quiz_answer_attachments_payload(submission, request=None):
    rows = []
    for att in submission.answer_attachments.all():
        payload = attachment_payload(att, request)
        payload["questionId"] = str(att.question_id)
        rows.append(payload)
    return rows
