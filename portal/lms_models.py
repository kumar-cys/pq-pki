"""
portal/lms_models.py — Complete LMS SQLAlchemy models.

Entities:
  Course, Module, Lesson, Enrollment, Assignment, Submission,
  Quiz, Question, QuizAttempt, Exam, ExamQuestion, ExamAttempt,
  LessonCompletion, LMSCertificate, AuditLog
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, DateTime, ForeignKey, Integer, Float, Boolean,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from database import Base


def generate_uuid():
    return uuid.uuid4().hex


# ── Course ───────────────────────────────────────────────────────────────────

class Course(Base):
    __tablename__ = "courses"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(128), nullable=True)
    level = Column(String(32), default="Beginner")  # Beginner, Intermediate, Advanced
    thumbnail = Column(Text, nullable=True)
    instructor_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    status = Column(String(32), default="DRAFT")  # DRAFT, PUBLISHED, ARCHIVED
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    modules = relationship("Module", back_populates="course", cascade="all, delete-orphan",
                           order_by="Module.order_index")
    enrollments = relationship("Enrollment", back_populates="course", cascade="all, delete-orphan")
    exams = relationship("Exam", back_populates="course", cascade="all, delete-orphan")
    certificates = relationship("LMSCertificate", back_populates="course", cascade="all, delete-orphan")


# ── Module ───────────────────────────────────────────────────────────────────

class Module(Base):
    __tablename__ = "modules"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    course_id = Column(String(32), ForeignKey("courses.id"), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    order_index = Column(Integer, default=0)

    course = relationship("Course", back_populates="modules")
    lessons = relationship("Lesson", back_populates="module", cascade="all, delete-orphan",
                           order_by="Lesson.order_index")
    quizzes = relationship("Quiz", back_populates="module", cascade="all, delete-orphan")
    assignments = relationship("Assignment", back_populates="module", cascade="all, delete-orphan")


# ── Lesson ───────────────────────────────────────────────────────────────────

class Lesson(Base):
    __tablename__ = "lessons"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    module_id = Column(String(32), ForeignKey("modules.id"), nullable=False)
    title = Column(String(255), nullable=False)
    content = Column(Text, nullable=True)
    video_url = Column(Text, nullable=True)
    document_url = Column(Text, nullable=True)
    duration = Column(Integer, default=0)  # minutes
    order_index = Column(Integer, default=0)

    module = relationship("Module", back_populates="lessons")
    completions = relationship("LessonCompletion", back_populates="lesson", cascade="all, delete-orphan")


# ── Enrollment ───────────────────────────────────────────────────────────────

class Enrollment(Base):
    __tablename__ = "enrollments"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    course_id = Column(String(32), ForeignKey("courses.id"), nullable=False)
    student_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    enrolled_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    status = Column(String(50), default="ACTIVE")  # ACTIVE, COMPLETED, DROPPED
    completion_percentage = Column(Float, default=0.0)

    course = relationship("Course", back_populates="enrollments")

    __table_args__ = (
        UniqueConstraint("course_id", "student_id", name="uq_enrollment_course_student"),
    )


# ── Lesson Completion ────────────────────────────────────────────────────────

class LessonCompletion(Base):
    __tablename__ = "lesson_completions"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    lesson_id = Column(String(32), ForeignKey("lessons.id"), nullable=False)
    student_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    completed_at = Column(DateTime, default=datetime.utcnow)

    lesson = relationship("Lesson", back_populates="completions")

    __table_args__ = (
        UniqueConstraint("lesson_id", "student_id", name="uq_lesson_completion"),
    )


# ── Assignment ───────────────────────────────────────────────────────────────

class Assignment(Base):
    __tablename__ = "assignments"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    module_id = Column(String(32), ForeignKey("modules.id"), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    max_score = Column(Float, default=100.0)
    deadline = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    module = relationship("Module", back_populates="assignments")
    submissions = relationship("Submission", back_populates="assignment", cascade="all, delete-orphan")


# ── Submission ───────────────────────────────────────────────────────────────

class Submission(Base):
    __tablename__ = "submissions"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    assignment_id = Column(String(32), ForeignKey("assignments.id"), nullable=False)
    student_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    content = Column(Text, nullable=True)
    file_url = Column(Text, nullable=True)
    submitted_at = Column(DateTime, default=datetime.utcnow)
    score = Column(Float, nullable=True)
    feedback = Column(Text, nullable=True)
    status = Column(String(32), default="SUBMITTED")  # SUBMITTED, EVALUATED, LATE

    assignment = relationship("Assignment", back_populates="submissions")

    __table_args__ = (
        UniqueConstraint("assignment_id", "student_id", name="uq_submission_assignment_student"),
    )


# ── Quiz ─────────────────────────────────────────────────────────────────────

class Quiz(Base):
    __tablename__ = "quizzes"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    module_id = Column(String(32), ForeignKey("modules.id"), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    time_limit = Column(Integer, default=30)  # minutes
    pass_percentage = Column(Float, default=50.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    module = relationship("Module", back_populates="quizzes")
    questions = relationship("Question", back_populates="quiz", cascade="all, delete-orphan")
    attempts = relationship("QuizAttempt", back_populates="quiz", cascade="all, delete-orphan")


class Question(Base):
    __tablename__ = "questions"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    quiz_id = Column(String(32), ForeignKey("quizzes.id"), nullable=False)
    question_text = Column(Text, nullable=False)
    option_a = Column(Text, nullable=False)
    option_b = Column(Text, nullable=False)
    option_c = Column(Text, nullable=True)
    option_d = Column(Text, nullable=True)
    correct_answer = Column(String(1), nullable=False)  # A, B, C, D
    marks = Column(Float, default=1.0)

    quiz = relationship("Quiz", back_populates="questions")


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    quiz_id = Column(String(32), ForeignKey("quizzes.id"), nullable=False)
    student_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    score = Column(Float, default=0.0)
    total_marks = Column(Float, default=0.0)
    percentage = Column(Float, default=0.0)
    passed = Column(Boolean, default=False)
    answers_json = Column(Text, nullable=True)  # JSON: {"q_id": "answer", ...}
    attempted_at = Column(DateTime, default=datetime.utcnow)

    quiz = relationship("Quiz", back_populates="attempts")


# ── Exam ─────────────────────────────────────────────────────────────────────

class Exam(Base):
    __tablename__ = "exams"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    course_id = Column(String(32), ForeignKey("courses.id"), nullable=False)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    instructions = Column(Text, nullable=True)
    time_limit = Column(Integer, default=60)  # minutes
    pass_percentage = Column(Float, default=50.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    course = relationship("Course", back_populates="exams")
    questions = relationship("ExamQuestion", back_populates="exam", cascade="all, delete-orphan")
    attempts = relationship("ExamAttempt", back_populates="exam", cascade="all, delete-orphan")


class ExamQuestion(Base):
    __tablename__ = "exam_questions"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    exam_id = Column(String(32), ForeignKey("exams.id"), nullable=False)
    question_text = Column(Text, nullable=False)
    option_a = Column(Text, nullable=False)
    option_b = Column(Text, nullable=False)
    option_c = Column(Text, nullable=True)
    option_d = Column(Text, nullable=True)
    correct_answer = Column(String(1), nullable=False)  # A, B, C, D
    marks = Column(Float, default=1.0)

    exam = relationship("Exam", back_populates="questions")


class ExamAttempt(Base):
    __tablename__ = "exam_attempts"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    exam_id = Column(String(32), ForeignKey("exams.id"), nullable=False)
    student_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    score = Column(Float, default=0.0)
    total_marks = Column(Float, default=0.0)
    percentage = Column(Float, default=0.0)
    passed = Column(Boolean, default=False)
    answers_json = Column(Text, nullable=True)  # JSON: {"q_id": "answer", ...}
    started_at = Column(DateTime, default=datetime.utcnow)
    submitted_at = Column(DateTime, nullable=True)

    exam = relationship("Exam", back_populates="attempts")


# ── LMS Certificate ─────────────────────────────────────────────────────────

class LMSCertificate(Base):
    __tablename__ = "lms_certificates"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    student_id = Column(String(64), ForeignKey("users.user_id"), nullable=False)
    course_id = Column(String(32), ForeignKey("courses.id"), nullable=False)
    student_name = Column(String(256), nullable=False)
    course_title = Column(String(255), nullable=False)
    instructor_name = Column(String(256), nullable=True)
    cert_serial = Column(String(64), unique=True, nullable=True)
    cert_json = Column(Text, nullable=True)
    status = Column(String(32), default="VALID")  # VALID, REVOKED, EXPIRED
    algorithm = Column(String(64), default="Dilithium3")
    security_profile = Column(String(32), default="BALANCED")
    issued_at = Column(DateTime, default=datetime.utcnow)
    completion_date = Column(DateTime, nullable=True)
    qr_data = Column(Text, nullable=True)

    course = relationship("Course", back_populates="certificates")

    __table_args__ = (
        UniqueConstraint("student_id", "course_id", name="uq_lms_cert_student_course"),
    )


# ── Audit Log ────────────────────────────────────────────────────────────────

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(String(32), primary_key=True, default=generate_uuid)
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    user_id = Column(String(64), nullable=True)
    action = Column(String(64), nullable=False, index=True)
    resource = Column(String(256), nullable=True)
    status = Column(String(32), default="SUCCESS")
    ip_address = Column(String(45), nullable=True)
    metadata_json = Column(Text, nullable=True)
