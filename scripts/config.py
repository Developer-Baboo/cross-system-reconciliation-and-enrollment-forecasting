"""Connection settings. Everything is driven by environment variables.

OAS (MySQL):   OAS_URL  or  MYSQL_USER / MYSQL_PASSWORD / MYSQL_HOST / MYSQL_PORT
UMS (Oracle):  UMS_URL, e.g. oracle+oracledb://ums:password@localhost:1521/?service_name=XEPDB1
               If UMS_URL is not set, a local SQLite file is used as a demo stand-in for Oracle.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATED = ROOT / "data" / "generated"
REFERENCE = ROOT / "data" / "reference"
OUTPUT = ROOT / "output"
DOCS = ROOT / "docs"
for p in (GENERATED, REFERENCE, OUTPUT, DOCS):
    p.mkdir(parents=True, exist_ok=True)


def oas_url() -> str:
    return os.getenv("OAS_URL") or "mysql+pymysql://{u}:{p}@{h}:{port}/oas_db".format(
        u=os.getenv("MYSQL_USER", "root"), p=os.getenv("MYSQL_PASSWORD", ""),
        h=os.getenv("MYSQL_HOST", "localhost"), port=os.getenv("MYSQL_PORT", "3306"))


def ums_url() -> str:
    return os.getenv("UMS_URL") or f"sqlite:///{ROOT / 'data' / 'ums_demo.db'}"
