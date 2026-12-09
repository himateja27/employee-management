from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Employee(Base):
    __tablename__ = "employee"

    employee_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    employee_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    salary: Mapped[int | None] = mapped_column(Integer, nullable=True)