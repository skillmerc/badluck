PRAGMA journal_mode = WAL;
CREATE TABLE stock(id INTEGER PRIMARY KEY, item TEXT, sold INTEGER, note TEXT);
CREATE INDEX by_item ON stock(item, sold);
WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 60)
INSERT INTO stock SELECT i, 'item ' || (i * 7919 % 100), 0, printf('%.200c', 'x') FROM n;
