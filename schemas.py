"""Validated API request and response schemas."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    plan: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class StationConfig(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_rate: float = Field(gt=0)
    base_defect_rate: float = Field(ge=0, le=1)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Station name cannot be empty")
        return value


class FactoryLineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    stations: list[StationConfig] = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Line name cannot be empty")
        return value


class FactoryLineResponse(BaseModel):
    id: int
    user_id: int
    name: str
    stations: list[StationConfig]
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


DisruptionType = Literal["machine_breakdown", "supply_delay", "quality_drop"]


class DisruptionCreate(BaseModel):
    disruption_type: DisruptionType
    severity: float = Field(ge=0, le=1)
    duration_ticks: int = Field(ge=1, le=1000)


class DisruptionResponse(BaseModel):
    id: int
    disruption_type: str
    severity: float
    started_at_tick: int
    duration_ticks: int
    is_active: bool
    remaining_ticks: int = 0
    model_config = ConfigDict(from_attributes=True)


class ProductionEventResponse(BaseModel):
    id: int
    tick_number: int
    station_name: str
    units_produced: int
    defective_units: int
    model_config = ConfigDict(from_attributes=True)


class TickResponse(BaseModel):
    line_id: int
    ticks_run: int
    results: list[ProductionEventResponse]


class LineStatusResponse(BaseModel):
    line_name: str
    latest_tick: int
    ticks_considered: int
    recent_units_produced: int
    recent_defective_units: int
    recent_defect_rate: float
    active_disruptions: list[DisruptionResponse]


class AgentReportItem(BaseModel):
    run_id: int
    agent_type: str
    report: str
    based_on: dict[str, Any]
    created_at: datetime


class AgentReportHistoryItem(BaseModel):
    run_id: int
    line_id: int
    agent_type: str
    report: str
    based_on: dict[str, Any]
    created_at: datetime


class RunAllResponse(BaseModel):
    specialists: dict[str, AgentReportItem]
    coordinator: AgentReportItem


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def trim_key_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("API key name cannot be empty")
        return value


class ApiKeyCreatedResponse(BaseModel):
    id: int
    name: str
    key_prefix: str
    api_key: str
    is_active: bool
    created_at: datetime


class ApiKeyResponse(BaseModel):
    id: int
    name: str
    key_prefix: str | None
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class UsageResponse(BaseModel):
    plan: str
    factory_lines_used: int
    factory_line_limit: int
    agent_runs_today: int
    daily_agent_run_limit: int
    api_calls_today: int
    daily_api_call_limit: int
    last_reset_date: str
