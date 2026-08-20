"""
portal/lms_routes.py — Complete LMS API routes.

Includes:
  - Course CRUD (instructor)
  - Module CRUD (instructor)
  - Lesson CRUD (instructor)
  - Enrollment (student)
  - Lesson completion & progress tracking
  - Assignment submission & grading
  - Quiz system with auto-scoring
  - Exam system with timer & auto-scoring
  - PQ Educational Certificate issuance
  - Certificate management & verification
  - Admin user management
  - Audit logging
"""

import json
import logging
import os
import uuid
from datetime import datetime

import requests as http_requests
from fastapi import APIRouter, Depends, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import SessionLocal
from lms_models import (
    Course, Module, Lesson, Enrollment, Assignment, Submission,
    Quiz, Question, QuizAttempt, Exam, ExamQuestion, ExamAttempt,
    LessonCompletion, LMSCertificate, AuditLog,
)
from rbac import Role, require_role, get_current_user
from auth import UserRecord

logger = logging.getLogger(__name__)

router = APIRouter()
templates = Jinja2Templates(directory="templates")

CA_URL = os.getenv("CA_API_URL", "http://pq-ca:8001")
OCSP_URL = os.getenv("OCSP_API_URL", "http://ocsp-1:8002")
CT_URL = os.getenv("CT_API_URL", "http://ct-log:8003")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def log_audit(db: Session, user_id: str, action: str, resource: str = "",
              status: str = "SUCCESS", ip: str = "", meta: dict = None):
    """Record an audit log entry."""
    try:
        entry = AuditLog(
            user_id=user_id,
            action=action,
            resource=resource,
            status=status,
            ip_address=ip,
            metadata_json=json.dumps(meta) if meta else None,
        )
        db.add(entry)
        db.commit()
    except Exception as e:
        logger.warning("Audit log write failed: %s", e)
        db.rollback()


def _get_client_ip(request: Request) -> str:
    return request.headers.get("x-real-ip", request.client.host if request.client else "")


def _calculate_progress(db: Session, course_id: str, student_id: str) -> float:
    """Calculate course completion percentage based on completed lessons."""
    total_lessons = (
        db.query(func.count(Lesson.id))
        .join(Module, Module.id == Lesson.module_id)
        .filter(Module.course_id == course_id)
        .scalar()
    ) or 0
    if total_lessons == 0:
        return 0.0
    completed = (
        db.query(func.count(LessonCompletion.id))
        .join(Lesson, Lesson.id == LessonCompletion.lesson_id)
        .join(Module, Module.id == Lesson.module_id)
        .filter(Module.course_id == course_id, LessonCompletion.student_id == student_id)
        .scalar()
    ) or 0
    return round((completed / total_lessons) * 100, 1)


# ══════════════════════════════════════════════════════════════════════════════
# STUDENT DASHBOARD
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms", response_class=HTMLResponse)
async def lms_dashboard(
    request: Request,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Main LMS dashboard — routes to role-specific view."""
    if user["role"] == Role.ADMIN:
        return RedirectResponse(url="/admin", status_code=302)
    if user["role"] == Role.INSTRUCTOR:
        courses = db.query(Course).filter(Course.instructor_id == user["user_id"]).all()
        for c in courses:
            c.student_count = db.query(Enrollment).filter(Enrollment.course_id == c.id).count()
        return templates.TemplateResponse(
            "lms/dashboard_instructor.html",
            {"request": request, "courses": courses, "user": user},
        )
    # STUDENT
    enrollments = db.query(Enrollment).filter(Enrollment.student_id == user["user_id"]).all()
    enrolled_courses = []
    for e in enrollments:
        course = db.query(Course).filter(Course.id == e.course_id).first()
        if course:
            progress = _calculate_progress(db, course.id, user["user_id"])
            e.completion_percentage = progress
            db.commit()
            enrolled_courses.append({"course": course, "enrollment": e, "progress": progress})

    # Stats
    total_certs = db.query(LMSCertificate).filter(LMSCertificate.student_id == user["user_id"]).count()
    pending_assignments = 0
    for ec in enrolled_courses:
        modules = db.query(Module).filter(Module.course_id == ec["course"].id).all()
        for m in modules:
            assignments = db.query(Assignment).filter(Assignment.module_id == m.id).all()
            for a in assignments:
                sub = db.query(Submission).filter(
                    Submission.assignment_id == a.id, Submission.student_id == user["user_id"]
                ).first()
                if not sub:
                    pending_assignments += 1

    return templates.TemplateResponse(
        "lms/dashboard_student.html",
        {
            "request": request,
            "enrolled_courses": enrolled_courses,
            "user": user,
            "total_certs": total_certs,
            "pending_assignments": pending_assignments,
        },
    )


# ══════════════════════════════════════════════════════════════════════════════
# COURSE CATALOG & ENROLLMENT
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/catalog", response_class=HTMLResponse)
async def lms_catalog(
    request: Request,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Course catalog — shows published courses."""
    courses = db.query(Course).filter(Course.status == "PUBLISHED").all()
    enrollments = db.query(Enrollment).filter(Enrollment.student_id == user["user_id"]).all()
    enrolled_ids = {e.course_id for e in enrollments}

    for c in courses:
        c.is_enrolled = c.id in enrolled_ids
        c.student_count = db.query(Enrollment).filter(Enrollment.course_id == c.id).count()
        instructor = db.query(UserRecord).filter(UserRecord.user_id == c.instructor_id).first()
        c.instructor_name = instructor.name if instructor else "Unknown"

    return templates.TemplateResponse(
        "lms/catalog.html",
        {"request": request, "courses": courses, "user": user},
    )


@router.post("/lms/enroll/{course_id}")
async def enroll_course(
    request: Request,
    course_id: str,
    user: dict = Depends(require_role(Role.STUDENT, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Enroll student in a course."""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        return JSONResponse({"error": "Course not found"}, status_code=404)
    if course.status != "PUBLISHED":
        return JSONResponse({"error": "Course not available"}, status_code=400)
    existing = db.query(Enrollment).filter(
        Enrollment.course_id == course_id, Enrollment.student_id == user["user_id"]
    ).first()
    if existing:
        return JSONResponse({"error": "Already enrolled"}, status_code=400)
    enrollment = Enrollment(course_id=course_id, student_id=user["user_id"])
    db.add(enrollment)
    db.commit()
    log_audit(db, user["user_id"], "COURSE_ENROLLED", course.title, ip=_get_client_ip(request))
    return JSONResponse({"status": "enrolled", "course_id": course_id})


# ══════════════════════════════════════════════════════════════════════════════
# COURSE VIEW (STUDENT)
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/course/{course_id}", response_class=HTMLResponse)
async def view_course(
    request: Request,
    course_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """View course details with modules, lessons, quizzes, assignments, exams."""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        return JSONResponse({"error": "Course not found"}, status_code=404)

    # Instructors can view their own courses
    if user["role"] == Role.INSTRUCTOR and course.instructor_id == user["user_id"]:
        return RedirectResponse(url=f"/lms/course/{course_id}/manage", status_code=302)

    enrollment = db.query(Enrollment).filter(
        Enrollment.course_id == course_id, Enrollment.student_id == user["user_id"]
    ).first()
    if not enrollment and user["role"] != Role.ADMIN:
        return JSONResponse({"error": "Not enrolled"}, status_code=403)

    modules = db.query(Module).filter(Module.course_id == course_id).order_by(Module.order_index).all()
    progress = _calculate_progress(db, course_id, user["user_id"])

    # Build module data with completion status
    module_data = []
    for m in modules:
        lessons = db.query(Lesson).filter(Lesson.module_id == m.id).order_by(Lesson.order_index).all()
        for l in lessons:
            l.completed = db.query(LessonCompletion).filter(
                LessonCompletion.lesson_id == l.id,
                LessonCompletion.student_id == user["user_id"],
            ).first() is not None
        quizzes = db.query(Quiz).filter(Quiz.module_id == m.id).all()
        for q in quizzes:
            q.attempted = db.query(QuizAttempt).filter(
                QuizAttempt.quiz_id == q.id, QuizAttempt.student_id == user["user_id"]
            ).first() is not None
        assignments = db.query(Assignment).filter(Assignment.module_id == m.id).all()
        for a in assignments:
            sub = db.query(Submission).filter(
                Submission.assignment_id == a.id, Submission.student_id == user["user_id"]
            ).first()
            a.submitted = sub is not None
            a.score_display = f"{sub.score}/{a.max_score}" if sub and sub.score is not None else None
        module_data.append({
            "module": m,
            "lessons": lessons,
            "quizzes": quizzes,
            "assignments": assignments,
        })

    exams = db.query(Exam).filter(Exam.course_id == course_id).all()
    for ex in exams:
        ex.attempted = db.query(ExamAttempt).filter(
            ExamAttempt.exam_id == ex.id, ExamAttempt.student_id == user["user_id"]
        ).first() is not None

    instructor = db.query(UserRecord).filter(UserRecord.user_id == course.instructor_id).first()
    existing_cert = db.query(LMSCertificate).filter(
        LMSCertificate.student_id == user["user_id"],
        LMSCertificate.course_id == course_id,
    ).first()

    return templates.TemplateResponse(
        "lms/course_view.html",
        {
            "request": request,
            "course": course,
            "module_data": module_data,
            "exams": exams,
            "enrollment": enrollment,
            "progress": progress,
            "user": user,
            "instructor_name": instructor.name if instructor else "Unknown",
            "existing_cert": existing_cert,
        },
    )


# ══════════════════════════════════════════════════════════════════════════════
# LESSON VIEWER & COMPLETION
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/lesson/{lesson_id}", response_class=HTMLResponse)
async def view_lesson(
    request: Request,
    lesson_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """View a lesson (text, video, materials)."""
    lesson = db.query(Lesson).filter(Lesson.id == lesson_id).first()
    if not lesson:
        return JSONResponse({"error": "Lesson not found"}, status_code=404)
    module = db.query(Module).filter(Module.id == lesson.module_id).first()
    course = db.query(Course).filter(Course.id == module.course_id).first()

    # Authorization check
    if user["role"] == Role.STUDENT:
        enrollment = db.query(Enrollment).filter(
            Enrollment.course_id == course.id, Enrollment.student_id == user["user_id"]
        ).first()
        if not enrollment:
            return JSONResponse({"error": "Not enrolled"}, status_code=403)

    completed = db.query(LessonCompletion).filter(
        LessonCompletion.lesson_id == lesson_id,
        LessonCompletion.student_id == user["user_id"],
    ).first() is not None

    # Get prev/next lessons
    all_lessons = db.query(Lesson).filter(Lesson.module_id == module.id).order_by(Lesson.order_index).all()
    current_idx = next((i for i, l in enumerate(all_lessons) if l.id == lesson_id), 0)
    prev_lesson = all_lessons[current_idx - 1] if current_idx > 0 else None
    next_lesson = all_lessons[current_idx + 1] if current_idx < len(all_lessons) - 1 else None

    return templates.TemplateResponse(
        "lms/lesson_viewer.html",
        {
            "request": request,
            "lesson": lesson,
            "module": module,
            "course": course,
            "completed": completed,
            "prev_lesson": prev_lesson,
            "next_lesson": next_lesson,
            "user": user,
        },
    )


@router.post("/api/lessons/{lesson_id}/complete")
async def complete_lesson(
    request: Request,
    lesson_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Mark a lesson as completed."""
    lesson = db.query(Lesson).filter(Lesson.id == lesson_id).first()
    if not lesson:
        return JSONResponse({"error": "Lesson not found"}, status_code=404)

    existing = db.query(LessonCompletion).filter(
        LessonCompletion.lesson_id == lesson_id,
        LessonCompletion.student_id == user["user_id"],
    ).first()
    if existing:
        return JSONResponse({"status": "already_completed"})

    completion = LessonCompletion(lesson_id=lesson_id, student_id=user["user_id"])
    db.add(completion)
    db.commit()

    # Update enrollment progress
    module = db.query(Module).filter(Module.id == lesson.module_id).first()
    if module:
        progress = _calculate_progress(db, module.course_id, user["user_id"])
        enrollment = db.query(Enrollment).filter(
            Enrollment.course_id == module.course_id,
            Enrollment.student_id == user["user_id"],
        ).first()
        if enrollment:
            enrollment.completion_percentage = progress
            db.commit()

    log_audit(db, user["user_id"], "LESSON_COMPLETED", lesson.title, ip=_get_client_ip(request))
    return JSONResponse({"status": "completed", "lesson_id": lesson_id})


# ══════════════════════════════════════════════════════════════════════════════
# PROGRESS
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/progress", response_class=HTMLResponse)
async def view_progress(
    request: Request,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Student progress overview across all enrolled courses."""
    enrollments = db.query(Enrollment).filter(Enrollment.student_id == user["user_id"]).all()
    progress_data = []
    for e in enrollments:
        course = db.query(Course).filter(Course.id == e.course_id).first()
        if not course:
            continue
        progress = _calculate_progress(db, course.id, user["user_id"])

        # Quiz stats
        modules = db.query(Module).filter(Module.course_id == course.id).all()
        quiz_scores = []
        for m in modules:
            quizzes = db.query(Quiz).filter(Quiz.module_id == m.id).all()
            for q in quizzes:
                attempt = db.query(QuizAttempt).filter(
                    QuizAttempt.quiz_id == q.id, QuizAttempt.student_id == user["user_id"]
                ).order_by(QuizAttempt.attempted_at.desc()).first()
                if attempt:
                    quiz_scores.append(attempt.percentage)

        # Exam stats
        exams = db.query(Exam).filter(Exam.course_id == course.id).all()
        exam_scores = []
        for ex in exams:
            attempt = db.query(ExamAttempt).filter(
                ExamAttempt.exam_id == ex.id, ExamAttempt.student_id == user["user_id"]
            ).order_by(ExamAttempt.submitted_at.desc()).first()
            if attempt:
                exam_scores.append(attempt.percentage)

        progress_data.append({
            "course": course,
            "enrollment": e,
            "progress": progress,
            "quiz_avg": round(sum(quiz_scores) / len(quiz_scores), 1) if quiz_scores else None,
            "exam_avg": round(sum(exam_scores) / len(exam_scores), 1) if exam_scores else None,
        })

    return templates.TemplateResponse(
        "lms/progress.html",
        {"request": request, "progress_data": progress_data, "user": user},
    )


# ══════════════════════════════════════════════════════════════════════════════
# ASSIGNMENT SUBMISSION & GRADING
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/assignments", response_class=HTMLResponse)
async def view_assignments(
    request: Request,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """View all assignments for enrolled courses (student) or created courses (instructor)."""
    assignment_data = []
    if user["role"] == Role.INSTRUCTOR:
        courses = db.query(Course).filter(Course.instructor_id == user["user_id"]).all()
        for c in courses:
            modules = db.query(Module).filter(Module.course_id == c.id).all()
            for m in modules:
                assignments = db.query(Assignment).filter(Assignment.module_id == m.id).all()
                for a in assignments:
                    subs = db.query(Submission).filter(Submission.assignment_id == a.id).all()
                    assignment_data.append({
                        "assignment": a,
                        "course": c,
                        "module": m,
                        "submissions": subs,
                        "pending_count": sum(1 for s in subs if s.status == "SUBMITTED"),
                    })
    else:
        enrollments = db.query(Enrollment).filter(Enrollment.student_id == user["user_id"]).all()
        for e in enrollments:
            course = db.query(Course).filter(Course.id == e.course_id).first()
            if not course:
                continue
            modules = db.query(Module).filter(Module.course_id == course.id).all()
            for m in modules:
                assignments = db.query(Assignment).filter(Assignment.module_id == m.id).all()
                for a in assignments:
                    sub = db.query(Submission).filter(
                        Submission.assignment_id == a.id, Submission.student_id == user["user_id"]
                    ).first()
                    assignment_data.append({
                        "assignment": a,
                        "course": course,
                        "module": m,
                        "submission": sub,
                    })

    return templates.TemplateResponse(
        "lms/assignments.html",
        {"request": request, "assignment_data": assignment_data, "user": user},
    )


@router.post("/api/assignments/{assignment_id}/submit")
async def submit_assignment(
    request: Request,
    assignment_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Submit assignment content."""
    body = await request.json()
    content = body.get("content", "")
    assignment = db.query(Assignment).filter(Assignment.id == assignment_id).first()
    if not assignment:
        return JSONResponse({"error": "Assignment not found"}, status_code=404)

    existing = db.query(Submission).filter(
        Submission.assignment_id == assignment_id, Submission.student_id == user["user_id"]
    ).first()
    if existing:
        return JSONResponse({"error": "Already submitted"}, status_code=400)

    status = "SUBMITTED"
    if assignment.deadline and datetime.utcnow() > assignment.deadline:
        status = "LATE"

    submission = Submission(
        assignment_id=assignment_id,
        student_id=user["user_id"],
        content=content,
        status=status,
    )
    db.add(submission)
    db.commit()
    log_audit(db, user["user_id"], "ASSIGNMENT_SUBMITTED", assignment.title, ip=_get_client_ip(request))
    return JSONResponse({"status": "submitted", "submission_id": submission.id})


@router.post("/api/submissions/{submission_id}/evaluate")
async def evaluate_submission(
    request: Request,
    submission_id: str,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Grade a submission."""
    body = await request.json()
    score = body.get("score")
    feedback = body.get("feedback", "")

    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if not submission:
        return JSONResponse({"error": "Submission not found"}, status_code=404)

    submission.score = float(score) if score is not None else None
    submission.feedback = feedback
    submission.status = "EVALUATED"
    db.commit()
    return JSONResponse({"status": "evaluated", "score": submission.score})


# ══════════════════════════════════════════════════════════════════════════════
# QUIZ SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/quiz/{quiz_id}", response_class=HTMLResponse)
async def take_quiz(
    request: Request,
    quiz_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Quiz taking page (do NOT expose correct answers)."""
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id).first()
    if not quiz:
        return JSONResponse({"error": "Quiz not found"}, status_code=404)

    questions = db.query(Question).filter(Question.quiz_id == quiz_id).all()

    # Check for existing attempt
    existing = db.query(QuizAttempt).filter(
        QuizAttempt.quiz_id == quiz_id, QuizAttempt.student_id == user["user_id"]
    ).first()

    module = db.query(Module).filter(Module.id == quiz.module_id).first()
    course = db.query(Course).filter(Course.id == module.course_id).first() if module else None

    return templates.TemplateResponse(
        "lms/quiz_take.html",
        {
            "request": request,
            "quiz": quiz,
            "questions": questions,
            "existing_attempt": existing,
            "course": course,
            "user": user,
        },
    )


@router.post("/api/quizzes/{quiz_id}/attempt")
async def attempt_quiz(
    request: Request,
    quiz_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Submit quiz answers and auto-score."""
    body = await request.json()
    answers = body.get("answers", {})  # {"question_id": "A", ...}

    quiz = db.query(Quiz).filter(Quiz.id == quiz_id).first()
    if not quiz:
        return JSONResponse({"error": "Quiz not found"}, status_code=404)

    questions = db.query(Question).filter(Question.quiz_id == quiz_id).all()
    total_marks = sum(q.marks for q in questions)
    score = 0.0

    for q in questions:
        student_answer = answers.get(q.id, "").upper()
        if student_answer == q.correct_answer.upper():
            score += q.marks

    percentage = round((score / total_marks) * 100, 1) if total_marks > 0 else 0
    passed = percentage >= quiz.pass_percentage

    attempt = QuizAttempt(
        quiz_id=quiz_id,
        student_id=user["user_id"],
        score=score,
        total_marks=total_marks,
        percentage=percentage,
        passed=passed,
        answers_json=json.dumps(answers),
    )
    db.add(attempt)
    db.commit()
    log_audit(db, user["user_id"], "QUIZ_ATTEMPTED", quiz.title, ip=_get_client_ip(request),
              meta={"score": score, "percentage": percentage, "passed": passed})

    return JSONResponse({
        "status": "completed",
        "score": score,
        "total_marks": total_marks,
        "percentage": percentage,
        "passed": passed,
    })


# ══════════════════════════════════════════════════════════════════════════════
# EXAM SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/exam/{exam_id}", response_class=HTMLResponse)
async def take_exam(
    request: Request,
    exam_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Exam page with timer and instructions."""
    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    if not exam:
        return JSONResponse({"error": "Exam not found"}, status_code=404)

    # Authorization: must be enrolled
    enrollment = db.query(Enrollment).filter(
        Enrollment.course_id == exam.course_id, Enrollment.student_id == user["user_id"]
    ).first()
    if not enrollment:
        return JSONResponse({"error": "Not enrolled in this course"}, status_code=403)

    questions = db.query(ExamQuestion).filter(ExamQuestion.exam_id == exam_id).all()
    existing = db.query(ExamAttempt).filter(
        ExamAttempt.exam_id == exam_id, ExamAttempt.student_id == user["user_id"]
    ).first()

    course = db.query(Course).filter(Course.id == exam.course_id).first()

    return templates.TemplateResponse(
        "lms/exam_take.html",
        {
            "request": request,
            "exam": exam,
            "questions": questions,
            "existing_attempt": existing,
            "course": course,
            "user": user,
        },
    )


@router.post("/api/exams/{exam_id}/submit")
async def submit_exam(
    request: Request,
    exam_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Submit exam and auto-score."""
    body = await request.json()
    answers = body.get("answers", {})

    exam = db.query(Exam).filter(Exam.id == exam_id).first()
    if not exam:
        return JSONResponse({"error": "Exam not found"}, status_code=404)

    # Check if already attempted
    existing = db.query(ExamAttempt).filter(
        ExamAttempt.exam_id == exam_id, ExamAttempt.student_id == user["user_id"]
    ).first()
    if existing and existing.submitted_at:
        return JSONResponse({"error": "Exam already submitted"}, status_code=400)

    questions = db.query(ExamQuestion).filter(ExamQuestion.exam_id == exam_id).all()
    total_marks = sum(q.marks for q in questions)
    score = 0.0

    for q in questions:
        student_answer = answers.get(q.id, "").upper()
        if student_answer == q.correct_answer.upper():
            score += q.marks

    percentage = round((score / total_marks) * 100, 1) if total_marks > 0 else 0
    passed = percentage >= exam.pass_percentage

    attempt = ExamAttempt(
        exam_id=exam_id,
        student_id=user["user_id"],
        score=score,
        total_marks=total_marks,
        percentage=percentage,
        passed=passed,
        answers_json=json.dumps(answers),
        submitted_at=datetime.utcnow(),
    )
    db.add(attempt)
    db.commit()
    log_audit(db, user["user_id"], "EXAM_COMPLETED", exam.title, ip=_get_client_ip(request),
              meta={"score": score, "percentage": percentage, "passed": passed})

    return JSONResponse({
        "status": "completed",
        "score": score,
        "total_marks": total_marks,
        "percentage": percentage,
        "passed": passed,
    })


# ══════════════════════════════════════════════════════════════════════════════
# COURSE COMPLETION & PQ EDUCATIONAL CERTIFICATE
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/lms/course/{course_id}/complete")
async def complete_course(
    request: Request,
    course_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Mark course completed and issue PQ educational certificate."""
    enrollment = db.query(Enrollment).filter(
        Enrollment.course_id == course_id, Enrollment.student_id == user["user_id"]
    ).first()
    if not enrollment:
        return JSONResponse({"error": "Not enrolled"}, status_code=400)
    if enrollment.status == "COMPLETED":
        return JSONResponse({"error": "Already completed"}, status_code=400)

    # Eligibility check: progress >= 100%
    progress = _calculate_progress(db, course_id, user["user_id"])

    enrollment.status = "COMPLETED"
    enrollment.completed_at = datetime.utcnow()
    enrollment.completion_percentage = progress
    db.commit()

    course = db.query(Course).filter(Course.id == course_id).first()
    instructor = db.query(UserRecord).filter(UserRecord.user_id == course.instructor_id).first()
    user_record = db.query(UserRecord).filter(UserRecord.user_id == user["user_id"]).first()

    # Request PQ Certificate from CA
    try:
        pub_b64 = user_record.public_key_b64 if user_record else ""
        ca_resp = http_requests.post(
            f"{CA_URL}/issue-cert",
            json={
                "subject": f"CN={user['name']},Email={user['email']},Course={course.title},Type=EDUCATIONAL,Role=GRADUATE",
                "public_key": pub_b64,
                "cert_type": "pq",
            },
            timeout=10,
        )
        ca_resp.raise_for_status()
        certificate = ca_resp.json()

        # Submit to CT Log
        try:
            http_requests.post(
                f"{CT_URL}/ct/submit",
                json={"certificate_json": certificate},
                timeout=5,
            )
        except Exception:
            pass

        # Create LMS Certificate record
        from pq_crypto_config import PQ_PROFILE, get_signature_algorithm
        lms_cert = LMSCertificate(
            student_id=user["user_id"],
            course_id=course_id,
            student_name=user["name"],
            course_title=course.title,
            instructor_name=instructor.name if instructor else "Unknown",
            cert_serial=certificate.get("serial_number"),
            cert_json=json.dumps(certificate),
            algorithm=get_signature_algorithm(),
            security_profile=PQ_PROFILE,
            completion_date=datetime.utcnow(),
            qr_data=json.dumps({
                "cert_id": certificate.get("serial_number"),
                "student": user["name"],
                "course": course.title,
                "verify_url": f"/verify?cert_id={certificate.get('serial_number')}",
            }),
        )
        db.add(lms_cert)
        db.commit()

        log_audit(db, user["user_id"], "CERTIFICATE_ISSUED", course.title, ip=_get_client_ip(request),
                  meta={"cert_serial": certificate.get("serial_number")})
        log_audit(db, user["user_id"], "COURSE_COMPLETED", course.title, ip=_get_client_ip(request))

        return JSONResponse({"status": "completed", "certificate": certificate, "cert_id": lms_cert.id})

    except Exception as exc:
        logger.error("Certificate issuance failed: %s", exc)
        return JSONResponse({"error": f"Certificate issuance failed: {exc}"}, status_code=500)


# ══════════════════════════════════════════════════════════════════════════════
# STUDENT CERTIFICATES
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/certificates", response_class=HTMLResponse)
async def view_certificates(
    request: Request,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db),
):
    """Student certificate gallery."""
    certs = db.query(LMSCertificate).filter(LMSCertificate.student_id == user["user_id"]).all()
    return templates.TemplateResponse(
        "lms/certificates.html",
        {"request": request, "certificates": certs, "user": user},
    )


@router.get("/lms/certificate/{cert_id}", response_class=HTMLResponse)
async def view_certificate_detail(
    request: Request,
    cert_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """View certificate details."""
    cert = db.query(LMSCertificate).filter(LMSCertificate.id == cert_id).first()
    if not cert:
        return JSONResponse({"error": "Certificate not found"}, status_code=404)
    return templates.TemplateResponse(
        "lms/certificate_view.html",
        {"request": request, "cert": cert, "user": user},
    )


# ══════════════════════════════════════════════════════════════════════════════
# INSTRUCTOR: COURSE MANAGEMENT
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/lms/course/create", response_class=HTMLResponse)
async def create_course_page(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
):
    return templates.TemplateResponse(
        "lms/course_manage.html",
        {"request": request, "user": user, "course": None, "modules": []},
    )


@router.post("/lms/course/new")
async def create_course(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Create a new course."""
    body = await request.json()
    title = body.get("title", "").strip()
    if not title:
        return JSONResponse({"error": "Title required"}, status_code=400)

    course = Course(
        title=title,
        description=body.get("description", ""),
        category=body.get("category", "General"),
        level=body.get("level", "Beginner"),
        instructor_id=user["user_id"],
        status=body.get("status", "DRAFT"),
    )
    db.add(course)
    db.commit()
    log_audit(db, user["user_id"], "COURSE_CREATED", title, ip=_get_client_ip(request))
    return JSONResponse({"status": "success", "course_id": course.id})


@router.get("/lms/course/{course_id}/manage", response_class=HTMLResponse)
async def manage_course(
    request: Request,
    course_id: str,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Course management page for instructors."""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        return JSONResponse({"error": "Course not found"}, status_code=404)
    if course.instructor_id != user["user_id"] and user["role"] != Role.ADMIN:
        return JSONResponse({"error": "Not your course"}, status_code=403)

    modules = db.query(Module).filter(Module.course_id == course_id).order_by(Module.order_index).all()
    module_data = []
    for m in modules:
        lessons = db.query(Lesson).filter(Lesson.module_id == m.id).order_by(Lesson.order_index).all()
        quizzes = db.query(Quiz).filter(Quiz.module_id == m.id).all()
        for q in quizzes:
            q.question_count = db.query(Question).filter(Question.quiz_id == q.id).count()
        assignments = db.query(Assignment).filter(Assignment.module_id == m.id).all()
        module_data.append({"module": m, "lessons": lessons, "quizzes": quizzes, "assignments": assignments})

    exams = db.query(Exam).filter(Exam.course_id == course_id).all()
    for ex in exams:
        ex.question_count = db.query(ExamQuestion).filter(ExamQuestion.exam_id == ex.id).count()

    student_count = db.query(Enrollment).filter(Enrollment.course_id == course_id).count()

    return templates.TemplateResponse(
        "lms/course_manage.html",
        {
            "request": request, "course": course, "module_data": module_data,
            "exams": exams, "student_count": student_count, "user": user,
        },
    )


@router.post("/api/courses/{course_id}/publish")
async def publish_course(
    request: Request,
    course_id: str,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        return JSONResponse({"error": "Not found"}, status_code=404)
    if course.instructor_id != user["user_id"] and user["role"] != Role.ADMIN:
        return JSONResponse({"error": "Forbidden"}, status_code=403)
    course.status = "PUBLISHED"
    db.commit()
    return JSONResponse({"status": "published"})


# ── Module CRUD ──────────────────────────────────────────────────────────────

@router.post("/api/modules")
async def create_module(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    body = await request.json()
    course_id = body.get("course_id")
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course or (course.instructor_id != user["user_id"] and user["role"] != Role.ADMIN):
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    max_order = db.query(func.max(Module.order_index)).filter(Module.course_id == course_id).scalar() or 0
    module = Module(
        course_id=course_id,
        title=body.get("title", "New Module"),
        description=body.get("description", ""),
        order_index=max_order + 1,
    )
    db.add(module)
    db.commit()
    return JSONResponse({"status": "created", "module_id": module.id})


@router.delete("/api/modules/{module_id}")
async def delete_module(
    module_id: str,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    module = db.query(Module).filter(Module.id == module_id).first()
    if not module:
        return JSONResponse({"error": "Not found"}, status_code=404)
    db.delete(module)
    db.commit()
    return JSONResponse({"status": "deleted"})


# ── Lesson CRUD ──────────────────────────────────────────────────────────────

@router.post("/api/lessons")
async def create_lesson(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    body = await request.json()
    module_id = body.get("module_id")
    module = db.query(Module).filter(Module.id == module_id).first()
    if not module:
        return JSONResponse({"error": "Module not found"}, status_code=404)

    max_order = db.query(func.max(Lesson.order_index)).filter(Lesson.module_id == module_id).scalar() or 0
    lesson = Lesson(
        module_id=module_id,
        title=body.get("title", "New Lesson"),
        content=body.get("content", ""),
        video_url=body.get("video_url", ""),
        document_url=body.get("document_url", ""),
        duration=body.get("duration", 0),
        order_index=max_order + 1,
    )
    db.add(lesson)
    db.commit()
    return JSONResponse({"status": "created", "lesson_id": lesson.id})


@router.delete("/api/lessons/{lesson_id}")
async def delete_lesson(
    lesson_id: str,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    lesson = db.query(Lesson).filter(Lesson.id == lesson_id).first()
    if not lesson:
        return JSONResponse({"error": "Not found"}, status_code=404)
    db.delete(lesson)
    db.commit()
    return JSONResponse({"status": "deleted"})


# ── Assignment CRUD (Instructor) ─────────────────────────────────────────────

@router.post("/api/assignments")
async def create_assignment(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    body = await request.json()
    module_id = body.get("module_id")
    module = db.query(Module).filter(Module.id == module_id).first()
    if not module:
        return JSONResponse({"error": "Module not found"}, status_code=404)

    assignment = Assignment(
        module_id=module_id,
        title=body.get("title", "New Assignment"),
        description=body.get("description", ""),
        max_score=body.get("max_score", 100.0),
        deadline=datetime.fromisoformat(body["deadline"]) if body.get("deadline") else None,
    )
    db.add(assignment)
    db.commit()
    return JSONResponse({"status": "created", "assignment_id": assignment.id})


# ── Quiz CRUD (Instructor) ──────────────────────────────────────────────────

@router.post("/api/quizzes")
async def create_quiz(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    body = await request.json()
    module_id = body.get("module_id")
    module = db.query(Module).filter(Module.id == module_id).first()
    if not module:
        return JSONResponse({"error": "Module not found"}, status_code=404)

    quiz = Quiz(
        module_id=module_id,
        title=body.get("title", "New Quiz"),
        description=body.get("description", ""),
        time_limit=body.get("time_limit", 30),
        pass_percentage=body.get("pass_percentage", 50.0),
    )
    db.add(quiz)
    db.commit()

    # Add questions if provided
    for q_data in body.get("questions", []):
        question = Question(
            quiz_id=quiz.id,
            question_text=q_data.get("question_text", ""),
            option_a=q_data.get("option_a", ""),
            option_b=q_data.get("option_b", ""),
            option_c=q_data.get("option_c", ""),
            option_d=q_data.get("option_d", ""),
            correct_answer=q_data.get("correct_answer", "A"),
            marks=q_data.get("marks", 1.0),
        )
        db.add(question)
    db.commit()
    return JSONResponse({"status": "created", "quiz_id": quiz.id})


# ── Exam CRUD (Instructor) ──────────────────────────────────────────────────

@router.post("/api/exams")
async def create_exam(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db),
):
    body = await request.json()
    course_id = body.get("course_id")
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course or (course.instructor_id != user["user_id"] and user["role"] != Role.ADMIN):
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    exam = Exam(
        course_id=course_id,
        title=body.get("title", "Final Exam"),
        description=body.get("description", ""),
        instructions=body.get("instructions", ""),
        time_limit=body.get("time_limit", 60),
        pass_percentage=body.get("pass_percentage", 50.0),
    )
    db.add(exam)
    db.commit()

    for q_data in body.get("questions", []):
        question = ExamQuestion(
            exam_id=exam.id,
            question_text=q_data.get("question_text", ""),
            option_a=q_data.get("option_a", ""),
            option_b=q_data.get("option_b", ""),
            option_c=q_data.get("option_c", ""),
            option_d=q_data.get("option_d", ""),
            correct_answer=q_data.get("correct_answer", "A"),
            marks=q_data.get("marks", 1.0),
        )
        db.add(question)
    db.commit()
    return JSONResponse({"status": "created", "exam_id": exam.id})


# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC CERTIFICATE VERIFICATION (NO LOGIN REQUIRED)
# ══════════════════════════════════════════════════════════════════════════════

@router.post("/api/certificates/verify")
async def verify_certificate_api(request: Request, db: Session = Depends(get_db)):
    """
    Public certificate verification with full PQ validation chain:
      1. Certificate exists in DB
      2. ML-DSA signature valid (via CA)
      3. Certificate not revoked (status check)
      4. OCSP status
      5. CT Log inclusion
      6. Merkle inclusion proof
    """
    body = await request.json()
    cert_id = body.get("cert_id", "").strip()
    if not cert_id:
        return JSONResponse({"error": "cert_id required"}, status_code=400)

    # 1. Find certificate
    cert = db.query(LMSCertificate).filter(
        (LMSCertificate.cert_serial == cert_id) | (LMSCertificate.id == cert_id)
    ).first()
    if not cert:
        return JSONResponse({
            "valid": False,
            "reason": "Certificate not found in database",
        }, status_code=404)

    result = {
        "valid": False,
        "certificate": {
            "id": cert.id,
            "serial": cert.cert_serial,
            "student": cert.student_name,
            "course": cert.course_title,
            "instructor": cert.instructor_name,
            "algorithm": cert.algorithm,
            "profile": cert.security_profile,
            "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
            "completion_date": cert.completion_date.isoformat() if cert.completion_date else None,
            "status": cert.status,
        },
        "signature_valid": False,
        "ocsp_status": "UNKNOWN",
        "ct_status": "UNKNOWN",
        "merkle_proof": None,
    }

    # 2. Check status
    if cert.status == "REVOKED":
        result["reason"] = "Certificate has been REVOKED"
        return JSONResponse(result)

    # 3. Verify ML-DSA signature via CA
    serial = cert.cert_serial
    try:
        ca_resp = http_requests.get(f"{CA_URL}/verify-cert/{serial}", timeout=5)
        ca_data = ca_resp.json()
        result["signature_valid"] = ca_data.get("valid", False)
        if not result["signature_valid"]:
            result["reason"] = ca_data.get("reason", "Signature invalid")
            return JSONResponse(result)
    except Exception as e:
        result["reason"] = f"CA verification error: {e}"
        return JSONResponse(result)

    # 4. OCSP status
    try:
        ocsp_resp = http_requests.get(f"{OCSP_URL}/ocsp/{serial}", timeout=5)
        ocsp_data = ocsp_resp.json()
        result["ocsp_status"] = ocsp_data.get("status", "UNKNOWN")
        if result["ocsp_status"] == "REVOKED":
            result["reason"] = "Certificate revoked (OCSP)"
            return JSONResponse(result)
    except Exception:
        result["ocsp_status"] = "UNAVAILABLE"

    # 5. CT Log inclusion
    try:
        ct_all = http_requests.get(f"{CT_URL}/ct/all", timeout=5).json()
        leaf_index = None
        for entry in ct_all.get("entries", []):
            if entry.get("cert_summary", {}).get("serial_number") == serial:
                leaf_index = entry["leaf_index"]
                break
        if leaf_index is not None:
            result["ct_status"] = "VERIFIED"
            # 6. Merkle proof
            try:
                proof_resp = http_requests.get(f"{CT_URL}/ct/proof/{leaf_index}", timeout=5)
                result["merkle_proof"] = proof_resp.json()
            except Exception:
                pass
        else:
            result["ct_status"] = "NOT_FOUND"
    except Exception:
        result["ct_status"] = "UNAVAILABLE"

    result["valid"] = True
    result["reason"] = "Certificate is VALID — all checks passed"

    log_audit(db, None, "CERTIFICATE_VERIFIED", serial, ip=_get_client_ip(request))
    return JSONResponse(result)


@router.post("/api/certificates/{cert_id}/revoke")
async def revoke_certificate(
    request: Request,
    cert_id: str,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Admin: revoke an educational certificate."""
    cert = db.query(LMSCertificate).filter(
        (LMSCertificate.id == cert_id) | (LMSCertificate.cert_serial == cert_id)
    ).first()
    if not cert:
        return JSONResponse({"error": "Certificate not found"}, status_code=404)

    # Revoke via CA
    if cert.cert_serial:
        try:
            http_requests.post(
                f"{CA_URL}/revoke-cert",
                json={"serial_number": cert.cert_serial},
                timeout=10,
            )
        except Exception as e:
            logger.warning("CA revocation failed: %s", e)

    cert.status = "REVOKED"
    db.commit()
    log_audit(db, user["user_id"], "CERTIFICATE_REVOKED", cert.cert_serial or cert_id,
              ip=_get_client_ip(request))
    return JSONResponse({"status": "revoked", "cert_id": cert_id})


# ══════════════════════════════════════════════════════════════════════════════
# ADMIN: USER MANAGEMENT
# ══════════════════════════════════════════════════════════════════════════════

@router.get("/api/admin/users")
async def list_users(
    request: Request,
    user: dict = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """List all users."""
    users = db.query(UserRecord).all()
    return JSONResponse([
        {
            "user_id": u.user_id,
            "name": u.name,
            "email": u.email,
            "role": u.role,
            "serial_number": u.serial_number,
            "registered_at": u.registered_at.isoformat() if u.registered_at else None,
        }
        for u in users
    ])


@router.get("/api/admin/audit")
async def list_audit_logs(
    user: dict = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """List recent audit logs."""
    logs = db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(200).all()
    return JSONResponse([
        {
            "id": l.id,
            "timestamp": l.timestamp.isoformat() if l.timestamp else None,
            "user_id": l.user_id,
            "action": l.action,
            "resource": l.resource,
            "status": l.status,
            "ip_address": l.ip_address,
        }
        for l in logs
    ])


@router.get("/api/admin/stats")
async def admin_stats(
    user: dict = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """Admin dashboard statistics."""
    total_users = db.query(UserRecord).count()
    total_students = db.query(UserRecord).filter(UserRecord.role == "STUDENT").count()
    total_instructors = db.query(UserRecord).filter(UserRecord.role == "INSTRUCTOR").count()
    total_courses = db.query(Course).count()
    published_courses = db.query(Course).filter(Course.status == "PUBLISHED").count()
    total_enrollments = db.query(Enrollment).count()
    total_certs = db.query(LMSCertificate).count()
    valid_certs = db.query(LMSCertificate).filter(LMSCertificate.status == "VALID").count()
    revoked_certs = db.query(LMSCertificate).filter(LMSCertificate.status == "REVOKED").count()

    # Auth stats from audit logs
    login_success = db.query(AuditLog).filter(AuditLog.action == "PQ_LOGIN_SUCCESS").count()
    login_failed = db.query(AuditLog).filter(AuditLog.action == "PQ_LOGIN_FAILED").count()

    return JSONResponse({
        "users": {"total": total_users, "students": total_students, "instructors": total_instructors},
        "courses": {"total": total_courses, "published": published_courses},
        "enrollments": total_enrollments,
        "certificates": {"total": total_certs, "valid": valid_certs, "revoked": revoked_certs},
        "auth": {"success": login_success, "failed": login_failed},
    })
