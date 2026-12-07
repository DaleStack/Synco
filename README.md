# Synco Gym Management System

Synco is a web-based gym administration application built with FastAPI, SQLAlchemy, Jinja templates, and SQLAdmin. It manages staff accounts, gym members, subscription plans, payments, chat history, and administrative reports.

The application also includes an Ollama-powered administrative assistant that can perform supported gym-management actions through tools.

## Features

- Staff and administrator login
- Role-based access control
- Member registration and membership renewal
- Active, expiring, expired, and archived member tracking
- Subscription plan management
- Revenue and financial activity reports
- Staff account and profile management
- Persistent AI chat sessions
- AI-assisted member searches and membership actions
- Automatic daily membership status reconciliation
- SQLAdmin database dashboard
- CSV member exports
- SQLite for local development and PostgreSQL support for deployment

## Technology

- Python 3.13+
- FastAPI
- SQLAlchemy and Alembic
- SQLite or PostgreSQL
- Jinja2 templates
- SQLAdmin
- Ollama
- APScheduler
- Uvicorn
- pytest

## Project Structure

```text
core/
  agent.py         Ollama chat agent
  background.py    Scheduled membership reconciliation
  database.py      Database engine and sessions
  models.py        SQLAlchemy models
  mcp_tools.py     AI tool implementations
  security.py      Authentication and authorization
routes/
  api_*.py         REST API routes
  auth.py          Login and logout routes
  pages.py         HTML page routes
templates/         Jinja HTML templates
alembic/           Database migrations
tests/             pytest test suite
main.py            FastAPI application entry point
```

## Environment Variables

Copy `.env.example` to `.env`, then provide real values:

```env
OLLAMA_HOST=https://ollama.com
OLLAMA_API_KEY=your-ollama-api-key
DATABASE_URL=sqlite:///./synco.db
SESSION_SECRET_KEY=a-long-random-secret
CRON_SECRET=a-long-random-cron-secret
```

For PostgreSQL, use a database URL such as:

```env
DATABASE_URL=postgresql://user:password@host:5432/database
```

Do not commit `.env` or real API keys.

## Local Setup

This project uses `uv` and targets Python 3.13 or newer.

```powershell
uv sync
Copy-Item .env.example .env
uv run alembic upgrade head
uv run uvicorn main:app --reload
```

Open:

- Application: http://127.0.0.1:8000
- API documentation: http://127.0.0.1:8000/docs
- Database admin: http://127.0.0.1:8000/sysadmin

## Tests

Run the test suite with:

```powershell
uv run pytest
```

## Membership Reconciliation

Synco updates membership statuses based on their expiration dates:

- Memberships past their end date become **Expired**
- Memberships expiring within three days become **Expiring Soon**
- Active memberships remain **Active**

In a normal server process, reconciliation runs daily at midnight Philippine time. It can also be triggered through:

```text
GET /api/cron/reconcile
```

The cron route may require the `Authorization: Bearer <CRON_SECRET>` header.

## Deployment

The included `vercel.json` configures the FastAPI entry point and a scheduled reconciliation request. Configure all environment variables in the deployment platform.

For Vercel/serverless deployments, APScheduler is disabled and reconciliation is handled by the configured cron endpoint.