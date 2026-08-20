from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from database import SessionLocal
from lms_models import Course, Module, Lesson, Enrollment
from rbac import Role, require_role, get_current_user

router = APIRouter()
templates = Jinja2Templates(directory="templates")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@router.get("/lms", response_class=HTMLResponse)
async def lms_dashboard(
    request: Request,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Main LMS dashboard. Shows enrolled courses for students, and created courses for instructors.
    """
    if user["role"] == Role.INSTRUCTOR:
        courses = db.query(Course).filter(Course.instructor_id == user["user_id"]).all()
        return templates.TemplateResponse("lms/dashboard_instructor.html", {"request": request, "courses": courses, "user": user})
    else:
        enrollments = db.query(Enrollment).filter(Enrollment.student_id == user["user_id"]).all()
        enrolled_course_ids = [e.course_id for e in enrollments]
        courses = db.query(Course).filter(Course.id.in_(enrolled_course_ids)).all() if enrolled_course_ids else []
        return templates.TemplateResponse("lms/dashboard_student.html", {"request": request, "courses": courses, "user": user})


@router.get("/lms/catalog", response_class=HTMLResponse)
async def lms_catalog(
    request: Request,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Course catalog where students can view and enroll in new courses.
    """
    courses = db.query(Course).all()
    
    # Get user's current enrollments to hide already enrolled courses
    enrollments = db.query(Enrollment).filter(Enrollment.student_id == user["user_id"]).all()
    enrolled_ids = {e.course_id for e in enrollments}
    
    available_courses = [c for c in courses if c.id not in enrolled_ids]
    
    return templates.TemplateResponse("lms/catalog.html", {"request": request, "courses": available_courses, "user": user})


@router.post("/lms/enroll/{course_id}")
async def enroll_course(
    course_id: str,
    user: dict = Depends(require_role(Role.STUDENT, Role.ADMIN)),
    db: Session = Depends(get_db)
):
    """Enroll a student in a course"""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        return JSONResponse({"error": "Course not found"}, status_code=404)
        
    existing = db.query(Enrollment).filter(Enrollment.course_id == course_id, Enrollment.student_id == user["user_id"]).first()
    if existing:
        return JSONResponse({"error": "Already enrolled"}, status_code=400)
        
    enrollment = Enrollment(course_id=course_id, student_id=user["user_id"])
    db.add(enrollment)
    db.commit()
    return {"status": "enrolled", "course_id": course_id}


@router.post("/lms/course/new")
async def create_course(
    request: Request,
    user: dict = Depends(require_role(Role.INSTRUCTOR, Role.ADMIN)),
    db: Session = Depends(get_db)
):
    """Instructor creates a new course"""
    body = await request.json()
    title = body.get("title")
    description = body.get("description", "")
    
    if not title:
        return JSONResponse({"error": "Title is required"}, status_code=400)
        
    course = Course(title=title, description=description, instructor_id=user["user_id"])
    db.add(course)
    db.commit()
    
    return {"status": "success", "course_id": course.id}



@router.post("/lms/course/{course_id}/complete")
async def complete_course(
    course_id: str,
    user: dict = Depends(require_role(Role.STUDENT)),
    db: Session = Depends(get_db)
):
    """
    Mark course as completed and issue PQ educational certificate.
    """
    import os
    import requests
    from datetime import datetime
    import json
    
    enrollment = db.query(Enrollment).filter(Enrollment.course_id == course_id, Enrollment.student_id == user["user_id"]).first()
    if not enrollment:
        return JSONResponse({"error": "Not enrolled"}, status_code=400)
        
    if enrollment.status == "COMPLETED":
        return JSONResponse({"error": "Already completed"}, status_code=400)
        
    enrollment.status = "COMPLETED"
    enrollment.completed_at = datetime.utcnow()
    db.commit()
    
    course = db.query(Course).filter(Course.id == course_id).first()
    
    # Request PQ Certificate from CA
    CA_URL = os.getenv("CA_API_URL", "http://pq-ca:8001")
    CT_URL = os.getenv("CT_API_URL", "http://ct-log:8003")
    
    try:
        from auth import UserRecord
        user_record = db.query(UserRecord).filter(UserRecord.user_id == user["user_id"]).first()
        pub_b64 = user_record.public_key_b64
        
        ca_resp = requests.post(
            f"{CA_URL}/issue-cert",
            json={
                "subject": f"CN={user['name']},Email={user['email']},Course={course.title},Role=GRADUATE",
                "public_key": pub_b64,
                "cert_type": "pq",
            },
            timeout=10,
        )
        ca_resp.raise_for_status()
        certificate = ca_resp.json()
        
        # Submit to CT Log
        requests.post(
            f"{CT_URL}/ct/submit",
            json={"certificate_json": certificate},
            timeout=5,
        )
        
        return {"status": "completed", "certificate": certificate}
    except Exception as exc:
        return JSONResponse({"error": f"Failed to issue PQ Certificate: {exc}"}, status_code=500)


@router.get("/lms/course/{course_id}", response_class=HTMLResponse)
async def view_course(
    request: Request,
    course_id: str,
    user: dict = Depends(require_role(Role.STUDENT, Role.ADMIN)),
    db: Session = Depends(get_db)
):
    """View course details and complete course."""
    course = db.query(Course).filter(Course.id == course_id).first()
    if not course:
        return JSONResponse({"error": "Course not found"}, status_code=404)
        
    enrollment = db.query(Enrollment).filter(Enrollment.course_id == course_id, Enrollment.student_id == user["user_id"]).first()
    if not enrollment:
        return JSONResponse({"error": "Not enrolled"}, status_code=403)
        
    return templates.TemplateResponse(
        "lms/course_view.html", 
        {"request": request, "course": course, "enrollment": enrollment, "user": user}
    )



