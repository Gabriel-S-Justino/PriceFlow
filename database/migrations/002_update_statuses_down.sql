-- Migração 002 (down): volta o nome do status terminal anterior.
UPDATE price_updates SET status='finalizada' WHERE status='finalizado';
