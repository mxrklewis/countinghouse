"""
Counting House: API Pydantic (Request Models)
"""

from datetime import date
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


# accounts
class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class AccountAssign(BaseModel):
    account_id: Optional[UUID] = None     # null = remove from account




# connections
class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ConnectionCreate(BaseModel):
    kind: Literal['restricted_key', 'connect_account'] = 'restricted_key'
    api_key: Optional[str] = Field(default=None, description='read-only restricted key (rk_...); never a full secret key')
    stripe_account_id: str = 'self'
    verify: bool = True




# main pipelines
class DailyRequest(BaseModel):
    calculation_date: Optional[date] = None
    ingest: bool = True


class BackfillRequest(BaseModel):
    start: date
    end: date


class CatchupRequest(BaseModel):
    start: Optional[date] = None
    end: Optional[date] = None


class ReplayRequest(BaseModel):
    dates: list[date] = Field(min_length=1, max_length=400)
