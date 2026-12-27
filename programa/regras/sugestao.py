"""Matéria e assunto sugeridos para a questão sem matéria, pelas questões parecidas já classificadas.

Fora da especificação: pedido do usuário em 22/12/2026 ("Classificar as sem matéria é importante").

As 30 questões classificadas mais parecidas (pelo índice da busca, com as palavras mais raras da questão)
votam: a mais parecida vale mais. A matéria com mais votos é a sugestão, e a confiança é a parte dos
votos que ela levou. O nome da parte da prova ("Língua Portuguesa") reforça a matéria que ele nomeia.

Medido nos dados do usuário em 22/12/2026, escondendo a matéria de 1.000 questões classificadas (sem
deixar votar as da mesma prova): com confiança de 0,8 ou mais, 38% recebem sugestão e a matéria está
certa em 97% delas. Nada é gravado sem o usuário aceitar.
"""

from collections import Counter

from programa.regras import classificador, parecidas

VIZINHAS = 30
SEGURA = 0.8  # confiança a partir da qual a sugestão é "segura" (aceita em lote)
MINIMO_DE_VOTOS = 5
_PALAVRAS_RARAS = 10
_PESO_DA_PARTE = 6.0  # o nome da parte vale como seis vizinhas bem parecidas


class Sugestor:
    def __init__(self, con):
        self.con = con
        self.procura = parecidas.Procura(con)
        self.pai = dict(con.execute("SELECT id, pai FROM no").fetchall())
        self.materias = {
            n: classificador.palavras(nome) for n, nome in con.execute("SELECT id, nome FROM no WHERE pai IS NULL").fetchall()
        }

    def materia_de(self, no):
        while self.pai.get(no):
            no = self.pai[no]
        return no

    def _texto(self, codigo):
        linha = self.con.execute("SELECT enunciado FROM questao WHERE codigo = ?", (codigo,)).fetchone()
        alternativas = [r[0] for r in self.con.execute("SELECT texto FROM alternativa WHERE questao = ?", (codigo,))]
        return " ".join([linha[0] if linha else "", *alternativas])

    def _da_parte(self, codigo):
        nomes = [r[0] for r in self.con.execute(
            "SELECT pa.nome FROM questao_prova qp JOIN parte pa ON pa.id = qp.parte WHERE qp.questao = ?", (codigo,))]  # fmt: skip
        titulo = classificador.palavras(*nomes)
        return [m for m, nome in self.materias.items() if nome and nome <= titulo]

    def sugerir(self, codigo):
        """{"no", "materia", "confianca", "segura"} ou None quando não há em que se apoiar."""
        lista = [p for p in dict.fromkeys(parecidas.palavras(self._texto(codigo))) if len(p) >= 4]
        frequencia = self.procura._frequencias(lista)
        raras = sorted((p for p in lista if frequencia[p] > 1), key=lambda p: frequencia[p])[:_PALAVRAS_RARAS]
        votos, votos_do_no, vistas = Counter(), Counter(), 0
        if raras:
            consulta = " OR ".join(f'"{p}"' for p in raras)
            for (outra,) in self.con.execute(
                "SELECT rowid FROM questao_busca WHERE questao_busca MATCH ? ORDER BY rank LIMIT 80", (consulta,)
            ):
                if outra == codigo:
                    continue
                no = self.con.execute("SELECT no FROM questao WHERE codigo = ? AND oculta = 0", (outra,)).fetchone()
                if not no or no[0] is None:
                    continue
                peso = 1 / (1 + 0.15 * vistas)
                votos[self.materia_de(no[0])] += peso
                votos_do_no[no[0]] += peso
                vistas += 1
                if vistas >= VIZINHAS:
                    break
        for m in self._da_parte(codigo):
            votos[m] += _PESO_DA_PARTE
        if not votos:
            return None
        materia, peso = votos.most_common(1)[0]
        confianca = peso / sum(votos.values())
        dentro = [n for n in votos_do_no if self.materia_de(n) == materia]
        no = max(dentro, key=lambda n: votos_do_no[n]) if dentro else materia
        # O assunto só vale se ele levou boa parte dos votos da matéria; senão, fica só a matéria.
        if no != materia and votos_do_no[no] < 0.5 * sum(votos_do_no[n] for n in dentro):
            no = materia
        return {
            "no": no,
            "materia": materia,
            "confianca": round(confianca, 2),
            "segura": confianca >= SEGURA and (vistas >= MINIMO_DE_VOTOS or materia in self._da_parte(codigo)),
        }


def sugerir(con, codigos):
    sugestor = Sugestor(con)
    return {c: sugestor.sugerir(c) for c in codigos}
