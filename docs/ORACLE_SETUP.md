# Running UMS on a real Oracle database

1. Start Oracle XE with Docker (image: `gvenzl/oracle-xe`):
   ```bash
   docker run -d --name ums-oracle -p 1521:1521 \
     -e ORACLE_PASSWORD=sys_pw -e APP_USER=ums -e APP_USER_PASSWORD=ums_pw \
     gvenzl/oracle-xe:21-slim
   ```
   Wait until `docker logs ums-oracle` says the database is ready. The service name is `XEPDB1`.
   (Alternatively install Oracle Database XE from oracle.com and create a user with `CREATE SESSION`,
   `CREATE TABLE` and unlimited tablespace quota.)
2. Point the project at it. `python-oracledb` runs in thin mode, so no Oracle Client install is needed:
   ```bash
   export UMS_URL="oracle+oracledb://ums:ums_pw@localhost:1521/?service_name=XEPDB1"
   ```
3. Re-run `python setup_databases.py`, then `python reconcile.py` and `python forecast.py`.
4. Compare the created table with `sql/ums_oracle_ddl.sql`.

If something fails on Oracle, the likely suspects are column-name case, date handling in the loader,
or the empty-string-equals-NULL rule. These are exactly the things to fix and note in your README.
