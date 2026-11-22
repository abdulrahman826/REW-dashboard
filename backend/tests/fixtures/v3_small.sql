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
INSERT INTO "audit_log" VALUES(1,'2026-11-22 17:02:56.576189',1,'customer',1,'create','null','{"name": "Test Customer A"}');
INSERT INTO "audit_log" VALUES(2,'2026-11-22 17:02:56.579186',1,'job',1,'create','null','{"order_no": 1, "kind": "cut", "customer_id": 1, "order_date": "2026-10-21", "width_in": "12", "height_in": "48", "thickness_mm": "2", "pieces": 2, "weight_kg": "10", "price_per_kg": "145", "density": "7.9", "sheet_cost_per_kg": "70", "scrap_per_kg": "33", "amount_paise": 145000, "payment_mode_id": null, "estimate_id": null, "notes": null, "sheet_weight_kg": "11.742944256", "waste_kg": "1.742944256", "sheet_cost": "822.006097920", "scrap_value": "57.517160448", "profit": "685.511062528", "rates_source": "entered", "deleted_at": null, "delete_reason": null}');
INSERT INTO "audit_log" VALUES(3,'2026-11-22 17:02:56.593112',1,'customer',2,'create','null','{"name": "Test Customer B"}');
INSERT INTO "audit_log" VALUES(4,'2026-11-22 17:02:56.594115',1,'job',2,'create','null','{"order_no": 2, "kind": "cut", "customer_id": 2, "order_date": "2026-10-21", "width_in": "12", "height_in": "48", "thickness_mm": "2", "pieces": 3, "weight_kg": "10", "price_per_kg": "145", "density": "7.9", "sheet_cost_per_kg": "70", "scrap_per_kg": "33", "amount_paise": 145000, "payment_mode_id": null, "estimate_id": null, "notes": null, "sheet_weight_kg": "17.614416384", "waste_kg": "7.614416384", "sheet_cost": "1233.009146880", "scrap_value": "251.275740672", "profit": "468.266593792", "rates_source": "entered", "deleted_at": null, "delete_reason": null}');
INSERT INTO "audit_log" VALUES(5,'2026-11-22 17:02:56.610961',1,'payment',1,'create','null','{"customer_id": 1, "job_id": 1, "paid_on": "2026-11-22", "amount_paise": 10000, "mode_id": null, "note": null, "voided_at": null, "void_reason": null}');
INSERT INTO "audit_log" VALUES(6,'2026-11-22 17:02:56.614542',1,'payment',2,'create','null','{"customer_id": 2, "job_id": 2, "paid_on": "2026-11-22", "amount_paise": 5000, "mode_id": null, "note": null, "voided_at": null, "void_reason": null}');
INSERT INTO "audit_log" VALUES(7,'2026-11-22 17:02:56.639760',1,'scrap_sale',1,'create','null','{"sold_on": "2026-10-21", "weight_kg": "1.5", "amount_paise": 9000, "buyer": "Test Buyer", "note": null, "voided_at": null, "void_reason": null}');
INSERT INTO "audit_log" VALUES(8,'2026-11-22 17:02:56.646760',1,'customer',3,'create','null','{"name": "Test Customer C"}');
INSERT INTO "audit_log" VALUES(9,'2026-11-22 17:02:56.648765',1,'job',3,'create','null','{"order_no": 3, "kind": "cut", "customer_id": 3, "order_date": "2026-10-21", "width_in": "12", "height_in": "48", "thickness_mm": "2", "pieces": 2, "weight_kg": "10", "price_per_kg": "145", "density": "7.9", "sheet_cost_per_kg": "70", "scrap_per_kg": "33", "amount_paise": 145000, "payment_mode_id": null, "estimate_id": null, "notes": null, "sheet_weight_kg": "11.742944256", "waste_kg": "1.742944256", "sheet_cost": "822.006097920", "scrap_value": "57.517160448", "profit": "685.511062528", "rates_source": "entered", "deleted_at": null, "delete_reason": null}');
INSERT INTO "audit_log" VALUES(10,'2026-11-22 17:02:56.656270',1,'job',3,'delete','{"order_no": 3, "kind": "cut", "customer_id": 3, "order_date": "2026-10-21", "width_in": "12", "height_in": "48", "thickness_mm": "2", "pieces": 2, "weight_kg": "10", "price_per_kg": "145", "density": "7.9", "sheet_cost_per_kg": "70", "scrap_per_kg": "33", "amount_paise": 145000, "payment_mode_id": null, "estimate_id": null, "notes": null, "sheet_weight_kg": "11.742944256", "waste_kg": "1.742944256", "sheet_cost": "822.006097920", "scrap_value": "57.517160448", "profit": "685.511062528", "rates_source": "entered", "deleted_at": null, "delete_reason": null}','{"order_no": 3, "kind": "cut", "customer_id": 3, "order_date": "2026-10-21", "width_in": "12", "height_in": "48", "thickness_mm": "2", "pieces": 2, "weight_kg": "10", "price_per_kg": "145", "density": "7.9", "sheet_cost_per_kg": "70", "scrap_per_kg": "33", "amount_paise": 145000, "payment_mode_id": null, "estimate_id": null, "notes": null, "sheet_weight_kg": "11.742944256", "waste_kg": "1.742944256", "sheet_cost": "822.006097920", "scrap_value": "57.517160448", "profit": "685.511062528", "rates_source": "entered", "deleted_at": "2026-11-22T17:02:56.656270+00:00", "delete_reason": "test"}');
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
INSERT INTO "customers" VALUES(1,'Test Customer A','test customer a',NULL,NULL,NULL,'2026-11-22 17:02:56.575199',NULL);
INSERT INTO "customers" VALUES(2,'Test Customer B','test customer b',NULL,NULL,NULL,'2026-11-22 17:02:56.592114',NULL);
INSERT INTO "customers" VALUES(3,'Test Customer C','test customer c',NULL,NULL,NULL,'2026-11-22 17:02:56.646760',NULL);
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
INSERT INTO "jobs" VALUES(1,1,'cut',1,'2026-10-21','12','48','2',2,'10','145','7.9','70','33',145000,NULL,NULL,NULL,'entered','11.742944256','1.742944256','822.006097920','57.517160448','685.511062528','2026-11-22 17:02:56.578193',1,NULL,NULL,NULL);
INSERT INTO "jobs" VALUES(2,2,'cut',2,'2026-10-21','12','48','2',3,'10','145','7.9','70','33',145000,NULL,NULL,NULL,'entered','17.614416384','7.614416384','1233.009146880','251.275740672','468.266593792','2026-11-22 17:02:56.593112',1,NULL,NULL,NULL);
INSERT INTO "jobs" VALUES(3,3,'cut',3,'2026-10-21','12','48','2',2,'10','145','7.9','70','33',145000,NULL,NULL,NULL,'entered','11.742944256','1.742944256','822.006097920','57.517160448','685.511062528','2026-11-22 17:02:56.647762',1,NULL,'2026-11-22 17:02:56.656270','test');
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
INSERT INTO "payments" VALUES(1,1,1,'2026-11-22',10000,NULL,NULL,1,'2026-11-22 17:02:56.610961',NULL,NULL,NULL);
INSERT INTO "payments" VALUES(2,2,2,'2026-11-22',5000,NULL,NULL,1,'2026-11-22 17:02:56.614542',NULL,NULL,NULL);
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
INSERT INTO "scrap_sales" VALUES(1,'2026-10-21','1.5',9000,'Test Buyer',NULL,1,'2026-11-22 17:02:56.638754',NULL,NULL,NULL);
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
INSERT INTO "users" VALUES(1,'owner','scrypt$9336a2fe1c92ef1052aa751fefbbee0a$24ff8e0d4927317dbbf1efffde08e26eba25ec9b80ab7c1349b1320dc2698e5a0f3f470c5259a11c7cc6cf84dcabd807cbdf5e41c2ad2b3ed2d4f19ad634dc45','owner',1,0,'2026-11-22 17:02:56.371151');
INSERT INTO "users" VALUES(2,'asst','scrypt$1d77f5129abd9067cd42e00d33a28597$2f3a7b090abdd533d18eef907f9176d29e12c947cff934f95dc9f74eb69e09c02f0166387b35f5923180992dcb948d42c61bf6b1cb7ad5004c596c64e409739b','assistant',1,0,'2026-11-22 17:02:56.431986');
