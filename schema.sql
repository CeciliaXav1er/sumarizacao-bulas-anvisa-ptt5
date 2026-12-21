-- Banco do corpus de bulas (SQLite).
-- Criado automaticamente pelo coletar.py. Para abrir: sqlite3 bulas.db

PRAGMA foreign_keys = ON;

-- Um medicamento registrado na Anvisa. Uma linha por produto tentado,
-- inclusive os que falharam, para o artigo informar as perdas da coleta.
CREATE TABLE IF NOT EXISTS medicamento (
    id_produto      INTEGER PRIMARY KEY,   -- id interno da Anvisa
    registro        TEXT NOT NULL,         -- número de registro
    nome            TEXT NOT NULL,         -- nome comercial ou genérico
    empresa         TEXT,
    principio_ativo TEXT,                  -- normalizado: minúsculas, ordem alfabética
                                           -- é a chave da divisão treino/validação/teste
    categoria       TEXT,                  -- Novo, Genérico, Similar...
    status          TEXT NOT NULL          -- resultado da coleta
        CHECK (status IN ('ok', 'pulado', 'sem_bula', 'erro')),
    motivo          TEXT,                  -- explicação quando status não é 'ok'
    origem          TEXT NOT NULL          -- de onde veio o dado
        CHECK (origem IN ('api', 'buladiff')),
    coletado_em     TEXT NOT NULL          -- data e hora (UTC)
);

-- Um documento de bula. Cada medicamento 'ok' tem duas linhas: vp e vps.
CREATE TABLE IF NOT EXISTS bula (
    id_bula         INTEGER PRIMARY KEY,
    id_produto      INTEGER NOT NULL REFERENCES medicamento(id_produto),
    tipo            TEXT NOT NULL          -- vp = paciente, vps = profissional
        CHECK (tipo IN ('vp', 'vps')),
    expediente      TEXT,                  -- identifica a versão da bula na Anvisa
    data_publicacao TEXT,                  -- AAAA-MM-DD
    arquivo         TEXT,                  -- caminho do PDF (vazio se veio do buladiff)
    sha256          TEXT NOT NULL,         -- impressão digital do PDF, detecta repetidos
    UNIQUE (id_produto, tipo)
);

-- O texto de uma seção da bula, já extraído do PDF (preenchida na etapa E3).
CREATE TABLE IF NOT EXISTS secao (
    id_secao INTEGER PRIMARY KEY,
    id_bula  INTEGER NOT NULL REFERENCES bula(id_bula),
    numero   INTEGER NOT NULL,             -- número da seção na bula
    texto    TEXT NOT NULL,
    palavras INTEGER NOT NULL,
    UNIQUE (id_bula, numero)
);

-- Um exemplo de treino: seção do profissional -> referência curta (etapa E3).
CREATE TABLE IF NOT EXISTS par (
    id_par           INTEGER PRIMARY KEY,
    tema             TEXT NOT NULL
        CHECK (tema IN ('indicacoes', 'contraindicacoes', 'advertencias',
                        'posologia', 'reacoes')),
    id_secao_entrada INTEGER NOT NULL REFERENCES secao(id_secao),  -- da vps
    id_secao_fonte   INTEGER NOT NULL REFERENCES secao(id_secao),  -- da vp
    referencia       TEXT NOT NULL,        -- frases centrais da vp, até 100 palavras
    split            TEXT                  -- vazio até a divisão por princípio ativo
        CHECK (split IN ('treino', 'validacao', 'teste')),
    UNIQUE (id_secao_entrada, id_secao_fonte)
);

CREATE INDEX IF NOT EXISTS idx_medicamento_pa ON medicamento(principio_ativo);
