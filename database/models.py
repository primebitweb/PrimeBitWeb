"""Database models for PrimeBitWeb AI Company OS.

SQLAlchemy models mapped to PostgreSQL tables.
"""

import uuid

from sqlalchemy import UUID, Boolean, Column, DateTime, Integer, String, Text, func
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Department(Base):
    """Department model representing a company department."""

    __tablename__ = "departments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Project(Base):
    """Project model representing a company project."""

    __tablename__ = "projects"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    status = Column(
        String(50), nullable=False, server_default="pending"
    )
    department_id = Column(
        UUID(as_uuid=True), nullable=True
    )
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    # Relationship
    department = None  # Will be set via relationship later


class Task(Base):
    """Task model representing a work task."""

    __tablename__ = "tasks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(
        String(50), nullable=False, server_default="todo"
    )
    priority = Column(
        String(20), nullable=False, server_default="medium"
    )
    project_id = Column(
        UUID(as_uuid=True), nullable=True
    )
    assigned_to = Column(
        UUID(as_uuid=True), nullable=True
    )
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AIEmployee(Base):
    """AI Employee model representing an AI agent employee."""

    __tablename__ = "ai_employees"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False)
    role = Column(String(100), nullable=False)
    department_id = Column(
        UUID(as_uuid=True), nullable=True
    )
    model_name = Column(String(100), nullable=False)
    status = Column(
        String(50), nullable=False, server_default="active"
    )
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Workflow(Base):
    """Workflow model representing a business workflow."""

    __tablename__ = "workflows"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(
        String(50), nullable=False, server_default="pending"
    )
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class WorkflowStep(Base):
    """Workflow step model representing a step within a workflow."""

    __tablename__ = "workflow_steps"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id = Column(
        UUID(as_uuid=True), nullable=False
    )
    step_name = Column(String(200), nullable=False)
    step_order = Column(Integer, nullable=False)
    agent_type = Column(String(100), nullable=True)
    status = Column(
        String(50), nullable=False, server_default="pending"
    )
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )
