from typing import Literal

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str
    env: str


CheckState = Literal["ok", "unavailable"]


class ReadinessChecksOut(BaseModel):
    database: CheckState
    redis: CheckState


class ReadinessOut(BaseModel):
    status: Literal["ready"]
    checks: ReadinessChecksOut
