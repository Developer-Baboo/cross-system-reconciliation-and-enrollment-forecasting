-- OAS tables for MySQL (generated from scripts/schema.py)
CREATE TABLE oas_applications (
	application_id INTEGER NOT NULL, 
	reg_no VARCHAR(20), 
	program_code VARCHAR(10) NOT NULL, 
	admission_year INTEGER NOT NULL, 
	application_date DATE NOT NULL, 
	application_status VARCHAR(20) NOT NULL, 
	fee_paid VARCHAR(1), 
	fee_amount NUMERIC(10, 2), 
	PRIMARY KEY (application_id)
);

CREATE INDEX ix_oas_year_prog ON oas_applications (admission_year, program_code);

CREATE INDEX ix_oas_reg_no ON oas_applications (reg_no);

CREATE TABLE oas_program_capacity (
	program_code VARCHAR(10) NOT NULL, 
	admission_year INTEGER NOT NULL, 
	seats INTEGER NOT NULL, 
	PRIMARY KEY (program_code, admission_year)
);
