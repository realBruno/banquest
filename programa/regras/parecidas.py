"""A prova que parece já existir: a maior parte das questões de um rascunho já está numa prova do banco.

Fora da especificação: pedido do usuário em 22/12/2026, depois da etapa 8 ("as provas a serem adicionadas
passassem por um check de duplicatas").

Cada questão é procurada em duas etapas:
1. pelo texto igual (a mesma marca que a conferência usa para propor reaproveitar);
2. sem texto igual, pelas palavras mais raras dela no índice da busca. A candidata vale quando quase
   todas as palavras do texto menor estão no maior, os dois têm tamanho parecido e os números são os
   mesmos. Assim, um hífen no
   fim da linha, aspas diferentes ou o título da matéria grudado no começo não escondem a questão
   repetida.
"""

import re
import unicodedata
from collections import Counter

from programa.regras import questoes

# Parte das questões que precisa já existir numa mesma prova para o aviso aparecer.
PARTE_MINIMA = 0.5
MINIMO_DE_QUESTOES = 3
# Parecida: das palavras do texto menor, quantas estão também no maior; e o menor tem pelo menos esta
# parte do tamanho do maior.
SEMELHANCA = 0.9
TAMANHO_PARECIDO = 0.7
_PALAVRAS_RARAS = 6


def palavras(texto):
    """As palavras como o índice da busca as guarda: sem acento, em minúsculas."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", sem_acento.casefold())


def _texto_da_questao(q):
    return " ".join([q["enunciado"] or "", *(a["texto"] or "" for a in questoes.alternativas_preenchidas(q))])


def parecidos(a, b):
    um, outro = set(palavras(a)), set(palavras(b))
    # Os números têm de ser os mesmos: a mesma conta com outros valores é outra questão.
    if {p for p in um if p.isdigit()} != {p for p in outro if p.isdigit()}:
        return False
    menor, maior = sorted((len(um), len(outro)))
    if not menor or menor < TAMANHO_PARECIDO * maior:
        return False
    return len(um & outro) >= SEMELHANCA * menor


class Procura:
    """Procura questões do banco iguais ou quase iguais. Uma por conexão: guarda a contagem das palavras."""

    def __init__(self, con):
        self.con = con
        # A tabela de contagem é temporária: some quando a conexão fecha e não muda os dados.
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.busca_palavras USING fts5vocab(main, questao_busca, row)")
        self._frequencia = {}

    def _frequencias(self, lista):
        faltam = [p for p in set(lista) if p not in self._frequencia]
        for k in range(0, len(faltam), 500):
            parte = faltam[k : k + 500]
            achadas = dict(
                self.con.execute(
                    f"SELECT term, doc FROM temp.busca_palavras WHERE term IN ({','.join('?' * len(parte))})", parte
                ).fetchall()
            )
            for p in parte:
                self._frequencia[p] = achadas.get(p, 0)
        return {p: self._frequencia[p] for p in lista}

    def _texto_no_banco(self, codigo):
        linha = self.con.execute("SELECT enunciado FROM questao WHERE codigo = ?", (codigo,)).fetchone()
        alternativas = [r[0] for r in self.con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
        return " ".join([linha[0] if linha else "", *alternativas])

    def achar(self, q):
        """Códigos das questões do banco iguais a `q`; sem igual, as quase iguais."""
        iguais = [r[0] for r in self.con.execute("SELECT codigo FROM questao WHERE impressao = ?", (questoes.impressao_de(q),))]
        if iguais:
            return iguais
        texto = _texto_da_questao(q)
        # Palavras de 4 letras ou mais, e números de 2 algarismos ou mais (um número raro acha a questão certa
        # entre outras de texto igual, como as de conta).
        lista = [p for p in dict.fromkeys(palavras(texto)) if len(p) >= 4 or (p.isdigit() and len(p) >= 2)]
        if len([p for p in lista if not p.isdigit()]) < 4:
            return []  # curta demais para comparar com segurança
        frequencia = self._frequencias(lista)
        # As palavras mais raras têm poucas questões cada uma: a consulta é rápida. Basta uma delas: uma
        # palavra estragada no PDF não faz perder a questão. As melhores candidatas vêm primeiro.
        raras = sorted((p for p in lista if frequencia[p]), key=lambda p: frequencia[p])[:_PALAVRAS_RARAS]
        if not raras:
            return []
        consulta = " OR ".join(f'"{p}"' for p in raras)
        candidatas = [
            r[0] for r in self.con.execute("SELECT rowid FROM questao_busca WHERE questao_busca MATCH ? ORDER BY rank LIMIT 10", (consulta,))
        ]
        return [c for c in candidatas if parecidos(texto, self._texto_no_banco(c))]


def prova_parecida(con, itens, ignorar=(), procura=None):
    """A prova do banco (fora da lixeira) que já tem a maior parte destas questões, ou None.

    Devolve o número da prova, o nome, quantas questões batem, o total e quais itens batem.
    `procura`: uma Procura já aberta, para muitas provas seguidas (ela guarda a contagem das palavras)."""
    itens = [i for i in itens if i["enunciado"] or questoes.alternativas_preenchidas(i)]
    if len(itens) < MINIMO_DE_QUESTOES:
        return None
    procura = procura or Procura(con)
    por_prova, itens_da_prova = Counter(), {}
    for i in itens:
        codigos = procura.achar(i)
        if not codigos:
            continue
        marcas = ",".join("?" * len(codigos))
        provas = {
            r[0]
            for r in con.execute(
                f"SELECT qp.prova FROM questao_prova qp JOIN prova p ON p.id = qp.prova"
                f" WHERE qp.questao IN ({marcas}) AND p.excluida_em IS NULL",
                codigos,
            )
        } - set(ignorar)
        for p in provas:
            por_prova[p] += 1
            itens_da_prova.setdefault(p, []).append(i["id"])
    if not por_prova:
        return None
    prova, iguais = max(por_prova.items(), key=lambda par: (par[1], -par[0]))
    if iguais < MINIMO_DE_QUESTOES or iguais <= PARTE_MINIMA * len(itens):
        return None
    nome = con.execute("SELECT nome FROM prova WHERE id = ?", (prova,)).fetchone()[0]
    return {"prova": prova, "nome": nome, "iguais": iguais, "total": len(itens), "itens": itens_da_prova[prova]}


def itens_na_prova(con, itens, prova):
    """Os itens que a prova já tem, pelo texto igual ou quase igual."""
    da_prova = {r[0] for r in con.execute("SELECT questao FROM questao_prova WHERE prova = ?", (prova,))}
    procura = Procura(con)
    return [i["id"] for i in itens if (i["enunciado"] or questoes.alternativas_preenchidas(i)) and da_prova.intersection(procura.achar(i))]
