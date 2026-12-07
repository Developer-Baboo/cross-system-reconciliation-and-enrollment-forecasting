-- UMS tables for Oracle (generated from scripts/schema.py)
CREATE TABLE ums_students (
	student_id INTEGER NOT NULL, 
	reg_no VARCHAR2(20 CHAR) NOT NULL, 
	program_code VARCHAR2(10 CHAR) NOT NULL, 
	admission_year INTEGER NOT NULL, 
	student_status VARCHAR2(15 CHAR) NOT NULL, 
	fee_status VARCHAR2(10 CHAR) NOT NULL, 
	tuition_fee NUMERIC(10, 2), 
	PRIMARY KEY (student_id)
);

CREATE INDEX ix_ums_reg_no ON ums_students (reg_no);
