FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY application*.py discovery*.py tailor*.py match*.py extract*.py parse_*.py resume_*.py resumes.py profiles.py main.py config.py base.py models.py database.py registration.py sessions.py verification.py delivery.py mailer.py ./services/api/
COPY alembic.ini .
COPY migrations ./migrations/
RUN mkdir -p /private/resumes /private/parse && chown 10001:10001 /private/resumes /private/parse && chmod 700 /private/resumes /private/parse
USER 10001
CMD ["uvicorn","services.api.main:app","--host","0.0.0.0","--port","8000","--no-proxy-headers","--no-access-log"]
