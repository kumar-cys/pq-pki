import os
import uuid
import json
from datetime import datetime
from sqlalchemy.orm import Session
from database import SessionLocal, Base, engine
from lms_models import (
    Course, Module, Lesson, Quiz, Question, Exam, ExamQuestion
)
from auth import UserRecord

def seed():
    # Make sure tables exist
    Base.metadata.create_all(bind=engine)
    db: Session = SessionLocal()

    # Check if course already exists
    if db.query(Course).first():
        print("Database already has courses.")
        db.close()
        return

    # Create dummy instructor
    instructor_id = uuid.uuid4().hex
    instructor = UserRecord(
        user_id=instructor_id,
        name="Dr. Alice Quantum",
        email="instructor123@pqpki.test",
        national_id="INST12345",
        role="INSTRUCTOR",
        public_key_b64="dummy_pub",
        cert_json="{}"
    )
    
    db.add(instructor)
    db.commit()

    # Create a course
    course_id = uuid.uuid4().hex
    course = Course(
        id=course_id,
        title="Introduction to Post-Quantum Cryptography",
        description="Learn the basics of lattice-based cryptography, Shor's algorithm, and NIST standards.",
        instructor_id=instructor_id,
        status="PUBLISHED"
    )
    db.add(course)
    db.commit()

    # Create Module
    module_id = uuid.uuid4().hex
    module = Module(
        id=module_id,
        course_id=course_id,
        title="Module 1: The Quantum Threat",
        description="Understanding how quantum computers break RSA.",
        order_index=1
    )
    db.add(module)
    db.commit()

    # Create Lesson
    lesson_id = uuid.uuid4().hex
    lesson = Lesson(
        id=lesson_id,
        module_id=module_id,
        title="What is Shor's Algorithm?",
        content="<p>Shor's algorithm is a quantum computer algorithm for finding the prime factors of an integer.</p><p>When implemented on a sufficiently large quantum computer, it can break public-key cryptography schemes such as RSA and ECC.</p>",
        order_index=1
    )
    db.add(lesson)
    db.commit()

    # Create Quiz
    quiz_id = uuid.uuid4().hex
    quiz = Quiz(
        id=quiz_id,
        module_id=module_id,
        title="Module 1 Quiz",
        pass_percentage=50.0
    )
    db.add(quiz)
    db.commit()

    q1 = Question(
        id=uuid.uuid4().hex,
        quiz_id=quiz_id,
        question_text="Which algorithm poses the biggest threat to RSA?",
        option_a="Grover's",
        option_b="Shor's",
        option_c="Diffie-Hellman",
        option_d="AES",
        correct_answer="B",
        marks=10.0
    )
    db.add(q1)
    db.commit()

    print("Successfully seeded DB with a course, module, lesson, and quiz!")
    db.close()

if __name__ == "__main__":
    seed()
