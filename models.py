"""SQLAlchemy models for core tenancy, simulation, and future phase records."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    plan: Mapped[str] = mapped_column(String(20), default="free", nullable=False)
    # The existing Supabase users table has a required legacy `tier` column.
    # Keep it mapped so ORM inserts satisfy that schema without changing values.
    tier: Mapped[str] = mapped_column(String, default="free", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    factory_lines: Mapped[list["FactoryLine"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    usage_counters: Mapped[list["UsageCounter"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class FactoryLine(Base):
    __tablename__ = "factory_lines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Supabase's existing Phase 1 schema uses owner_id/config. Keep the
    # application-facing attributes stable while mapping to those columns.
    user_id: Mapped[int] = mapped_column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    stations: Mapped[list] = mapped_column("config", JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    owner: Mapped[User] = relationship(back_populates="factory_lines")
    production_events: Mapped[list["ProductionEvent"]] = relationship(back_populates="line", cascade="all, delete-orphan")
    disruptions: Mapped[list["Disruption"]] = relationship(back_populates="line", cascade="all, delete-orphan")
    agent_runs: Mapped[list["AgentRun"]] = relationship(back_populates="line", cascade="all, delete-orphan")


class ProductionEvent(Base):
    __tablename__ = "production_events"
    __table_args__ = (Index("ix_events_line_tick", "line_id", "tick_number"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("factory_lines.id", ondelete="CASCADE"), nullable=False)
    tick_number: Mapped[int] = mapped_column(Integer, nullable=False)
    station_name: Mapped[str] = mapped_column(String(120), nullable=False)
    units_produced: Mapped[int] = mapped_column(Integer, nullable=False)
    defective_units: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    line: Mapped[FactoryLine] = relationship(back_populates="production_events")


class Disruption(Base):
    __tablename__ = "disruptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("factory_lines.id", ondelete="CASCADE"), index=True, nullable=False)
    disruption_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[float] = mapped_column(Float, nullable=False)
    started_at_tick: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ticks: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    line: Mapped[FactoryLine] = relationship(back_populates="disruptions")


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("factory_lines.id", ondelete="CASCADE"), nullable=False)
    agent_type: Mapped[str] = mapped_column(String(80), nullable=False)
    input_data: Mapped[dict | None] = mapped_column(JSON)
    output_data: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(30), default="pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    line: Mapped[FactoryLine] = relationship(back_populates="agent_runs")


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    # Nullable for compatibility with any key rows created before prefixes
    # were stored; new keys always populate it.
    key_prefix: Mapped[str | None] = mapped_column(String(12), nullable=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    owner: Mapped[User] = relationship(back_populates="api_keys")


class UsageCounter(Base):
    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("user_id", "usage_date", name="uq_usage_user_date"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    usage_date: Mapped[str] = mapped_column(String(10), nullable=False)
    agent_runs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    api_calls: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    owner: Mapped[User] = relationship(back_populates="usage_counters")

    @property
    def agent_runs_today(self) -> int:
        return self.agent_runs

    @agent_runs_today.setter
    def agent_runs_today(self, value: int) -> None:
        self.agent_runs = value

    @property
    def api_calls_today(self) -> int:
        return self.api_calls

    @api_calls_today.setter
    def api_calls_today(self, value: int) -> None:
        self.api_calls = value

    @property
    def last_reset_date(self) -> str:
        return self.usage_date
