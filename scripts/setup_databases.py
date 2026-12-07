"""Create tables and load the generated data into OAS (MySQL) and UMS (Oracle or SQLite demo).

  python setup_databases.py            # create + load
  python setup_databases.py --ddl      # write dialect-specific DDL files to sql/ (no DB needed)
"""
import sys
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.dialects import mysql, oracle
from sqlalchemy.schema import CreateTable, CreateIndex

from config import GENERATED, ROOT, oas_url, ums_url
from schema import oas_md, ums_md


def write_ddl():
    def ddl(md, dialect):
        out = []
        for t in md.sorted_tables:
            out.append(str(CreateTable(t).compile(dialect=dialect)).strip() + ";")
            out += [str(CreateIndex(i).compile(dialect=dialect)).strip() + ";" for i in t.indexes]
        return "\n\n".join(out) + "\n"
    (ROOT / "sql" / "ums_oracle_ddl.sql").write_text("-- UMS tables for Oracle (generated from scripts/schema.py)\n" + ddl(ums_md, oracle.dialect()))
    (ROOT / "sql" / "oas_mysql_ddl.sql").write_text("-- OAS tables for MySQL (generated from scripts/schema.py)\n" + ddl(oas_md, mysql.dialect()))
    print("wrote sql/ums_oracle_ddl.sql and sql/oas_mysql_ddl.sql")


def load(engine, md, files):
    md.drop_all(engine)
    md.create_all(engine)
    for table, csv in files.items():
        df = pd.read_csv(GENERATED / csv)
        if "application_date" in df:
            df["application_date"] = pd.to_datetime(df["application_date"]).dt.date
        df = df.astype(object).where(df.notna(), None)
        df.to_sql(table, engine, if_exists="append", index=False, chunksize=2000)
        print(f"  {table}: {len(df):,} rows")


if __name__ == "__main__":
    if "--ddl" in sys.argv:
        write_ddl()
        sys.exit()
    url = make_url(oas_url())
    if url.get_backend_name().startswith("mysql"):
        with create_engine(url._replace(database=None)).begin() as c:
            c.execute(text(f"CREATE DATABASE IF NOT EXISTS {url.database}"))
    print("OAS ->", url.render_as_string(hide_password=True))
    load(create_engine(url), oas_md, {"oas_applications": "oas_applications.csv",
                                      "oas_program_capacity": "oas_program_capacity.csv"})
    u = make_url(ums_url())
    print("UMS ->", u.render_as_string(hide_password=True))
    load(create_engine(u), ums_md, {"ums_students": "ums_students.csv"})
