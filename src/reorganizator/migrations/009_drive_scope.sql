-- Conta do Google Drive para computador em que a varredura começou, pelo rótulo
-- do volume. O índice de arquivo do cliente muda a cada reinício, então a
-- comparação de rodadas no Drive usa a conta e o caminho em vez da identidade.
ALTER TABLE scan_runs ADD COLUMN root_volume TEXT;
