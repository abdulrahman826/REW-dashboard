CREATE TABLE audit_log (
	id INTEGER NOT NULL, 
	at DATETIME NOT NULL, 
	user_id INTEGER, 
	entity VARCHAR(32) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	action VARCHAR(32) NOT NULL, 
	"before" JSON, 
	"after" JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);
CREATE TABLE customers (
	id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	name_key VARCHAR(120) NOT NULL, 
	phone VARCHAR(32), 
	place VARCHAR(80), 
	notes TEXT, 
	created_at DATETIME NOT NULL, 
	merged_into_id INTEGER, 
	PRIMARY KEY (id), 
	UNIQUE (name_key), 
	FOREIGN KEY(merged_into_id) REFERENCES customers (id)
);
CREATE TABLE estimates (
	id INTEGER NOT NULL, 
	customer_id INTEGER, 
	created_by INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	inputs JSON NOT NULL, 
	results JSON NOT NULL, 
	note VARCHAR(500), 
	PRIMARY KEY (id), 
	FOREIGN KEY(customer_id) REFERENCES customers (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
);
CREATE TABLE idempotency_keys (
	"key" VARCHAR(200) NOT NULL, 
	user_id INTEGER NOT NULL, 
	method_path VARCHAR(200) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	response_status INTEGER NOT NULL, 
	response_json TEXT NOT NULL, 
	created_at FLOAT NOT NULL, 
	PRIMARY KEY ("key"), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);
CREATE TABLE jobs (
	id INTEGER NOT NULL, 
	order_no INTEGER NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	customer_id INTEGER NOT NULL, 
	order_date DATE NOT NULL, 
	width_in VARCHAR, 
	height_in VARCHAR, 
	thickness_mm VARCHAR, 
	pieces INTEGER, 
	weight_kg VARCHAR, 
	price_per_kg VARCHAR, 
	density VARCHAR, 
	sheet_cost_per_kg VARCHAR, 
	scrap_per_kg VARCHAR, 
	amount_paise INTEGER NOT NULL, 
	payment_mode_id INTEGER, 
	estimate_id INTEGER, 
	notes TEXT, 
	rates_source VARCHAR(8) NOT NULL, 
	sheet_weight_kg VARCHAR, 
	waste_kg VARCHAR, 
	sheet_cost VARCHAR, 
	scrap_value VARCHAR, 
	profit VARCHAR NOT NULL, 
	created_at DATETIME NOT NULL, 
	created_by INTEGER NOT NULL, 
	updated_at DATETIME, 
	deleted_at DATETIME, 
	delete_reason TEXT, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_job_kind CHECK (kind in ('cut','extra_cutting')), 
	CONSTRAINT ck_job_whole_rupees CHECK (amount_paise >= 0 and amount_paise % 100 = 0), 
	CONSTRAINT ck_job_rates_source CHECK (rates_source in ('entered','default')), 
	UNIQUE (order_no), 
	FOREIGN KEY(customer_id) REFERENCES customers (id), 
	FOREIGN KEY(payment_mode_id) REFERENCES payment_modes (id), 
	FOREIGN KEY(estimate_id) REFERENCES estimates (id), 
	FOREIGN KEY(created_by) REFERENCES users (id)
);
CREATE TABLE materials (
	id INTEGER NOT NULL, 
	name VARCHAR(64) NOT NULL, 
	density VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
INSERT INTO "materials" VALUES(1,'Steel','8.2');
CREATE TABLE meta (
	"key" VARCHAR(64) NOT NULL, 
	value TEXT NOT NULL, 
	PRIMARY KEY ("key")
);
INSERT INTO "meta" VALUES('schema_version','3');
CREATE TABLE payment_modes (
	id INTEGER NOT NULL, 
	name VARCHAR(32) NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
INSERT INTO "payment_modes" VALUES(1,'Phone Pay',1);
INSERT INTO "payment_modes" VALUES(2,'Google Pay',1);
INSERT INTO "payment_modes" VALUES(3,'Cash',1);
CREATE TABLE payments (
	id INTEGER NOT NULL, 
	customer_id INTEGER NOT NULL, 
	job_id INTEGER, 
	paid_on DATE NOT NULL, 
	amount_paise INTEGER NOT NULL, 
	mode_id INTEGER, 
	note TEXT, 
	created_by INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	voided_at DATETIME, 
	void_reason TEXT, 
	voided_by INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_payment_positive CHECK (amount_paise > 0), 
	FOREIGN KEY(customer_id) REFERENCES customers (id), 
	FOREIGN KEY(job_id) REFERENCES jobs (id), 
	FOREIGN KEY(mode_id) REFERENCES payment_modes (id), 
	FOREIGN KEY(created_by) REFERENCES users (id), 
	FOREIGN KEY(voided_by) REFERENCES users (id)
);
CREATE TABLE scrap_sales (
	id INTEGER NOT NULL, 
	sold_on DATE NOT NULL, 
	weight_kg VARCHAR NOT NULL, 
	amount_paise INTEGER NOT NULL, 
	buyer VARCHAR(120), 
	note TEXT, 
	created_by INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	voided_at DATETIME, 
	void_reason TEXT, 
	voided_by INTEGER, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_scrap_whole_rupees CHECK (amount_paise > 0 and amount_paise % 100 = 0), 
	FOREIGN KEY(created_by) REFERENCES users (id), 
	FOREIGN KEY(voided_by) REFERENCES users (id)
);
CREATE TABLE settings (
	"key" VARCHAR(64) NOT NULL, 
	value TEXT NOT NULL, 
	PRIMARY KEY ("key")
);
CREATE TABLE thickness_options (
	id INTEGER NOT NULL, 
	mm VARCHAR NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (mm)
);
INSERT INTO "thickness_options" VALUES(1,'1');
INSERT INTO "thickness_options" VALUES(2,'1.6');
INSERT INTO "thickness_options" VALUES(3,'2');
INSERT INTO "thickness_options" VALUES(4,'2.5');
INSERT INTO "thickness_options" VALUES(5,'3');
INSERT INTO "thickness_options" VALUES(6,'4');
INSERT INTO "thickness_options" VALUES(7,'5');
INSERT INTO "thickness_options" VALUES(8,'6');
INSERT INTO "thickness_options" VALUES(9,'8');
INSERT INTO "thickness_options" VALUES(10,'10');
INSERT INTO "thickness_options" VALUES(11,'12');
CREATE TABLE users (
	id INTEGER NOT NULL, 
	username VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(200) NOT NULL, 
	role VARCHAR(16) NOT NULL, 
	active BOOLEAN NOT NULL, 
	credential_version INTEGER DEFAULT '0' NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_user_role CHECK (role in ('owner','assistant')), 
	UNIQUE (username)
);
INSERT INTO "users" VALUES(1,'owner','scrypt$1359ca6e3f2596a80069b41f3fc5beb5$992c7d1745728a9ba160991edceef9e971dc7a9c2b48be7453da2438aae3fa8e26ec5f3680cf97118dc854fad8fc2f2e6c7ec75752ffba4f53178dc053620745','owner',1,0,'2026-11-22 17:02:56.139982');
INSERT INTO "users" VALUES(2,'asst','scrypt$36c5c21dc0b7e3e46316895841fc42f6$9843e51b35af7b68f0ced7533d0507b7e22b1fc22f2617a0e333b3d7729be79d29217439b0419c4c6193ce2d61a7f5233763b48f5355f3b7c89ab47083c7f04b','assistant',1,0,'2026-11-22 17:02:56.197806');
