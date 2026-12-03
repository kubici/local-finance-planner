CREATE TABLE accounts(id TEXT PRIMARY KEY,name TEXT NOT NULL,institution TEXT,account_type TEXT,ownership TEXT);
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE monthly_inputs(owner TEXT NOT NULL,role TEXT NOT NULL,month TEXT NOT NULL,amount TEXT NOT NULL,PRIMARY KEY(owner,role,month));
CREATE TABLE observations(scope TEXT NOT NULL,month TEXT NOT NULL,amount TEXT NOT NULL,PRIMARY KEY(scope,month));
CREATE TABLE openings(scope TEXT PRIMARY KEY,amount TEXT NOT NULL);
CREATE TABLE positions(id TEXT PRIMARY KEY,name TEXT NOT NULL,category TEXT NOT NULL,
 project TEXT,role TEXT NOT NULL,planning_mode TEXT NOT NULL,scenario TEXT REFERENCES scenarios(id),enabled INTEGER NOT NULL CHECK(enabled IN(0,1)));
CREATE TABLE rules(id TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE scenarios(id TEXT PRIMARY KEY,name TEXT NOT NULL);
CREATE TABLE source_archive(sheet TEXT NOT NULL,row_number INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(sheet,row_number));
CREATE TABLE states(id INTEGER PRIMARY KEY,position_id TEXT NOT NULL REFERENCES positions(id),
 component TEXT NOT NULL,valid_from TEXT NOT NULL,valid_to TEXT,amount TEXT NOT NULL,
 basis TEXT NOT NULL CHECK(basis IN('monthly','annual')),kind TEXT NOT NULL,
 allocation TEXT NOT NULL,account TEXT REFERENCES accounts(id),source_refs TEXT NOT NULL,
 CHECK(valid_to IS NULL OR valid_to>valid_from),UNIQUE(position_id,component,valid_from));
CREATE TRIGGER reject_overlapping_state BEFORE INSERT ON states
WHEN EXISTS(SELECT 1 FROM states s WHERE s.position_id=NEW.position_id AND s.component=NEW.component
AND s.valid_from<COALESCE(NEW.valid_to,'9999-12-01') AND NEW.valid_from<COALESCE(s.valid_to,'9999-12-01'))
BEGIN SELECT RAISE(ABORT,'overlapping validity interval'); END;
CREATE TRIGGER reject_overlapping_state_update BEFORE UPDATE ON states
WHEN EXISTS(SELECT 1 FROM states s WHERE s.id<>NEW.id AND s.position_id=NEW.position_id AND s.component=NEW.component
AND s.valid_from<COALESCE(NEW.valid_to,'9999-12-01') AND NEW.valid_from<COALESCE(s.valid_to,'9999-12-01'))
BEGIN SELECT RAISE(ABORT,'overlapping validity interval'); END;
