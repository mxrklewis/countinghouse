from datetime import date
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ConnectionCreate(BaseModel):
    kind: Literal["restricted_key", "connect_account"] = "restricted_key"
    api_key: Optional[str] = Field(default=None, description="read-only restricted key (rk_...); never a full secret key")
    stripe_account_id: str = "self"
    verify: bool = True


class IngestRequest(BaseModel):
    objects: Optional[list[str]] = None
    full: bool = False


class DailyRequest(BaseModel):
    calculation_date: Optional[date] = None
    ingest: bool = True


class RangeRequest(BaseModel):
    start: date
    end: date


class CatchupRequest(BaseModel):
    start: Optional[date] = None
    end: Optional[date] = None


class ReplayRequest(BaseModel):
    dates: list[date] = Field(min_length=1, max_length=400)


class ModeRequest(BaseModel):
    mode: Literal["shadow", "active"]


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class AccountAssign(BaseModel):
    account_id: Optional[UUID] = None     # null = remove from account
