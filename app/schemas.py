from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


EmployeeId = Annotated[int, Field(strict=True, ge=-2147483648, le=2147483647)]
EmployeeName = Annotated[str, Field(strict=True, min_length=1, max_length=50)]
Salary = Annotated[int, Field(strict=True, ge=0, le=2147483647)]


class EmployeeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: EmployeeId
    employee_name: EmployeeName
    salary: Salary


class EmployeeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_name: EmployeeName | None = None
    salary: Salary | None = None

    @field_validator("employee_name", "salary", mode="before")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Must not be null")
        return value

    @model_validator(mode="after")
    def require_update(self):
        if not self.model_fields_set:
            raise ValueError("Provide a name or salary to update")
        return self


class EmployeeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    employee_id: int
    employee_name: str | None
    salary: int | None