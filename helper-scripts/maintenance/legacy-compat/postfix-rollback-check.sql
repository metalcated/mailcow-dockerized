-- Refuse an image-only rollback when 1.80 would ignore policy or change routing.
-- Run against the migrated DB with alias edits paused. No DDL or data changes.
DELIMITER //
BEGIN NOT ATOMIC
  IF EXISTS (SELECT 1 FROM alias WHERE sender_allowed <> 1) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Sender restrictions require the new maps';
  END IF;
  IF EXISTS (SELECT 1 FROM spamalias WHERE permanent <> 0) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Permanent aliases require the new maps';
  END IF;
END//
DELIMITER ;
