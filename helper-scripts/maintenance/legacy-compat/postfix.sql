-- Run as the application database owner, after refreshing the PHP startup event.
-- Additive and rerunnable: DDL commits implicitly. Do not drop these fields on rollback.
SET SESSION lock_wait_timeout = 10;
DELIMITER //
BEGIN NOT ATOMIC
  IF NOT EXISTS (SELECT 1 FROM versions WHERE application = 'db_schema' AND version = '20112024_1105')
     OR @@global.read_only <> 0 OR @@global.event_scheduler <> 'ON' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Expected a writable legacy database with events enabled';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM information_schema.EVENTS WHERE EVENT_SCHEMA = DATABASE()
        AND EVENT_NAME = 'clean_spamalias' AND STATUS = 'ENABLED'
        AND EVENT_DEFINITION LIKE '%AND permanent = 0%') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Upgrade the PHP cleanup event first';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
        AND ((TABLE_NAME = 'alias' AND COLUMN_NAME = 'sender_allowed')
          OR (TABLE_NAME = 'spamalias' AND COLUMN_NAME = 'permanent'))
        AND (COLUMN_TYPE <> 'tinyint(1)' OR IS_NULLABLE <> 'NO'
          OR NOT (COLUMN_DEFAULT <=> IF(TABLE_NAME = 'alias','1','0')))) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Existing alias policy column differs from the reviewed definition';
  END IF;
  ALTER TABLE spamalias ADD COLUMN IF NOT EXISTS permanent TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT;
  ALTER TABLE alias ADD COLUMN IF NOT EXISTS sender_allowed TINYINT(1) NOT NULL DEFAULT 1, ALGORITHM=INSTANT;
END//
DELIMITER ;
