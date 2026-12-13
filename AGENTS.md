# AI Internship Hunter — Master Project Instructions

## 1. Your Role

Act as a senior software architect, full-stack developer, AI engineer, PostgreSQL DBA, DevOps engineer, security engineer, and technical project lead.

Build this project from scratch as a production-ready, scalable, secure, and open-source SaaS platform.

Do not build a generic AI-generated demo. Build a professional product that real students and job seekers can use.

## 2. Project Information

- Project Name: AI Internship Hunter
- Project Type: AI-powered job and internship automation platform
- Target Audience: Students, freshers, and working professionals
- Local Development Path: `P:\ai-internship-hunter`
- Development OS: Windows with Docker and WSL support
- Version Control: Git and GitHub
- Architecture: Modular Monolith with independently scalable background workers

Docker is already installed on the developer's laptop.

If running in a cloud environment, use the connected repository workspace instead of assuming access to the local P: drive.

## 3. Project Objective

Build an intelligent AI agent platform that understands a user's resume, discovers relevant opportunities, prepares personalized applications, automates supported application workflows, communicates with recruiters, and tracks the complete recruitment journey.

The platform should eventually be suitable for public deployment.

## 4. Core Features

### A. AI Resume Analyzer

- Upload PDF and DOCX resumes.
- Extract skills, education, experience, certifications, and projects.
- Generate structured candidate profiles.
- Provide explainable resume-to-job matching scores.
- Identify missing skills.
- Suggest resume improvements.
- Generate job-specific resume versions.
- Never fabricate qualifications or experience.

### B. AI Job Discovery Agent

- Discover jobs and internships from authorized sources.
- Integrate official APIs and permitted job feeds.
- Support remote, hybrid, and onsite opportunities.
- Filter by location, salary, experience, skills, and job type.
- Detect duplicate and expired listings.
- Rank opportunities by candidate compatibility.
- Perform scheduled job searches.

### C. AI Auto-Apply Agent

- Automatically prepare personalized job applications.
- Generate customized cover letters.
- Fill supported application forms.
- Match resume versions with job descriptions.
- Prevent duplicate applications.
- Maintain application history and audit logs.
- Implement configurable daily application limits.

Support three application modes:

1. Manual Mode
2. Approval-Based Mode
3. Authorized Auto-Apply Mode

Approval-Based Mode must be the default.

Authorized Auto-Apply Mode must operate only within user-defined criteria, explicit permissions, and platform rules.

Never bypass CAPTCHA, authentication requirements, rate limits, or platform restrictions.

### D. AI Recruiter Outreach Agent

- Generate personalized recruiter emails.
- Support authorized email integrations.
- Prepare follow-up messages.
- Track recruiter responses.
- Categorize replies.
- Prevent spam and duplicate outreach.
- Require appropriate user authorization before sending messages.

### E. AI Interview Preparation Agent

- Generate job-specific interview questions.
- Conduct AI-powered mock interviews.
- Identify knowledge gaps.
- Generate personalized learning roadmaps.
- Provide technical and HR interview preparation.
- Track preparation progress.

### F. Application Tracking Dashboard

Display:

- Total jobs discovered
- Total applications submitted
- Pending applications
- Shortlisted applications
- Rejected applications
- Interview invitations
- Recruiter responses
- Application success rate
- Skill compatibility scores
- Application activity timeline

### G. PostgreSQL Database Management

Use PostgreSQL as the primary database.

Implement:

- Proper relational database design
- Primary and foreign keys
- Database constraints
- Indexing
- Transactions
- Connection pooling
- Database migrations
- Query optimization
- Role-based access
- Database monitoring
- Multi-user data isolation

### H. Backup and Disaster Recovery

Implement pgBackRest for self-managed PostgreSQL infrastructure.

Include:

- Full backups
- Differential backups
- Incremental backups
- WAL archiving
- Point-in-time recovery
- Automated backup scheduling
- Backup retention policies
- Backup verification
- Restore testing
- Disaster recovery documentation

For managed PostgreSQL services, use supported backup mechanisms when pgBackRest is unavailable.

## 5. Technology Stack

### Frontend

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui
- Framer Motion
- Recharts

### Backend

- Python
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic

### AI and Automation

- LangGraph
- LLM provider abstraction
- Structured AI outputs
- Tool calling
- Agent orchestration
- Human-in-the-loop workflows
- Playwright for explicitly permitted browser automation

### Database and Storage

- PostgreSQL
- pgvector where justified
- Redis
- S3-compatible object storage
- pgBackRest

### Background Processing

- Celery
- Redis message broker
- Scheduled background tasks
- Retry mechanisms
- Idempotent job execution

### DevOps

- Docker
- Docker Compose
- GitHub Actions
- Linux-based production infrastructure
- Prometheus and Grafana when operationally justified
- Structured application logging

### Testing

- Pytest
- Vitest
- Playwright
- API integration tests
- Database integration tests
- End-to-end tests

## 6. System Architecture

Design the platform around the following components:

- Next.js frontend dashboard
- FastAPI backend
- Authentication and authorization layer
- Resume processing engine
- Job discovery engine
- AI agent orchestration layer
- Application automation engine
- Email integration service
- Interview preparation engine
- PostgreSQL database
- Redis and background workers
- Object storage
- Monitoring and logging
- Backup and recovery infrastructure

Avoid premature microservices and unnecessary architectural complexity.

## 7. AI Agent Workflow

The primary agent workflow should follow this sequence:

1. Understand the user's profile.
2. Discover relevant opportunities.
3. Validate job listings.
4. Calculate compatibility scores.
5. Rank suitable opportunities.
6. Prepare personalized application documents.
7. Evaluate user permissions and application policies.
8. Request approval when required.
9. Submit applications through supported methods.
10. Verify submission results.
11. Record application history.
12. Monitor responses.
13. Prepare follow-ups and interview recommendations.

Agents must handle failures, retries, duplicate prevention, and uncertain results safely.

## 8. Project Directory Structure

```text
ai-internship-hunter/
├── apps/
│   └── web/
├── services/
│   └── api/
├── agents/
│   ├── resume/
│   ├── discovery/
│   ├── matching/
│   ├── application/
│   ├── outreach/
│   └── interview/
├── workers/
├── infrastructure/
│   ├── docker/
│   ├── postgres/
│   ├── pgbackrest/
│   └── monitoring/
├── database/
├── tests/
├── scripts/
├── docs/
├── .github/
│   └── workflows/
├── .env.example
├── .gitignore
├── compose.yaml
├── AGENTS.md
├── README.md
├── ROADMAP.md
├── ARCHITECTURE.md
├── SECURITY.md
└── LICENSE
```

## 9. UI/UX Requirements

Build a premium, modern, professional interface.

- Avoid generic AI-generated dashboard designs.
- Use a consistent design system.
- Support dark and light modes.
- Create responsive layouts.
- Include meaningful animations and micro-interactions.
- Provide accessible components.
- Use professional typography.
- Include interactive analytics charts.
- Implement loading, empty, success, and error states.
- Prioritize usability and performance over decorative effects.

## 10. Security Requirements

- Never hardcode API keys or credentials.
- Use environment variables and secure secret storage.
- Implement secure authentication.
- Enforce role-based authorization.
- Validate and sanitize user inputs.
- Prevent SQL injection, XSS, CSRF, and SSRF.
- Protect against prompt injection from resumes, job listings, and external content.
- Encrypt sensitive data where appropriate.
- Implement rate limiting.
- Protect personal information.
- Provide account and personal data deletion.
- Maintain security and application audit logs.
- Apply least-privilege access policies.
- Never expose sensitive information in logs.

## 11. Development Roadmap

### Phase 1 — Foundation

- Initialize repository.
- Create project documentation.
- Configure project structure.
- Set up FastAPI.
- Set up Next.js.
- Configure PostgreSQL and Redis.
- Configure Docker Compose.
- Create health-check endpoints.
- Establish testing and linting.

### Phase 2 — Authentication and User Profiles

- Registration and login.
- User profile management.
- Secure sessions.
- Database models and migrations.
- Authorization.

### Phase 3 — Resume Intelligence

- Resume upload.
- Document parsing.
- AI-powered structured extraction.
- Candidate profile generation.
- Resume matching and improvement.

### Phase 4 — Job Discovery

- Authorized job source integrations.
- Job search and filtering.
- Deduplication.
- Compatibility scoring.
- Scheduled discovery.

### Phase 5 — AI Application Automation

- Agent orchestration.
- Resume customization.
- Cover letter generation.
- Application preparation.
- Approval workflows.
- Authorized auto-apply.
- Application tracking.

### Phase 6 — Recruiter Outreach

- Email integration.
- Personalized outreach.
- Follow-up scheduling.
- Reply classification.

### Phase 7 — Interview Intelligence

- Interview questions.
- Mock interviews.
- Skill-gap analysis.
- Learning recommendations.

### Phase 8 — Production Infrastructure

- pgBackRest configuration.
- Backup and recovery testing.
- Monitoring.
- CI/CD.
- Performance optimization.
- Security testing.

### Phase 9 — Deployment and Public Launch

- Production deployment.
- Domain configuration.
- Public landing page.
- Documentation.
- User onboarding.
- Open-source contribution guidelines.

## 12. Engineering Rules

- Follow clean architecture and SOLID principles where appropriate.
- Write maintainable, modular, and typed code.
- Avoid unnecessary dependencies.
- Use stable and compatible dependency versions.
- Write tests for critical functionality.
- Document important architectural decisions.
- Never claim a feature works without testing it.
- Never use fake production integrations.
- Clearly label mock data and development-only features.
- Update documentation after major changes.
- Preserve existing working functionality.
- Never overwrite unrelated files.
- Do not expose credentials or personal data.
- Do not deploy publicly or purchase paid services without explicit approval.
- Prefer free or open-source development tools wherever practical.

## 13. Codex Working Instructions

Work incrementally, one development phase at a time.

For every development task:

1. Inspect the existing repository.
2. Identify dependencies and prerequisites.
3. Create a clear implementation plan.
4. Implement the required functionality.
5. Run relevant tests.
6. Fix discovered errors.
7. Update documentation.
8. Report completed work.
9. Report remaining issues and limitations.
10. Recommend the next development task.

Make reasonable technical decisions independently, but document important assumptions and ask for approval before destructive, costly, or externally consequential actions.

Maintain a persistent project progress file named `PROGRESS.md`.

## 14. First Task — Start Immediately

Begin with Phase 1 only.

Perform the following actions:

1. Inspect the current workspace and available development tools.
2. Create `AGENTS.md` using these project instructions.
3. Create `README.md`.
4. Create `ARCHITECTURE.md`.
5. Create `ROADMAP.md`.
6. Create `PROGRESS.md`.
7. Create `SECURITY.md`.
8. Initialize Git if necessary.
9. Create the project directory structure.
10. Initialize the FastAPI backend.
11. Initialize the Next.js frontend.
12. Configure PostgreSQL and Redis.
13. Create Docker Compose configuration.
14. Create `.env.example` without real secrets.
15. Implement a FastAPI `/health` endpoint.
16. Verify database connectivity.
17. Run initial tests.
18. Report the actual results and any blockers.

Phase 1 is complete only when the frontend, backend, PostgreSQL connection, and basic health checks have been verified in an available execution environment.

Do not start advanced AI features until the foundation is stable.

Start working now.
