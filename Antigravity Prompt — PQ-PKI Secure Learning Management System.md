 MASTER PROMPT — PQ-PKI SECURE E-SERVICE + LEARNING MANAGEMENT SYSTEM

## ROLE

You are a senior software architect, cybersecurity engineer, post-quantum cryptography engineer, backend engineer, frontend engineer, DevOps engineer, and UI/UX designer.

You are working on an EXISTING project called:

**PQ-PKI: Post-Quantum Public Key Infrastructure for Secure E-Services**

Your task is to EXTEND and REDESIGN the existing project by adding a complete **Learning Management System (LMS)** while preserving and improving the existing PQ-PKI infrastructure.

Do NOT create an unrelated project.

First inspect the complete existing repository, understand its architecture, dependencies, APIs, database models, Docker configuration, frontend templates, authentication, and existing PQ cryptography implementation.

Then implement the new architecture described below.

---

# 1. PROJECT VISION

Transform the existing project into:

**PQ-PKI Secure E-Service & Learning Management Platform**

The platform should provide:

1. Post-quantum user authentication
2. Single unified e-service portal
3. Learning Management System
4. Student management
5. Instructor management
6. Course management
7. Lessons and learning materials
8. Assignments
9. Quizzes
10. Exams
11. Student progress tracking
12. Secure educational certificates
13. PQ certificate verification
14. Certificate Transparency
15. OCSP certificate status checking
16. Post-quantum TLS simulation
17. ML-based DDoS detection
18. Admin security monitoring

The LMS must be integrated into the SAME portal.

Do not create a separate LMS website.

---

# 2. IMPORTANT SECURITY REQUIREMENT

Replace traditional username/password-only authentication with:

**Post-Quantum Key-Based Authentication**

The preferred authentication mechanism is:

**ML-DSA digital-signature challenge-response authentication**

The user owns a PQ private key.

The server stores the user's public key and certificate.

NEVER upload or store the user's private key on the server.

The authentication flow must be:

```text
User
  |
  | User ID
  v
PQ Portal
  |
  | Generate random challenge
  v
User PQ Private Key
  |
  | Sign challenge using ML-DSA
  v
PQ Portal
  |
  | Verify signature using stored public key
  v
PQ Certificate Validation
  |
  | OCSP status check
  v
Authentication Success
  |
  v
Secure Session
  |
  v
User Dashboard
```

Implement this securely.

Do not fake cryptographic verification.

Use the existing PQ cryptography implementation where possible.

---

# 3. PQ CRYPTOGRAPHY

Use current standardized terminology in the application documentation:

- ML-DSA for post-quantum digital signatures
- ML-KEM for post-quantum key establishment

If the existing project internally uses:

- Dilithium3
- Kyber768

preserve compatibility where required, but clearly map/document them to the standardized terminology used by the implementation.

Use:

**ML-DSA-65 / Dilithium3 equivalent**

for:

- User authentication
- Digital signatures
- Certificates
- Certificate Authority signatures
- Educational certificate signing

Use:

**ML-KEM-768 / Kyber768 equivalent**

for:

- Secure key establishment
- PQ-TLS simulation
- Session-key establishment demonstrations

Do not claim that ML-KEM itself authenticates the user.

---

# 4. ONE UNIFIED PORTAL

Create ONE central portal.

Example:

```text
PQ SECURE E-SERVICE PORTAL
|
+-- Home
+-- PQ Login
+-- Dashboard
+-- Learning
+-- Courses
+-- My Learning
+-- Assignments
+-- Quizzes
+-- Exams
+-- Certificates
+-- Profile
+-- Security
+-- Notifications
```

Role-based navigation should automatically change according to:

- STUDENT
- INSTRUCTOR
- ADMIN

---

# 5. USER ROLES

Implement RBAC.

## STUDENT

Student can:

- Register PQ identity
- Authenticate using PQ key
- View profile
- Browse courses
- Enroll in courses
- View lessons
- Watch learning videos
- Download learning materials
- Submit assignments
- Attend quizzes
- Attend exams
- View marks
- Track progress
- Receive certificates
- Verify their certificates
- View security information

## INSTRUCTOR

Instructor can:

- Authenticate using PQ key
- Create courses
- Edit courses
- Delete courses
- Create modules
- Create lessons
- Upload learning materials
- Add video lessons
- Create assignments
- Review submissions
- Grade assignments
- Create quizzes
- Create exams
- View student progress
- Publish courses
- Issue course completion requests

## ADMIN

Admin can:

- Manage users
- Manage students
- Manage instructors
- Manage courses
- Manage certificates
- Revoke certificates
- View certificate status
- View OCSP monitoring
- View CT logs
- View Merkle tree information
- Monitor authentication attempts
- Monitor suspicious traffic
- Monitor DDoS detection
- View system health
- View audit logs

---

# 6. STUDENT DASHBOARD

Design a professional student dashboard.

Display:

```text
Welcome, Student

My Courses
--------------------------------
Course 1        75%
Course 2        42%
Course 3        91%

Learning Progress
--------------------------------
Completed Lessons
Pending Assignments
Upcoming Exams
Quiz Scores

Certificates
--------------------------------
Certificate Count

Security
--------------------------------
PQ Authentication: ACTIVE
Certificate Status: VALID
```

Use progress cards, charts, course cards, and recent activity.

---

# 7. LMS COURSE MANAGEMENT

Course entity should support:

```text
Course
- id
- title
- description
- category
- level
- instructor
- thumbnail
- status
- created_at
- updated_at
```

Course statuses:

```text
DRAFT
PUBLISHED
ARCHIVED
```

Each course contains:

```text
Course
|
+-- Module 1
|   +-- Lesson 1
|   +-- Lesson 2
|   +-- Quiz
|
+-- Module 2
|   +-- Lesson 1
|   +-- Video
|   +-- Assignment
|
+-- Module 3
|   +-- Lesson
|   +-- Final Exam
|
+-- Certificate
```

---

# 8. MODULE MANAGEMENT

Create:

```text
Module
- id
- course_id
- title
- description
- order_number
```

Instructor should be able to:

- Add module
- Edit module
- Delete module
- Reorder modules

---

# 9. LESSON MANAGEMENT

Create:

```text
Lesson
- id
- module_id
- title
- content
- video_url
- document_url
- order_number
- duration
```

Support:

- Text lessons
- Video lessons
- PDF/material lessons
- External learning resources

Track whether the student completed each lesson.

---

# 10. ENROLLMENT

Create:

```text
Enrollment
- id
- student_id
- course_id
- enrolled_at
- status
- completion_percentage
```

Statuses:

```text
ACTIVE
COMPLETED
DROPPED
```

A student should only access protected course content after enrollment.

---

# 11. ASSIGNMENT SYSTEM

Instructor can create:

```text
Assignment
- id
- course_id
- title
- description
- deadline
- maximum_marks
```

Student can:

- View assignment
- Upload submission
- Submit before deadline
- View submission status
- View marks
- View instructor feedback

Create:

```text
Submission
- id
- assignment_id
- student_id
- file_url
- submitted_at
- score
- feedback
- status
```

Statuses:

```text
SUBMITTED
EVALUATED
LATE
```

---

# 12. QUIZ SYSTEM

Create quiz functionality.

Quiz:

```text
Quiz
- id
- course_id
- title
- description
- time_limit
- pass_percentage
```

Question:

```text
Question
- id
- quiz_id
- question_text
- option_a
- option_b
- option_c
- option_d
- correct_answer
- marks
```

Student result:

```text
QuizResult
- id
- quiz_id
- student_id
- score
- percentage
- passed
- attempted_at
```

---

# 13. EXAM SYSTEM

Implement a final examination module.

Features:

- Exam instructions
- Timer
- Questions
- MCQ answers
- Automatic submission
- Score calculation
- Pass/fail result

Store:

```text
Exam
ExamAttempt
ExamQuestion
ExamResult
```

---

# 14. PROGRESS TRACKING

Automatically calculate:

```text
Course Progress =
Completed Lessons /
Total Lessons
```

Also track:

- Lessons completed
- Assignments completed
- Quiz scores
- Exam score
- Overall course percentage
- Course completion status

Display progress visually.

---

# 15. PQ DIGITAL CERTIFICATE

This is a CORE FEATURE.

When a student successfully completes a course:

```text
Course Completed
      |
      v
Eligibility Check
      |
      v
Certificate Generation
      |
      v
PQ Certificate Authority
      |
      v
ML-DSA Digital Signature
      |
      v
Certificate Stored
      |
      v
Certificate Transparency Log
      |
      v
Student Certificate
```

Certificate should contain:

```text
Certificate ID
Student Name
Course Name
Instructor
Issue Date
Completion Date
Certificate Serial Number
Issuer
Public Verification Information
ML-DSA Signature
Status
```

Certificate statuses:

```text
VALID
REVOKED
EXPIRED
```

---

# 16. CERTIFICATE VERIFICATION

Create a public certificate verification page.

Example:

```text
Verify Certificate

Certificate ID:
[________________]

[ VERIFY ]
```

Verification should check:

1. Certificate exists
2. Signature is valid
3. Certificate has not been revoked
4. Certificate status through OCSP
5. Certificate exists in CT log
6. Merkle inclusion proof if available

Display:

```text
CERTIFICATE VALID

Student: John Doe
Course: Cyber Security Fundamentals

Digital Signature: VALID
Certificate Status: GOOD
CT Log: VERIFIED
Issuer: PQ Certificate Authority
```

---

# 17. CERTIFICATE TRANSPARENCY

Preserve the existing Merkle Tree implementation.

Whenever a course certificate is issued:

```text
Certificate
     |
     v
SHA-256 Hash
     |
     v
Merkle Tree
     |
     v
Certificate Transparency Log
```

Support:

- Add certificate
- Search certificate
- Generate inclusion proof
- Verify inclusion proof
- Display Merkle root

---

# 18. OCSP

Preserve the existing OCSP cluster.

Use OCSP to determine:

```text
GOOD
REVOKED
UNKNOWN
```

The authentication service must verify the user's PQ certificate status before successful login.

Certificate verification should also use OCSP.

Maintain:

```text
OCSP-1
OCSP-2
OCSP-3
```

behind Nginx.

Use Redis for caching where appropriate.

---

# 19. PQ LOGIN UI

Create a modern login page.

Instead of:

```text
Username
Password
Login
```

use:

```text
PQ SECURE LOGIN

User ID
[________________]

PQ Identity
[ Connected / Not Connected ]

[ AUTHENTICATE WITH PQ KEY ]

Security Status
✓ ML-DSA Authentication
✓ PQ Certificate
✓ OCSP Validation
```

If browser cryptographic APIs cannot directly support the selected PQ algorithm, implement a secure local client/demo mechanism or WebAssembly/native helper architecture rather than pretending browser JavaScript supports ML-DSA natively.

For development/demo purposes, provide a clearly labeled simulation mode only if real PQ verification is unavailable.

---

# 20. PQ KEY REGISTRATION

Create a registration workflow:

```text
Create PQ Identity

Name
Email
Role

[ GENERATE PQ KEY ]

Public Key
[ DISPLAY ]

Private Key
[ DOWNLOAD / SAVE LOCALLY ]

[ REQUEST CERTIFICATE ]
```

IMPORTANT:

The private key must never be sent to the backend.

Warn the user:

> "Your private key is the credential used to authenticate you. Never upload or share it."

Provide secure key backup/export only on the client side where feasible.

---

# 21. SECURITY DASHBOARD

Create an admin security dashboard.

Display:

```text
PQ Security Overview

PQ Authentication
ACTIVE

Certificates
1,245

Valid Certificates
1,198

Revoked Certificates
47

OCSP Requests
24,532

CT Log Entries
1,245

Suspicious Requests
312

DDoS Events
8
```

Add charts for:

- Authentication attempts
- Successful/failed authentication
- OCSP requests
- Certificate issuance
- Certificate revocation
- Suspicious traffic
- DDoS events

---

# 22. ML-BASED DDOS DETECTION

Preserve the existing ML module.

Continue using:

- Isolation Forest
- Naive Bayes

Features:

```text
requests_per_second
unique_ips
avg_latency_ms
payload_size
burst_flag
time_of_day
```

Classification:

```text
NORMAL
SUSPICIOUS
DDOS
```

Connect the result to the admin security dashboard.

Do not claim that the ML model provides guaranteed DDoS protection.

Present it as:

**ML-assisted anomaly and traffic classification.**

---

# 23. PQ-TLS SIMULATOR

Preserve the existing TLS simulator.

Show:

```text
ClientHello
      ↓
ServerHello
      ↓
PQ Certificate
      ↓
ML-KEM Encapsulation
      ↓
ML-KEM Decapsulation
      ↓
ML-DSA Certificate Verification
      ↓
Session Key
      ↓
Handshake Complete
```

Display performance metrics:

- Key generation time
- Encapsulation time
- Decapsulation time
- Signature generation time
- Signature verification time
- Total handshake time

Clearly label this as a simulation/experimental environment if it is not a production TLS implementation.

---

# 24. API DESIGN

Create clean REST APIs.

Authentication:

```text
POST /api/auth/register
POST /api/auth/challenge
POST /api/auth/verify
POST /api/auth/logout
GET  /api/auth/me
```

Courses:

```text
GET    /api/courses
POST   /api/courses
GET    /api/courses/{id}
PUT    /api/courses/{id}
DELETE /api/courses/{id}
```

Enrollment:

```text
POST /api/courses/{id}/enroll
GET  /api/my-courses
GET  /api/my-courses/{id}/progress
```

Lessons:

```text
GET  /api/courses/{id}/modules
POST /api/modules
POST /api/lessons
PUT  /api/lessons/{id}
```

Assignments:

```text
POST /api/assignments
GET  /api/assignments/{id}
POST /api/assignments/{id}/submit
POST /api/submissions/{id}/evaluate
```

Quizzes:

```text
POST /api/quizzes
GET  /api/quizzes/{id}
POST /api/quizzes/{id}/attempt
GET  /api/quizzes/{id}/results
```

Certificates:

```text
POST /api/certificates/issue
GET  /api/certificates/my
GET  /api/certificates/{id}
POST /api/certificates/verify
POST /api/certificates/{id}/revoke
```

Security:

```text
GET /api/security/ocsp
GET /api/security/ct-log
GET /api/security/merkle-proof
GET /api/security/ddos
GET /api/security/metrics
```

---

# 25. DATABASE

Use PostgreSQL as the primary database.

Keep SQLite only where it makes sense for isolated services such as the existing CT/CA components, but avoid unnecessary duplicated sources of truth.

Create appropriate relationships:

```text
User
 |
 +-- Enrollment
 |      |
 |      +-- Course
 |
 +-- Certificate
 |
 +-- Assignment Submission
 |
 +-- Quiz Result
 |
 +-- Exam Result
 |
 +-- PQ Identity
```

Use SQLAlchemy migrations.

Do not destroy existing production/development data during migration.

Create migration scripts.

---

# 26. FRONTEND

Use the existing frontend architecture if possible.

If the current project uses FastAPI + Jinja2, preserve that architecture unless there is a strong technical reason to change it.

Create reusable components for:

- Navbar
- Sidebar
- Dashboard cards
- Course cards
- Progress bars
- Tables
- Forms
- Modals
- Certificate viewer
- Security status badges
- Charts
- Notifications

---

# 27. UI/UX DESIGN

Use a professional cybersecurity + education design.

Design language:

**Background:**
- White
- Light gray
- Soft gray panels

Use subtle glassmorphism where appropriate.

Avoid excessive:

- Blue
- Purple
- Neon colors

Preferred accent palette:

- Orange
- Red
- Gray
- Yellow
- Soft pink

Use strong typography and good spacing.

The UI must look like a serious enterprise/government e-service portal, not a gaming website.

---

# 28. RESPONSIVE DESIGN

The portal must work on:

- Desktop
- Laptop
- Tablet
- Mobile

Ensure:

- Responsive sidebar
- Responsive course cards
- Responsive tables
- Responsive certificate display
- Mobile-friendly forms
- Accessible buttons

---

# 29. SECURITY REQUIREMENTS

Implement:

- RBAC
- Input validation
- Secure session management
- CSRF protection where applicable
- CORS restrictions
- Rate limiting
- Secure HTTP headers
- Passwordless PQ authentication
- Certificate validation
- OCSP checking
- Audit logging
- File upload validation
- Maximum upload size
- Safe filename handling
- SQL injection prevention
- XSS prevention
- Authorization checks on every protected endpoint

Never expose:

- Private keys
- Secret keys
- Database credentials
- Internal service credentials
- Redis credentials

in frontend code.

Use environment variables for secrets.

---

# 30. AUDIT LOGGING

Create an audit system.

Track:

```text
User Login
PQ Authentication
Certificate Issued
Certificate Revoked
Course Created
Course Updated
Assignment Submitted
Quiz Attempted
Exam Completed
Certificate Verified
Admin Action
Suspicious Request
DDoS Detection
```

Store:

```text
timestamp
user_id
action
resource
status
ip_address
metadata
```

Do not log private keys or sensitive credential material.

---

# 31. DOCKER ARCHITECTURE

Preserve Docker Compose.

Target architecture:

```text
nginx
portal
auth
ca
ocsp-1
ocsp-2
ocsp-3
ct-log
tls-simulator
postgres
redis
```

Use internal Docker networking.

Only expose necessary public ports.

---

# 32. NGINX ROUTING

Example:

```text
/
    → portal

/api/auth/
    → auth

/api/ca/
    → ca

/api/ocsp/
    → OCSP cluster

/api/ct/
    → CT log

/api/lms/
    → LMS APIs
```

Load balance:

```text
OCSP-1
OCSP-2
OCSP-3
```

Use health checks where possible.

---

# 33. PROJECT STRUCTURE

Adapt the existing repository rather than blindly replacing it.

A target structure may look like:

```text
pq-pki/
|
├── portal/
│   ├── routes/
│   ├── templates/
│   ├── static/
│   ├── auth/
│   └── main.py
|
├── auth/
│   ├── pq_auth.py
│   ├── challenge.py
│   ├── verification.py
│   └── models.py
|
├── ca/
│   ├── pq_ca.py
│   ├── hybrid_cert.py
│   └── database.py
|
├── lms/
│   ├── courses/
│   ├── modules/
│   ├── lessons/
│   ├── assignments/
│   ├── quizzes/
│   ├── exams/
│   ├── enrollments/
│   ├── progress/
│   └── certificates/
|
├── ocsp/
│   ├── responder.py
│   └── ml_model.py
|
├── ct_log/
│   ├── merkle_tree.py
│   └── ct_database.py
|
├── migration/
│   ├── tls_simulator.py
│   └── hybrid_engine.py
|
├── nginx/
│   └── nginx.conf
|
├── docker-compose.yml
├── .env.example
├── requirements.txt
└── README.md
```

Do not force this exact structure if the existing repository already has a better architecture.

---

# 34. WORKING METHOD

Follow this process.

## STEP 1 — INSPECT

Before modifying anything:

- Inspect all directories
- Inspect Python files
- Inspect templates
- Inspect database models
- Inspect Docker files
- Inspect requirements
- Inspect API routes
- Inspect current authentication
- Inspect PQ crypto implementation

Create a short internal architecture map.

## STEP 2 — PRESERVE

Do not remove working:

- CA functionality
- OCSP functionality
- CT log
- Merkle tree
- PQ crypto
- TLS simulator
- ML DDoS model
- Nginx
- Docker setup

unless replacement is necessary.

## STEP 3 — DESIGN

Integrate LMS and PQ authentication into the existing system.

## STEP 4 — IMPLEMENT

Implement backend first:

1. Database models
2. PQ authentication
3. User roles
4. LMS APIs
5. Certificate APIs
6. Security APIs

Then implement frontend.

## STEP 5 — INTEGRATE

Connect:

```text
PQ Auth
   ↓
Portal
   ↓
LMS
   ↓
Certificate
   ↓
CA
   ↓
CT Log
   ↓
OCSP
```

## STEP 6 — TEST

Run:

- Unit tests
- API tests
- Authentication tests
- RBAC tests
- LMS tests
- Certificate tests
- PQ signature tests
- OCSP tests
- CT log tests
- Merkle proof tests
- Docker health tests

---

# 35. ACCEPTANCE TESTS

The final implementation must support this complete scenario:

### Scenario A — Student registration

```text
Student opens portal
→ Registers
→ Generates PQ identity
→ Public key submitted
→ CA issues certificate
→ CT log records certificate
→ Registration complete
```

### Scenario B — PQ login

```text
Student enters ID
→ Portal generates challenge
→ Student signs challenge
→ Server verifies ML-DSA signature
→ OCSP checks certificate
→ Login succeeds
→ Student dashboard opens
```

### Scenario C — Course learning

```text
Student
→ Browses courses
→ Enrolls
→ Opens lessons
→ Completes lessons
→ Takes quizzes
→ Submits assignment
→ Takes final exam
```

### Scenario D — Certificate

```text
Student passes course
→ LMS requests certificate
→ CA signs certificate
→ CT log records certificate
→ Student receives certificate
```

### Scenario E — External verification

```text
Employer
→ Enters certificate ID
→ Portal validates certificate
→ ML-DSA signature verified
→ OCSP status checked
→ CT inclusion checked
→ VALID certificate displayed
```

### Scenario F — Revocation

```text
Admin
→ Revokes certificate
→ Certificate status becomes REVOKED
→ OCSP returns REVOKED
→ Verification page shows INVALID
```

---

# 36. ERROR HANDLING

Do not expose stack traces to users.

Create user-friendly errors:

```text
PQ authentication failed.
Certificate validation failed.
Certificate has been revoked.
Course access denied.
Assignment deadline has passed.
Invalid certificate.
Service temporarily unavailable.
```

Log technical details only on the server.

---

# 37. DOCUMENTATION

Update README.md with:

1. Project overview
2. Architecture
3. PQ cryptography
4. Authentication flow
5. LMS features
6. Database architecture
7. API documentation
8. Docker setup
9. Environment variables
10. Development setup
11. Testing
12. Security model
13. Certificate lifecycle
14. OCSP architecture
15. Certificate Transparency
16. DDoS detection
17. PQ-TLS simulation
18. Known limitations

Include Mermaid diagrams where useful.

---

# 38. IMPORTANT IMPLEMENTATION RULES

Do NOT:

- Fake PQ cryptographic verification
- Store private keys on the server
- Hard-code secrets
- Remove existing working services unnecessarily
- Create duplicate portals
- Use insecure plaintext passwords as the primary authentication mechanism
- Claim the simulator is a production TLS implementation
- Claim ML DDoS detection guarantees protection
- Break existing CA/OCSP/CT functionality

DO:

- Reuse existing code
- Refactor cleanly
- Maintain backward compatibility where practical
- Add tests
- Add validation
- Add audit logging
- Use proper database relationships
- Use secure cryptographic APIs
- Document limitations

---

# 39. FINAL UI PAGES

The final application should contain at least:

```text
PUBLIC
├── Home
├── About PQ Security
├── Course Catalog
├── Certificate Verification
└── PQ Login

STUDENT
├── Dashboard
├── My Courses
├── Course Details
├── Lesson Viewer
├── Assignments
├── Quizzes
├── Exams
├── Progress
├── Certificates
├── Profile
└── Security

INSTRUCTOR
├── Dashboard
├── My Courses
├── Create Course
├── Modules
├── Lessons
├── Assignments
├── Quiz Management
├── Exam Management
├── Student Progress
└── Certificate Requests

ADMIN
├── Dashboard
├── Users
├── Courses
├── Certificates
├── OCSP Monitoring
├── CT Log
├── Merkle Tree
├── PQ Authentication Logs
├── DDoS Monitoring
├── System Health
└── Audit Logs
```

---

# 40. FINAL PRODUCT GOAL

The final system should feel like a real secure government/education e-service platform.

The core concept is:

```text
                POST-QUANTUM IDENTITY
                        │
                        ▼
                ONE SECURE PORTAL
                        │
          ┌─────────────┴─────────────┐
          ▼                           ▼
        E-SERVICES                   LMS
                                      │
                        ┌─────────────┼─────────────┐
                        ▼             ▼             ▼
                     Courses      Assessment    Progress
                                                    │
                                                    ▼
                                             PQ Certificate
                                                    │
                         ┌──────────────────────────┼────────────┐
                         ▼                          ▼            ▼
                        CA                         OCSP         CT LOG
                   ML-DSA Signing              Validation    Merkle Proof
```

Build this as a cohesive production-style project, not as disconnected demos.

Before making major architectural changes, inspect the existing implementation and preserve compatible components.

At the end, provide:

1. List of files created
2. List of files modified
3. Database migration changes
4. API endpoints added
5. Frontend pages added
6. Security improvements
7. Test results
8. Docker startup instructions
9. Known limitations
10. Recommended next improvements

The final result must compile/run successfully and all major flows must be testable end-to-end.