-- Migração 002 (up): normaliza o status terminal para o fluxo de três etapas.
-- Reversão: UPDATE price_updates SET status='finalizada' WHERE status='finalizado';
UPDATE price_updates SET status='finalizado' WHERE status='finalizada';
