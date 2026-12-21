from pydantic import BaseModel, Field, field_validator

from . import config


class IncidentCreate(BaseModel):
    asset_id: str
    incident_type: str
    severity: str
    description: str = Field(default="", max_length=500)

    @field_validator("severity")
    @classmethod
    def _severity(cls, v):
        if v not in config.SEVERITY_LEVELS:
            raise ValueError(f"severity must be one of {list(config.SEVERITY_LEVELS)}")
        return v

    @field_validator("incident_type")
    @classmethod
    def _type(cls, v):
        if v not in config.INCIDENT_TYPES:
            raise ValueError(f"incident_type must be one of {config.INCIDENT_TYPES}")
        return v


class TelemetrySimulate(BaseModel):
    asset_id: str
    inject_anomaly: bool = False
