"""Matéria e assunto sugeridos automaticamente, aprendidos com as questões já classificadas.

É um classificador de palavras (Bayes ingênuo), feito só com Python. Cada questão nova recebe a
matéria mais provável e, dentro dela, o assunto mais provável, cada um com a sua confiança (de 0 a 1).
O título da seção da prova ("Língua Portuguesa", "Noções de Informática") reforça a matéria cujo nome
está nele.

Quem usa decide o corte: abaixo da confiança mínima, a questão vai para a fila de classificação.
"""

import math
import re
from collections import Counter, defaultdict

from programa.regras.texto import chave, sem_marcas

VAZIAS = set(
    """que por para com nao uma uns umas dos das nos nas pelo pela pelos pelas ser sao foi era sua seu suas seus
    ele ela eles elas isso esse essa este esta isto aquele aquela como mais mas tambem quando qual quais onde
    entre sobre sem sob apos ate desde cada todo toda todos todas outro outra outros outras mesmo mesma
    assinale alternativa alternativas opcao correta corretamente incorreta afirmativa afirmativas afirmar
    afirma seguir seguinte seguintes acima abaixo item itens questao caso tem ter sido estao esta estar
    deve devem pode podem podera""".split()
)
ALISAR = 0.1  # suavização: palavra nunca vista numa classe não zera a chance dela
REFORCO = math.log(30)  # peso do título da seção que nomeia a matéria
MINIMO_DE_EXEMPLOS = 20  # classe com menos exemplos que isso não é sugerida


def palavras(*textos):
    """Palavras que contam, sem repetição: minúsculas, sem acento, com 3 letras ou mais."""
    juntas = " ".join(sem_marcas(t or "") for t in textos)
    return {p for p in re.findall(r"[a-z][a-z0-9]{2,}", chave(juntas)) if p not in VAZIAS}


class Bayes:
    def __init__(self):
        self.exemplos = Counter()
        self.contagem = defaultdict(Counter)  # palavra -> classe -> em quantos exemplos aparece
        self.palavras_da_classe = Counter()
        self._pronto = None

    def aprender(self, classe, conjunto):
        self.exemplos[classe] += 1
        self.palavras_da_classe[classe] += len(conjunto)
        for p in conjunto:
            self.contagem[p][classe] += 1
        self._pronto = None

    def _preparar(self):
        classes = [c for c, n in self.exemplos.items() if n >= MINIMO_DE_EXEMPLOS]
        total = sum(self.exemplos[c] for c in classes)
        tamanho = len(self.contagem) or 1
        nunca = {c: math.log(ALISAR / (self.palavras_da_classe[c] + ALISAR * tamanho)) for c in classes}
        ganho = {}
        for p, por_classe in self.contagem.items():
            if sum(por_classe.values()) < 2:
                continue  # palavra vista uma vez só não ensina nada
            ganho[p] = {c: math.log((n + ALISAR) / (self.palavras_da_classe[c] + ALISAR * tamanho)) - nunca[c]
                        for c, n in por_classe.items() if c in nunca}  # fmt: skip
        base = {c: math.log(self.exemplos[c] / total) for c in classes}
        self._pronto = (base, nunca, ganho)

    def chances(self, conjunto, reforcar=()):
        """[(classe, chance)] da mais provável para a menos provável; as chances somam 1."""
        if self._pronto is None:
            self._preparar()
        base, nunca, ganho = self._pronto
        if not base:
            return []
        usadas = [ganho[p] for p in conjunto if p in ganho]
        notas = {c: base[c] + nunca[c] * len(usadas) for c in base}
        for por_classe in usadas:
            for c, g in por_classe.items():
                notas[c] += g
        for c in reforcar:
            if c in notas:
                notas[c] += REFORCO
        maior = max(notas.values())
        pesos = {c: math.exp(n - maior) for c, n in notas.items()}
        soma = sum(pesos.values())
        return sorted(((c, w / soma) for c, w in pesos.items()), key=lambda x: -x[1])


class Classificador:
    """Matéria (nó de cima da árvore) e assunto (nó filho), aprendidos com o banco."""

    def __init__(self):
        self.materias = Bayes()
        self.assuntos = defaultdict(Bayes)
        self.nome = {}
        self.pai = {}

    @classmethod
    def do_banco(cls, con, avisar=lambda parte, mensagem="": None):
        modelo = cls()
        for r in con.execute("SELECT id, pai, nome FROM no"):
            modelo.nome[r["id"]] = r["nome"]
            modelo.pai[r["id"]] = r["pai"]
        avisar(0, "Aprendendo com as questões já classificadas")
        consulta = """SELECT q.no, q.enunciado,
                             (SELECT group_concat(texto, ' ') FROM alternativa a WHERE a.questao = q.codigo) AS alternativas
                      FROM questao q WHERE q.no IS NOT NULL AND q.oculta = 0"""
        for n, r in enumerate(con.execute(consulta), 1):
            modelo.aprender(r["no"], palavras(r["enunciado"], r["alternativas"]))
            if n % 50000 == 0:
                avisar(0, f"Aprendendo: {n} questões")
        return modelo

    def aprender(self, no, conjunto):
        pai = self.pai.get(no)
        materia = no if pai is None else pai
        self.materias.aprender(materia, conjunto)
        if pai is not None:
            self.assuntos[materia].aprender(no, conjunto)

    def _reforcadas(self, secao):
        """Matérias cujo nome inteiro está no título da seção."""
        if not secao:
            return []
        titulo = palavras(secao)
        saida = []
        for no, pai in self.pai.items():
            if pai is None:
                nome = palavras(self.nome[no])
                if nome and nome <= titulo:
                    saida.append(no)
        return saida

    def sugerir(self, enunciado, alternativas=(), secao=""):
        """(matéria, confiança, assunto ou None, confiança do assunto)."""
        conjunto = palavras(enunciado, *alternativas)
        materias = self.materias.chances(conjunto, self._reforcadas(secao))
        if not materias:
            return None, 0.0, None, 0.0
        materia, chance = materias[0]
        assuntos = self.assuntos[materia].chances(conjunto) if materia in self.assuntos else []
        if not assuntos:
            return materia, chance, None, 0.0
        return materia, chance, assuntos[0][0], assuntos[0][1]
