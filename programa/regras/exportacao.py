"""Exporta para uma planilha .xlsx: uma linha por questão e uma linha por resposta.

PROVISORIO: ver DUVIDAS #15 (só .xlsx, com as duas abas).
"""

import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ERROR_CODES, ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from programa.regras import arvore
from programa.regras.banco import marcas
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS, TIPOS
from programa.regras.texto import sem_marcas

LIMITE_DA_CELULA = 32767
CORTADO = " [texto cortado: passa do limite da planilha]"
LINHAS_POR_ABA = 1_048_576
POR_VEZ = 500

QUESTOES = [
    ("Código", 9), ("Prova", 30), ("Órgão", 26), ("Cargo", 26), ("Banca", 16), ("Ano", 7), ("Parte", 20), ("Número", 9),
    ("Outras provas", 24), ("Tipo", 16), ("Texto associado", 40), ("Enunciado", 60), *((letra, 24) for letra in LETRAS),
    ("Resposta certa", 14), ("Situação", 11), ("Desatualizada", 13), ("Matéria", 24), ("Assunto", 32), ("Imagens", 9),
    ("Anotação", 32), ("Comentário", 32), ("Origem", 10), ("Na lixeira", 10),
]
RESPOSTAS = [
    ("Data", 17), ("Código da questão", 17), ("Resposta dada", 14), ("Resposta certa", 14), ("Resultado", 14),
    ("Tempo em segundos", 18), ("Feita em", 12), ("Matéria", 24), ("Assunto", 32), ("Prova", 30), ("Número", 9),
]
RESULTADOS = {"certa": "Certa", "errada": "Errada", "anulada": "Anulada", "sem_gabarito": "Sem gabarito", "feita": "Feita"}
ONDE = {"caderno": "Caderno", "previa": "Prévia", "revisao": "Revisão", "simulado": "Simulado"}


class _Aba:
    """Folha que continua em outra quando passa do limite de linhas do formato."""

    def __init__(self, pasta, nome, colunas):
        self.pasta, self.nome, self.colunas = pasta, nome, colunas
        self.quantas = 0
        self._nova()

    def _nova(self):
        self.quantas += 1
        self.folha = self.pasta.create_sheet(self.nome if self.quantas == 1 else f"{self.nome} {self.quantas}")
        self.folha.freeze_panes = "A2"
        for n, (_, largura) in enumerate(self.colunas):
            letra = chr(65 + n) if n < 26 else "A" + chr(39 + n)
            self.folha.column_dimensions[letra].width = largura
        titulos = []
        for titulo, _ in self.colunas:
            celula = WriteOnlyCell(self.folha, titulo)
            celula.font = Font(bold=True)
            titulos.append(celula)
        self.folha.append(titulos)
        self.linhas = 1

    def por(self, valores):
        if self.linhas >= LINHAS_POR_ABA:
            self._nova()
        self.folha.append([self._celula(v) for v in valores])
        self.linhas += 1

    def _celula(self, valor):
        if isinstance(valor, datetime):
            celula = WriteOnlyCell(self.folha, valor)
            celula.number_format = "dd/mm/yyyy hh:mm"
            return celula
        if not isinstance(valor, str):
            return valor
        valor = ILLEGAL_CHARACTERS_RE.sub("", valor)
        if len(valor) > LIMITE_DA_CELULA:
            valor = valor[: LIMITE_DA_CELULA - len(CORTADO)] + CORTADO
        if valor.startswith("=") or valor in ERROR_CODES:
            # Continua sendo texto, e não uma conta.
            celula = WriteOnlyCell(self.folha, valor)
            celula.data_type = "s"
            return celula
        return valor or None


def por_extenso(tipo, resposta, situacao="valida"):
    if situacao == "anulada":
        return "Anulada"
    if not resposta:
        return ""
    return {"C": "Certo", "E": "Errado"}[resposta] if tipo == "certo_errado" else resposta


def _caminhos(con):
    """Nó -> (matéria, assunto com os níveis de dentro)."""
    nos = {n["id"]: n for n in arvore.ler(con)}
    prontos = {None: ("", "")}
    for codigo in nos:
        nomes, n = [], codigo
        while n is not None:
            nomes.insert(0, nos[n]["nome"])
            n = nos[n]["pai"]
        prontos[codigo] = (nomes[0], " > ".join(nomes[1:]))
    return prontos


def exportar(con, destino, avisar, questoes=True, respostas=True):
    if not questoes and not respostas:
        raise ErroDeUso("Nada foi escolhido para exportar.", fazer="Marque questões, respostas ou as duas.")
    pasta = Workbook(write_only=True)
    con.execute("BEGIN")  # tudo do mesmo instante, mesmo que alguém mude algo no meio
    try:
        caminhos = _caminhos(con)
        feitas = {
            "questoes": _questoes(con, _Aba(pasta, "Questões", QUESTOES), caminhos, lambda p: avisar(p * 0.6, "Escrevendo as questões")) if questoes else 0,
            "respostas": _respostas(con, _Aba(pasta, "Respostas", RESPOSTAS), caminhos, lambda p: avisar(0.6 + p * 0.25, "Escrevendo as respostas")) if respostas else 0,
        }
    finally:
        con.execute("ROLLBACK")
    avisar(0.87, "Fechando a planilha")
    pasta.save(destino)
    return feitas


def _questoes(con, aba, caminhos, avisar):
    total = con.execute("SELECT count(*) FROM questao").fetchone()[0]
    ultimo, feitas = 0, 0
    while lote := con.execute("SELECT * FROM questao WHERE codigo > ? ORDER BY codigo LIMIT ?", (ultimo, POR_VEZ)).fetchall():
        codigos = [q["codigo"] for q in lote]
        lista = marcas(codigos)
        alternativas, provas, imagens = {}, {}, {}
        for r in con.execute(f"SELECT * FROM alternativa WHERE questao IN ({lista})", codigos):
            alternativas.setdefault(r["questao"], {})[r["letra"]] = sem_marcas(r["texto"])
        for r in con.execute(
            f"""SELECT qp.questao, qp.numero, p.nome, p.orgao, p.cargo, p.banca, p.ano, COALESCE(pa.nome, '') AS parte
                FROM questao_prova qp JOIN prova p ON p.id = qp.prova LEFT JOIN parte pa ON pa.id = qp.parte
                WHERE qp.questao IN ({lista}) ORDER BY p.excluida_em IS NOT NULL, qp.prova""",
            codigos,
        ):
            provas.setdefault(r["questao"], []).append(r)
        for questao, quantas in con.execute(
            f"SELECT questao, count(*) FROM imagem WHERE questao IN ({lista}) GROUP BY questao", codigos
        ):
            imagens[questao] = quantas
        textos = sorted({q["texto"] for q in lote if q["texto"]})
        associados = dict(
            con.execute(f"SELECT id, conteudo FROM texto_associado WHERE id IN ({marcas(textos)})", textos).fetchall()
        )
        notas = {
            tabela: dict(con.execute(f"SELECT questao, texto FROM {tabela} WHERE questao IN ({lista})", codigos).fetchall())
            for tabela in ("anotacao", "comentario")
        }
        for q in lote:
            codigo = q["codigo"]
            onde = provas.get(codigo, [])
            p = onde[0] if onde else None
            aba.por([
                codigo,
                *([p["nome"], p["orgao"], p["cargo"], p["banca"], p["ano"], p["parte"], p["numero"]] if p else [None] * 7),
                "; ".join(f"{o['nome']} (questão {o['numero']})" for o in onde[1:]),
                TIPOS[q["tipo"]],
                sem_marcas(associados.get(q["texto"], "")),
                sem_marcas(q["enunciado"]),
                *(alternativas.get(codigo, {}).get(letra) for letra in LETRAS),
                por_extenso(q["tipo"], q["resposta"]),
                "Anulada" if q["situacao"] == "anulada" else "Válida",
                "Sim" if q["desatualizada"] else "Não",
                *caminhos[q["no"]],
                imagens.get(codigo, 0),
                notas["anotacao"].get(codigo), notas["comentario"].get(codigo),
                "Própria" if q["origem"] == "propria" else "Prova",
                "Sim" if q["oculta"] else "Não",
            ])
        feitas += len(lote)
        ultimo = codigos[-1]
        avisar(feitas / total)
    return feitas


def _respostas(con, aba, caminhos, avisar):
    total = con.execute("SELECT count(*) FROM resposta").fetchone()[0]
    feitas = 0
    for r in con.execute(
        """SELECT r.*, q.tipo, q.resposta AS certa, q.situacao, q.no, p.nome AS prova,
                  (SELECT numero FROM questao_prova WHERE prova = q.prova_ref AND questao = q.codigo) AS numero
           FROM resposta r JOIN questao q ON q.codigo = r.questao LEFT JOIN prova p ON p.id = q.prova_ref ORDER BY r.id"""
    ):
        aba.por([
            datetime.fromisoformat(r["data"]).replace(tzinfo=None),
            r["questao"],
            por_extenso(r["tipo"], r["alternativa"]),
            por_extenso(r["tipo"], r["certa"], r["situacao"]),
            RESULTADOS[r["resultado"]],
            r["tempo"],
            ONDE[r["origem"]],
            *caminhos[r["no"]],
            r["prova"],
            r["numero"],
        ])
        feitas += 1
        if feitas % 1000 == 0:
            avisar(feitas / total)
    return feitas


def nome_do_arquivo(momento):
    return re.sub(r"\s", "-", f"questoes-e-respostas-{momento:%Y-%m-%d}.xlsx")
