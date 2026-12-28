"""Onde os dados ficam e como são abertos.

Tudo mora em uma pasta só:

    dados.sqlite            questões, provas, árvore, respostas e preferências
    arquivos/               imagens e arquivos originais, guardados pelo conteúdo
    antes-de-restaurar/     cópias feitas antes de cada restauração
    temporario/             sobras de trabalho, sem valor
    registro.log            erros inesperados

O formato dos dados é numerado. Cada etapa que mudar o formato acrescenta uma
conversão em CONVERSOES; é isso que permite restaurar cópias antigas.
"""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from programa.produto import IDENTIFICADOR
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import agora

NOME_DO_BANCO = "dados.sqlite"

_FORMATO_1 = """
CREATE TABLE prova (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  orgao TEXT NOT NULL, cargo TEXT NOT NULL, banca TEXT NOT NULL,
  ano INTEGER NOT NULL, nome TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '', carreira TEXT NOT NULL DEFAULT '', area TEXT NOT NULL DEFAULT '',
  especialidade TEXT NOT NULL DEFAULT '', escolaridade TEXT NOT NULL DEFAULT '',
  formacao TEXT NOT NULL DEFAULT '', regiao TEXT NOT NULL DEFAULT '', versao TEXT NOT NULL DEFAULT '',
  gabarito TEXT NOT NULL DEFAULT 'sem' CHECK (gabarito IN ('sem', 'preliminar', 'definitivo')),
  chave TEXT NOT NULL,
  busca TEXT NOT NULL,
  criada_em TEXT NOT NULL,
  excluida_em TEXT
);
CREATE INDEX prova_chave ON prova (chave);

CREATE TABLE prova_arquivo (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prova INTEGER NOT NULL REFERENCES prova (id) ON DELETE CASCADE,
  papel TEXT NOT NULL CHECK (papel IN ('prova', 'gabarito', 'planilha')),
  nome TEXT NOT NULL, arquivo TEXT NOT NULL, tamanho INTEGER NOT NULL
);
CREATE INDEX prova_arquivo_prova ON prova_arquivo (prova);

CREATE TABLE parte (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prova INTEGER NOT NULL REFERENCES prova (id) ON DELETE CASCADE,
  nome TEXT NOT NULL, ordem INTEGER NOT NULL
);
CREATE INDEX parte_prova ON parte (prova);

-- Nó da árvore: matéria é o nó sem pai; assunto, qualquer outro.
CREATE TABLE no (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pai INTEGER REFERENCES no (id),
  nome TEXT NOT NULL, chave TEXT NOT NULL, ordem INTEGER NOT NULL,
  nota TEXT NOT NULL DEFAULT '', nota_em TEXT
);
CREATE UNIQUE INDEX no_irmaos ON no (COALESCE(pai, 0), chave);

CREATE TABLE texto_associado (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conteudo TEXT NOT NULL
);

-- AUTOINCREMENT garante que o código nunca é reaproveitado.
-- prova_ref, ordem_ref e oculta são guardados para ganhar velocidade e sempre
-- podem ser refeitos a partir de questao_prova (ver referencias.py).
CREATE TABLE questao (
  codigo INTEGER PRIMARY KEY AUTOINCREMENT,
  tipo TEXT NOT NULL CHECK (tipo IN ('multipla', 'certo_errado', 'discursiva')),
  origem TEXT NOT NULL CHECK (origem IN ('prova', 'propria')),
  enunciado TEXT NOT NULL,
  resposta TEXT,
  situacao TEXT NOT NULL DEFAULT 'valida' CHECK (situacao IN ('valida', 'anulada')),
  desatualizada INTEGER NOT NULL DEFAULT 0,
  dificuldade INTEGER CHECK (dificuldade BETWEEN 1 AND 5),
  no INTEGER REFERENCES no (id) ON DELETE SET NULL,
  texto INTEGER REFERENCES texto_associado (id),
  impressao TEXT NOT NULL,
  prova_ref INTEGER NOT NULL DEFAULT 0,
  ordem_ref INTEGER NOT NULL DEFAULT 0,
  oculta INTEGER NOT NULL DEFAULT 0,
  criada_em TEXT NOT NULL, alterada_em TEXT NOT NULL
);
CREATE INDEX questao_fila ON questao (oculta, no, prova_ref, ordem_ref, codigo);
CREATE INDEX questao_no ON questao (no);
CREATE INDEX questao_impressao ON questao (impressao);
CREATE INDEX questao_texto ON questao (texto) WHERE texto IS NOT NULL;

CREATE TABLE alternativa (
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  letra TEXT NOT NULL, texto TEXT NOT NULL,
  PRIMARY KEY (questao, letra)
) WITHOUT ROWID;

CREATE TABLE questao_prova (
  prova INTEGER NOT NULL REFERENCES prova (id) ON DELETE CASCADE,
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  parte INTEGER REFERENCES parte (id) ON DELETE SET NULL,
  numero INTEGER NOT NULL, ordem INTEGER NOT NULL,
  PRIMARY KEY (prova, questao)
) WITHOUT ROWID;
CREATE INDEX questao_prova_questao ON questao_prova (questao);
CREATE INDEX questao_prova_parte ON questao_prova (parte);

CREATE TABLE imagem (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  arquivo TEXT NOT NULL, descricao TEXT NOT NULL DEFAULT '',
  lugar TEXT NOT NULL CHECK (lugar IN ('enunciado', 'alternativa', 'texto', 'anotacao')),
  questao INTEGER REFERENCES questao (codigo) ON DELETE CASCADE,
  texto INTEGER REFERENCES texto_associado (id) ON DELETE CASCADE,
  letra TEXT, ordem INTEGER NOT NULL
);
CREATE INDEX imagem_questao ON imagem (questao) WHERE questao IS NOT NULL;
CREATE INDEX imagem_texto ON imagem (texto) WHERE texto IS NOT NULL;

-- A resposta é um fato: só o resultado é recalculado.
CREATE TABLE resposta (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  alternativa TEXT,
  resultado TEXT NOT NULL
    CHECK (resultado IN ('certa', 'errada', 'anulada', 'sem_gabarito', 'feita')),
  data TEXT NOT NULL, tempo INTEGER,
  origem TEXT NOT NULL CHECK (origem IN ('caderno', 'previa', 'revisao', 'simulado'))
);
CREATE INDEX resposta_questao ON resposta (questao);

CREATE TABLE anotacao (
  questao INTEGER PRIMARY KEY REFERENCES questao (codigo) ON DELETE CASCADE,
  texto TEXT NOT NULL, alterada_em TEXT NOT NULL
);
CREATE TABLE comentario (
  questao INTEGER PRIMARY KEY REFERENCES questao (codigo) ON DELETE CASCADE,
  texto TEXT NOT NULL, alterada_em TEXT NOT NULL
);

-- Importação pela metade (rascunho). Some depois de gravar.
CREATE TABLE importacao (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  caminho TEXT NOT NULL CHECK (caminho IN ('planilha', 'digitacao', 'propria')),
  dados TEXT NOT NULL,
  destino INTEGER REFERENCES prova (id) ON DELETE SET NULL,
  gabarito TEXT NOT NULL DEFAULT 'sem',
  original TEXT, erros TEXT NOT NULL DEFAULT '[]', desfazer TEXT,
  lida INTEGER NOT NULL DEFAULT 0,
  criada_em TEXT NOT NULL, alterada_em TEXT NOT NULL
);
CREATE TABLE importacao_texto (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  importacao INTEGER NOT NULL REFERENCES importacao (id) ON DELETE CASCADE,
  conteudo TEXT NOT NULL, imagens TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX importacao_texto_importacao ON importacao_texto (importacao);
CREATE TABLE importacao_questao (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  importacao INTEGER NOT NULL REFERENCES importacao (id) ON DELETE CASCADE,
  ordem INTEGER NOT NULL,
  dados TEXT NOT NULL,
  confirmada INTEGER NOT NULL DEFAULT 0,
  descartada INTEGER NOT NULL DEFAULT 0,
  repetida TEXT
);
CREATE INDEX importacao_questao_importacao ON importacao_questao (importacao, ordem);

CREATE TABLE preferencia (chave TEXT PRIMARY KEY, valor TEXT NOT NULL) WITHOUT ROWID;
"""

# Questões trazidas de fora sem conferência (o projeto anterior, ver PLANO-PROJETO-ANTERIOR.md).
# `externa` diz de onde vieram, para achar de novo; `conferida` = 0 avisa nas telas.
_FORMATO_2 = """
ALTER TABLE prova ADD COLUMN conferida INTEGER NOT NULL DEFAULT 1;
ALTER TABLE prova ADD COLUMN externa TEXT;
ALTER TABLE questao ADD COLUMN externa TEXT;
CREATE INDEX questao_externa ON questao (externa) WHERE externa IS NOT NULL;
"""

# Etapa 2: pastas, cadernos, favoritas e a nota da discursiva feita (D4).
# A resposta atual do caderno aponta para uma resposta do histórico; zerar só desfaz a ligação.
_FORMATO_3 = """
CREATE TABLE pasta (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL, chave TEXT NOT NULL,
  mae INTEGER REFERENCES pasta (id) ON DELETE CASCADE,
  inicial INTEGER NOT NULL DEFAULT 0,
  criada_em TEXT NOT NULL
);
CREATE UNIQUE INDEX pasta_irmas ON pasta (COALESCE(mae, 0), chave);

CREATE TABLE caderno (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL,
  pasta INTEGER REFERENCES pasta (id) ON DELETE SET NULL,
  organizacao TEXT NOT NULL DEFAULT 'materia',
  ordem_topico TEXT NOT NULL DEFAULT 'data' CHECK (ordem_topico IN ('data', 'dificuldade')),
  posicao INTEGER NOT NULL DEFAULT 0,
  tempo INTEGER NOT NULL DEFAULT 0,
  origem TEXT NOT NULL DEFAULT '[]',
  atalho INTEGER NOT NULL DEFAULT 0,
  criado_em TEXT NOT NULL, aberto_em TEXT, excluido_em TEXT
);
CREATE INDEX caderno_pasta ON caderno (pasta);

CREATE TABLE caderno_item (
  caderno INTEGER NOT NULL REFERENCES caderno (id) ON DELETE CASCADE,
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  ordem INTEGER NOT NULL,
  marcada TEXT,
  resposta INTEGER REFERENCES resposta (id) ON DELETE SET NULL,
  PRIMARY KEY (caderno, questao)
) WITHOUT ROWID;
CREATE INDEX caderno_item_ordem ON caderno_item (caderno, ordem);
CREATE INDEX caderno_item_questao ON caderno_item (questao);
CREATE INDEX caderno_item_resposta ON caderno_item (resposta) WHERE resposta IS NOT NULL;

CREATE TABLE grupo (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL, chave TEXT NOT NULL,
  criado_em TEXT NOT NULL, excluido_em TEXT
);
-- grupo_excluido: o grupo de onde a favorita saiu quando ele foi para a lixeira (D30).
CREATE TABLE favorita (
  questao INTEGER PRIMARY KEY REFERENCES questao (codigo) ON DELETE CASCADE,
  grupo INTEGER REFERENCES grupo (id) ON DELETE SET NULL,
  grupo_excluido INTEGER REFERENCES grupo (id) ON DELETE SET NULL,
  criada_em TEXT NOT NULL
);
CREATE INDEX favorita_grupo ON favorita (grupo);

ALTER TABLE resposta ADD COLUMN nota INTEGER CHECK (nota BETWEEN 0 AND 10);

INSERT INTO pasta (nome, chave, inicial, criada_em)
  VALUES ('Meus cadernos', 'meus cadernos', 1, strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'));
"""



def _formato_4(con):
    """Etapa 3: importação de PDF. O caminho "pdf" entra na lista do rascunho (a tabela é refeita, porque
    o SQLite não muda uma regra CHECK), o rascunho guarda os arquivos escolhidos e cada questão lida
    guarda de onde veio na página e os avisos da leitura."""
    executar_varios(
        con,
        """
CREATE TABLE importacao_nova (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  caminho TEXT NOT NULL CHECK (caminho IN ('planilha', 'digitacao', 'propria', 'pdf')),
  dados TEXT NOT NULL,
  destino INTEGER REFERENCES prova (id) ON DELETE SET NULL,
  gabarito TEXT NOT NULL DEFAULT 'sem',
  original TEXT, erros TEXT NOT NULL DEFAULT '[]', desfazer TEXT,
  lida INTEGER NOT NULL DEFAULT 0,
  criada_em TEXT NOT NULL, alterada_em TEXT NOT NULL,
  arquivos TEXT NOT NULL DEFAULT '[]'
);
INSERT INTO importacao_nova (id, caminho, dados, destino, gabarito, original, erros, desfazer, lida, criada_em, alterada_em)
  SELECT id, caminho, dados, destino, gabarito, original, erros, desfazer, lida, criada_em, alterada_em FROM importacao;
DROP TABLE importacao;
ALTER TABLE importacao_nova RENAME TO importacao;
ALTER TABLE importacao_questao ADD COLUMN origem TEXT NOT NULL DEFAULT '[]';
ALTER TABLE importacao_questao ADD COLUMN avisos TEXT NOT NULL DEFAULT '[]';
ALTER TABLE importacao_texto ADD COLUMN origem TEXT NOT NULL DEFAULT '[]';
""",
    )


_formato_4.sem_chaves = True

# Etapa 4: filtros salvos e o índice de palavras do enunciado e das alternativas, para a busca e o
# filtro. O índice guarda só as palavras (sem acento), não o texto, e os gatilhos o mantêm em dia com
# qualquer mudança na questão ou nas alternativas. Ver busca.py.
_REINDEXAR = """
  DELETE FROM questao_busca WHERE rowid = {q};
  INSERT INTO questao_busca (rowid, texto)
    SELECT codigo, enunciado || ' ' || COALESCE((SELECT group_concat(texto, ' ') FROM alternativa WHERE questao = codigo), '')
    FROM questao WHERE codigo = {q};"""
_FORMATO_5 = f"""
CREATE TABLE filtro_salvo (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL, chave TEXT NOT NULL,
  criterios TEXT NOT NULL,
  criado_em TEXT NOT NULL, alterado_em TEXT NOT NULL
);
CREATE VIRTUAL TABLE questao_busca USING fts5 (
  texto, content='', contentless_delete=1, tokenize='unicode61 remove_diacritics 2'
);
INSERT INTO questao_busca (rowid, texto)
  SELECT q.codigo, q.enunciado || ' ' || COALESCE(a.textos, '')
  FROM questao q LEFT JOIN (SELECT questao, group_concat(texto, ' ') AS textos FROM alternativa GROUP BY questao) a
    ON a.questao = q.codigo;
CREATE TRIGGER questao_busca_nova AFTER INSERT ON questao BEGIN{_REINDEXAR.format(q="new.codigo")}
END;
CREATE TRIGGER questao_busca_mudou AFTER UPDATE OF enunciado ON questao BEGIN{_REINDEXAR.format(q="new.codigo")}
END;
CREATE TRIGGER questao_busca_saiu AFTER DELETE ON questao BEGIN
  DELETE FROM questao_busca WHERE rowid = old.codigo;
END;
CREATE TRIGGER questao_busca_alternativa_nova AFTER INSERT ON alternativa BEGIN{_REINDEXAR.format(q="new.questao")}
END;
CREATE TRIGGER questao_busca_alternativa_mudou AFTER UPDATE ON alternativa BEGIN{_REINDEXAR.format(q="new.questao")}
END;
CREATE TRIGGER questao_busca_alternativa_saiu AFTER DELETE ON alternativa BEGIN{_REINDEXAR.format(q="old.questao")}
END;
-- Só as colunas pequenas que o filtro olha: contar não precisa ler o texto das questões.
CREATE INDEX questao_filtro ON questao (oculta, tipo, situacao, desatualizada, origem, dificuldade, resposta, no, prova_ref);
ANALYZE;
"""

# Etapa 5: estatísticas, painel e revisão. A resposta lembra o caderno em que foi dada (para filtrar
# por pasta, D24, mesmo depois de zerar); as da prévia e da revisão ficam sem caderno ("fora de
# cadernos"). Nenhum total é guardado: as contas saem das respostas, na hora (regra 7 do domínio).
_FORMATO_6 = """
ALTER TABLE resposta ADD COLUMN caderno INTEGER REFERENCES caderno (id) ON DELETE SET NULL;
UPDATE resposta SET caderno = (SELECT min(ci.caderno) FROM caderno_item ci WHERE ci.resposta = resposta.id)
  WHERE origem = 'caderno';
CREATE INDEX resposta_data ON resposta (data);
CREATE INDEX resposta_caderno ON resposta (caderno) WHERE caderno IS NOT NULL;
-- Peso (D23) e visibilidade de cada matéria nas estatísticas. Sem linha: peso 1, visível.
CREATE TABLE materia_estatistica (
  no INTEGER PRIMARY KEY REFERENCES no (id) ON DELETE CASCADE,
  peso INTEGER NOT NULL DEFAULT 1 CHECK (peso BETWEEN 0 AND 10),
  oculta INTEGER NOT NULL DEFAULT 0 CHECK (oculta IN (0, 1))
);
-- A meta vale a partir do dia em que foi escolhida: mudar não mexe nos dias passados (D28).
CREATE TABLE meta_diaria (
  desde TEXT PRIMARY KEY, valor INTEGER NOT NULL CHECK (valor BETWEEN 1 AND 200)
) WITHOUT ROWID;
-- Uma sessão de revisão por vez: a lista fica fixa no começo (revisao-unica.md).
CREATE TABLE sessao_revisao (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  questoes TEXT NOT NULL,
  pendentes TEXT NOT NULL DEFAULT '[]',
  posicao INTEGER NOT NULL DEFAULT 0,
  respostas TEXT NOT NULL DEFAULT '{}',
  terminada INTEGER NOT NULL DEFAULT 0,
  criada_em TEXT NOT NULL
);
"""

# Etapa 6: simulado com tempo (paginas/simulado-com-tempo.md). A lista de questões fica fixa na criação.
# As marcas da tentativa não são respostas: só viram respostas na entrega (origem "simulado", fora de
# cadernos), e as em branco não viram nada.
_FORMATO_7 = """
CREATE TABLE simulado (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL,
  origem TEXT NOT NULL,
  tempo INTEGER NOT NULL CHECK (tempo BETWEEN 60 AND 36000),
  pontuacao TEXT NOT NULL DEFAULT 'normal' CHECK (pontuacao IN ('normal', 'liquida')),
  anuladas_pontuam INTEGER NOT NULL DEFAULT 1 CHECK (anuladas_pontuam IN (0, 1)),
  pausa INTEGER NOT NULL DEFAULT 0 CHECK (pausa IN (0, 1)),
  fora TEXT NOT NULL DEFAULT '{}',
  criado_em TEXT NOT NULL
);
CREATE TABLE simulado_parte (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  simulado INTEGER NOT NULL REFERENCES simulado (id) ON DELETE CASCADE,
  ordem INTEGER NOT NULL,
  nome TEXT NOT NULL,
  valor REAL NOT NULL DEFAULT 1 CHECK (valor > 0 AND valor <= 100),
  minimo REAL CHECK (minimo IS NULL OR minimo BETWEEN 0 AND 100)
);
CREATE TABLE simulado_questao (
  simulado INTEGER NOT NULL REFERENCES simulado (id) ON DELETE CASCADE,
  posicao INTEGER NOT NULL,
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  parte INTEGER NOT NULL REFERENCES simulado_parte (id) ON DELETE CASCADE,
  PRIMARY KEY (simulado, posicao)
) WITHOUT ROWID;
CREATE INDEX simulado_questao_questao ON simulado_questao (questao);
-- O tempo restante vale no último sinal da tela; sinal_em é o relógio do programa nesse sinal.
CREATE TABLE tentativa (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  simulado INTEGER NOT NULL REFERENCES simulado (id) ON DELETE CASCADE,
  numero INTEGER NOT NULL,
  comecada_em TEXT NOT NULL,
  restante REAL NOT NULL,
  sinal_em REAL,
  correndo INTEGER NOT NULL DEFAULT 0 CHECK (correndo IN (0, 1)),
  pausada INTEGER NOT NULL DEFAULT 0 CHECK (pausada IN (0, 1)),
  interrompida INTEGER NOT NULL DEFAULT 0,
  posicao INTEGER NOT NULL DEFAULT 0,
  avisos TEXT NOT NULL DEFAULT '[]',
  entregue_em TEXT,
  automatica INTEGER NOT NULL DEFAULT 0 CHECK (automatica IN (0, 1)),
  nota_da_entrega REAL,
  UNIQUE (simulado, numero)
);
CREATE TABLE tentativa_marca (
  tentativa INTEGER NOT NULL REFERENCES tentativa (id) ON DELETE CASCADE,
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  alternativa TEXT,
  rever INTEGER NOT NULL DEFAULT 0 CHECK (rever IN (0, 1)),
  tempo REAL NOT NULL DEFAULT 0,
  resposta INTEGER REFERENCES resposta (id) ON DELETE SET NULL,
  PRIMARY KEY (tentativa, questao)
) WITHOUT ROWID;
"""

# Etapa 7: aparelhos autorizados pela rede de casa e a chave que impede a resposta enviada de novo
# (o celular guarda a resposta sem conexão e reenvia; a chave faz ela entrar uma vez só).
_FORMATO_8 = """
ALTER TABLE resposta ADD COLUMN chave TEXT;
CREATE UNIQUE INDEX resposta_chave ON resposta (chave) WHERE chave IS NOT NULL;
CREATE TABLE aparelho (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nome TEXT NOT NULL,
  ficha TEXT NOT NULL UNIQUE,
  autorizado_em TEXT NOT NULL,
  visto_em TEXT
);
"""

# Etapa 8: peças de prova. A parte que veio de outra prova (um bloco comum, como "Conhecimentos básicos")
# guarda de qual prova veio, para separar depois. Sem chave estrangeira: apagar a prova de vez limpa a marca.
# O nome da prova perde o fim que repetia a parte ("… – Conhecimentos específicos"); o antigo fica guardado
# para voltar ao separar.
_FORMATO_9 = """
ALTER TABLE parte ADD COLUMN peca INTEGER;
CREATE INDEX parte_peca ON parte (peca) WHERE peca IS NOT NULL;
ALTER TABLE prova ADD COLUMN nome_antes_de_juntar TEXT;
"""

# Classificar todas (pedido do usuário em 23/12/2026): a matéria escolhida pelo programa e a chance de ela
# estar certa. Vale enquanto a questão continua no nó do palpite e ninguém conferiu.
_FORMATO_10 = """
CREATE TABLE palpite (
  questao INTEGER PRIMARY KEY REFERENCES questao (codigo) ON DELETE CASCADE,
  no INTEGER NOT NULL REFERENCES no (id) ON DELETE CASCADE,
  chance REAL NOT NULL,
  assunto REAL,
  conferido INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX palpite_chance ON palpite (chance);
CREATE INDEX palpite_no ON palpite (no);
"""

# Revisão espaçada (pedido do usuário em 25/12/2026). `cartao`: a questão que está na revisão, com a memória
# dela (memoria.py) em JSON e, à parte, o que a fila consulta. `dia`: o dia de estudo em que ela volta.
# `estreia`: o dia da primeira resposta depois de entrar; vazio, ela é "nova". `cartao_resposta`: cada
# resposta que contou, com a memória de antes, para trocar a nota ou refazer as contas.
_FORMATO_11 = """
CREATE TABLE cartao (
  questao INTEGER PRIMARY KEY REFERENCES questao (codigo) ON DELETE CASCADE,
  memoria TEXT,
  situacao TEXT CHECK (situacao IN ('aprendendo', 'revisao', 'reaprendendo')),
  vence TEXT, dia TEXT,
  origem TEXT NOT NULL CHECK (origem IN ('erro', 'resposta', 'escolha')),
  entrou_em TEXT NOT NULL,
  estreia TEXT,
  suspensa INTEGER NOT NULL DEFAULT 0 CHECK (suspensa IN (0, 1)),
  adiada TEXT,
  nao_fixa INTEGER NOT NULL DEFAULT 0 CHECK (nao_fixa IN (0, 1))
);
CREATE INDEX cartao_dia ON cartao (dia);
CREATE TABLE cartao_resposta (
  resposta INTEGER PRIMARY KEY REFERENCES resposta (id) ON DELETE CASCADE,
  questao INTEGER NOT NULL REFERENCES cartao (questao) ON DELETE CASCADE,
  dia TEXT NOT NULL,
  antes TEXT, situacao TEXT,
  estreou INTEGER NOT NULL DEFAULT 0 CHECK (estreou IN (0, 1)),
  nota INTEGER NOT NULL CHECK (nota BETWEEN 1 AND 4),
  escolhida INTEGER NOT NULL DEFAULT 0 CHECK (escolhida IN (0, 1)),
  chance REAL, prazo INTEGER NOT NULL
);
CREATE INDEX cartao_resposta_questao ON cartao_resposta (questao);
CREATE INDEX cartao_resposta_dia ON cartao_resposta (dia);
"""

# Reportes (pedido do usuário em 28/12/2026): a questão que parece errada, com o motivo, até alguém corrigir.
# Um reporte aberto por questão; os resolvidos ficam, com o que foi feito.
_FORMATO_12 = """
CREATE TABLE reporte (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE,
  motivos TEXT NOT NULL,
  texto TEXT NOT NULL DEFAULT '',
  criado_em TEXT NOT NULL,
  resolvido_em TEXT,
  solucao TEXT
);
CREATE INDEX reporte_questao ON reporte (questao);
CREATE UNIQUE INDEX reporte_aberto ON reporte (questao) WHERE resolvido_em IS NULL;
-- O raio-X conta centenas de milhares de questões: com este índice, não precisa ler o texto de cada uma.
CREATE INDEX IF NOT EXISTS questao_raio_x ON questao (codigo, oculta, tipo, no);
"""

# Número do formato -> o que fazer para chegar nele a partir do anterior.
CONVERSOES = {1: _FORMATO_1, 2: _FORMATO_2, 3: _FORMATO_3, 4: _formato_4, 5: _FORMATO_5, 6: _FORMATO_6, 7: _FORMATO_7,
              8: _FORMATO_8, 9: _FORMATO_9, 10: _FORMATO_10, 11: _FORMATO_11, 12: _FORMATO_12}
COPIAS_ANTES_DE_CONVERTER = 2  # quantas cópias "antes do formato N" ficam guardadas


def formato_atual():
    return max(CONVERSOES)


def pasta_padrao():
    """Pasta dos dados do usuário. Os testes e a demonstração usam outra."""
    escolhida = os.environ.get("PLATAFORMA_ESTUDO_DADOS")
    if escolhida:
        return Path(escolhida)
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / IDENTIFICADOR


def conectar(arquivo):
    con = sqlite3.connect(str(arquivo), isolation_level=None, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    # FULL: faltar luz perde no máximo a última ação.
    con.execute("PRAGMA synchronous = FULL")
    con.execute("PRAGMA cache_size = -16000")
    return con


def abrir(pasta):
    return conectar(Path(pasta) / NOME_DO_BANCO)


def formato_do_banco(con):
    return con.execute("PRAGMA user_version").fetchone()[0]


def converter(con):
    """Leva os dados ao formato atual. Cada passo é gravado por inteiro ou não é."""
    atual = formato_do_banco(con)
    if atual > formato_atual():
        raise ErroDeUso(
            "Estes dados foram gravados por uma versão mais nova do programa.",
            preservado="Os dados continuam como estavam.",
            fazer="Abra com a versão mais nova do programa.",
            codigo="formato_novo",
        )
    for passo in range(atual + 1, formato_atual() + 1):
        conversao = CONVERSOES[passo]
        # Refazer uma tabela pede as chaves desligadas (senão apagar a velha apaga o que depende dela).
        # Elas só desligam fora da gravação, e antes de gravar se confere que nada ficou sem dono.
        sem_chaves = getattr(conversao, "sem_chaves", False)
        if sem_chaves:
            con.execute("PRAGMA foreign_keys = OFF")
        try:
            with gravacao(con):
                if callable(conversao):
                    conversao(con)
                else:
                    executar_varios(con, conversao)
                if sem_chaves and con.execute("PRAGMA foreign_key_check").fetchone():
                    raise ErroDeUso("A conversão dos dados deixou ligações quebradas.", codigo="conversao")
                con.execute(f"PRAGMA user_version = {passo}")
        finally:
            if sem_chaves:
                con.execute("PRAGMA foreign_keys = ON")


def executar_varios(con, roteiro):
    """Como executescript, mas sem encerrar a gravação em andamento."""
    comando = ""
    for linha in roteiro.splitlines(keepends=True):
        comando += linha
        if sqlite3.complete_statement(comando):
            con.execute(comando)
            comando = ""


def preparar(pasta):
    """Cria a pasta e os dados no primeiro uso, e converte os de versões antigas."""
    pasta = Path(pasta)
    for sub in ("", "arquivos", "temporario", "antes-de-restaurar"):
        (pasta / sub).mkdir(parents=True, exist_ok=True)
    pasta.chmod(0o700)
    con = abrir(pasta)
    try:
        con.execute("PRAGMA journal_mode = WAL")
        copiar_antes_de_converter(con, pasta)
        converter(con)
        con.execute("PRAGMA optimize")  # refaz as estatísticas do filtro quando os dados mudaram muito
    finally:
        con.close()
    return pasta


def copiar_antes_de_converter(con, pasta):
    """Dados de uma versão anterior: guarda uma cópia inteira antes de converter, em antes-de-restaurar.
    Ficam só as COPIAS_ANTES_DE_CONVERTER mais novas. Dados novos (formato 0) não precisam."""
    formato = formato_do_banco(con)
    if formato == 0 or formato >= formato_atual():
        return None
    guardar = Path(pasta) / "antes-de-restaurar"
    destino = guardar / f"antes-do-formato-{formato_atual()}-{agora():%Y-%m-%d-%H%M%S}.sqlite"
    copia = sqlite3.connect(str(destino))
    try:
        con.backup(copia)
    finally:
        copia.close()
    antigas = sorted(guardar.glob("antes-do-formato-*.sqlite"), key=lambda a: a.stat().st_mtime, reverse=True)
    for velha in antigas[COPIAS_ANTES_DE_CONVERTER:]:
        velha.unlink(missing_ok=True)
    return destino


def preparar_ou_recomecar(pasta):
    """Como preparar. Se os dados estiverem danificados, guarda o arquivo à parte e começa vazio,
    para o usuário poder restaurar uma cópia. Devolve a pasta e onde ficou o arquivo danificado."""
    try:
        return preparar(pasta), None
    except sqlite3.DatabaseError as erro:
        if erro.sqlite_errorcode & 0xFF not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            raise
    banco = Path(pasta) / NOME_DO_BANCO
    guardado = Path(pasta) / "antes-de-restaurar" / f"dados-com-defeito-{agora():%Y-%m-%d-%H%M%S}.sqlite"
    for fim in ("-wal", "-shm", ""):
        if Path(f"{banco}{fim}").exists():
            os.replace(f"{banco}{fim}", f"{guardado}{fim}")
    return preparar(pasta), guardado


@contextmanager
def gravacao(con):
    """Tudo ou nada: se algo falhar no meio, nada fica gravado."""
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def em_lotes(itens, tamanho=900):
    itens = list(itens)
    for inicio in range(0, len(itens), tamanho):
        yield itens[inicio : inicio + tamanho]


def marcas(itens):
    return ",".join("?" * len(itens))
