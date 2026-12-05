-- Transferência entre volumes (SPEC §8.4, EXE-07). A cópia é criada no destino,
-- conferida por SHA-256 e só então a origem vai para a Lixeira. Cada etapa fica
-- durável no journal para que a recuperação saiba o que aconteceu:
-- copy_identity é a identidade no volume do arquivo que o executor criou, gravada
-- logo após a criação. sha256 é o hash da origem, gravado só depois de a cópia
-- conferir com ela. Sem sha256, a cópia não foi aprovada.
ALTER TABLE journal ADD COLUMN copy_identity TEXT;

ALTER TABLE journal ADD COLUMN sha256 TEXT
