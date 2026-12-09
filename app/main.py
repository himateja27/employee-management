import logging
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import require_session, router as session_router
from app.database import DatabaseConfigurationError, get_session
from app.models import Employee
from app.schemas import EmployeeCreate, EmployeeRead, EmployeeUpdate

app = FastAPI(title="Employee API")
logger = logging.getLogger(__name__)
employees = APIRouter(prefix="/employees", dependencies=[Depends(require_session)])
SessionDependency = Annotated[Session, Depends(get_session)]


@app.middleware("http")
async def disable_response_caching(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/healthz", include_in_schema=False)
def liveness():
    return {"status": "ok"}


@app.get("/health")
def health(session: SessionDependency):
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "healthy", "database": "connected"}


@app.exception_handler(DatabaseConfigurationError)
def database_config_error_handler(request: Request, exc: DatabaseConfigurationError):
    logger.error("Database configuration: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


@app.exception_handler(SQLAlchemyError)
def database_error_handler(request: Request, exc: SQLAlchemyError):
    return JSONResponse(status_code=500, content={"detail": "Database operation failed"})


@employees.post("", response_model=EmployeeRead, status_code=status.HTTP_201_CREATED)
def create_employee(data: EmployeeCreate, session: SessionDependency):
    employee = Employee(**data.model_dump())
    session.add(employee)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if exc.orig.args and exc.orig.args[0] == 1062:
            raise HTTPException(status_code=409, detail="Employee ID already exists") from None
        raise
    except SQLAlchemyError:
        session.rollback()
        raise
    return employee


@employees.get("", response_model=list[EmployeeRead])
def list_employees(
    session: SessionDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return session.scalars(
        select(Employee).order_by(Employee.employee_id).limit(limit).offset(offset)
    ).all()


@employees.get("/{employee_id}", response_model=EmployeeRead)
def get_employee(employee_id: int, session: SessionDependency):
    employee = session.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    return employee


@employees.patch("/{employee_id}", response_model=EmployeeRead)
def update_employee(employee_id: int, data: EmployeeUpdate, session: SessionDependency):
    employee = get_employee(employee_id, session)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(employee, field, value)
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    return employee


@employees.delete("/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_employee(employee_id: int, session: SessionDependency):
    employee = get_employee(employee_id, session)
    try:
        session.delete(employee)
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    return Response(status_code=status.HTTP_204_NO_CONTENT)


app.include_router(session_router)
app.include_router(employees)
