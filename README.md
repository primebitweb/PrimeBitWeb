# PrimeBitWeb AI Company OS

A comprehensive AI-powered company management platform with 25 specialized AI employees across 7 departments.

## Tech Stack

- **Frontend**: Next.js, TypeScript, Tailwind CSS, React
- **Backend**: Python, FastAPI, Pydantic
- **Database**: PostgreSQL, SQLAlchemy, Alembic
- **AI Orchestration**: LangGraph
- **Languages**: Arabic / English with RTL/LTR support

## Project Structure

```
primebitweb/
├── apps/
│   ├── web/          # Next.js frontend
│   └── api/          # FastAPI backend
├── database/
│   ├── migrations/   # Alembic migrations
│   └── seeds/        # Database seed data
├── ai/
│   ├── employees/    # AI employee definitions
│   ├── workflows/    # LangGraph workflow definitions
│   └── prompts/      # Prompt templates
├── docs/
└── scripts/
```

## Getting Started

1. Copy `.env.example` to `.env` and configure values.
2. Initialize the PostgreSQL database (see scripts).
3. Install dependencies: `npm install` in each app directory.
4. Start the backend and frontend.

## Phases

The implementation follows a strict phase-by-phase approach (Phase 0 through Phase N), with mandatory testing and user approval before proceeding to the next phase.
