"""Table definitions for both source systems (dialect-neutral SQLAlchemy Core).

The same definitions compile to Oracle (VARCHAR2/NUMBER), MySQL and SQLite DDL.
"""
from sqlalchemy import Column, Date, Index, Integer, MetaData, Numeric, String, Table

oas_md = MetaData()
oas_applications = Table(
    "oas_applications", oas_md,
    Column("application_id", Integer, primary_key=True, autoincrement=False),
    Column("reg_no", String(20)),                       # assigned only at enrolment
    Column("program_code", String(10), nullable=False),
    Column("admission_year", Integer, nullable=False),
    Column("application_date", Date, nullable=False),
    Column("application_status", String(20), nullable=False),
    Column("fee_paid", String(1)),
    Column("fee_amount", Numeric(10, 2)),
    Index("ix_oas_reg_no", "reg_no"),
    Index("ix_oas_year_prog", "admission_year", "program_code"),
)
oas_program_capacity = Table(
    "oas_program_capacity", oas_md,
    Column("program_code", String(10), primary_key=True),
    Column("admission_year", Integer, primary_key=True),
    Column("seats", Integer, nullable=False),
)

ums_md = MetaData()
ums_students = Table(
    "ums_students", ums_md,
    Column("student_id", Integer, primary_key=True, autoincrement=False),
    Column("reg_no", String(20), nullable=False),
    Column("program_code", String(10), nullable=False),
    Column("admission_year", Integer, nullable=False),
    Column("student_status", String(15), nullable=False),
    Column("fee_status", String(10), nullable=False),
    Column("tuition_fee", Numeric(10, 2)),
    Index("ix_ums_reg_no", "reg_no"),
)
