"""Prova inventada de 40 questões, com os problemas que uma prova de verdade traz.

Para gerar a planilha e o gabarito em uma pasta:

    .venv/bin/python -m testes.prova_de_quarenta PASTA

- 1 a 4 dependem de um texto associado; 5 a 10 são de certo ou errado; 40 é discursiva.
- A 15 veio sem enunciado, e a conferência precisa segurar a gravação por causa dela.
- As respostas ficam em branco na planilha e vêm depois, no gabarito, que anula a 20.
"""

import io
import sys
from pathlib import Path

import openpyxl

from programa.regras import planilha

DADOS = {
    "nome": "Prova de Analista de Nuvens",
    "orgao": "Prefeitura de Vila Inventada",
    "cargo": "Analista de Nuvens",
    "banca": "Banca Fictícia",
    "ano": "2025",
}

ARVORE = """Língua Portuguesa
    Interpretação de texto
    Concordância
Regulamento de Vila Inventada
    Deveres do servidor
        Prazos
    Licenças
Matemática das Nuvens
    Porcentagem
    Regra de três"""

TEXTO = (
    "A biblioteca de **Vila Inventada** abre às nove horas. Na entrada, um relógio sem ponteiros avisa os leitores de que"
    " ali o tempo é outro.\nQuem devolve um livro atrasado paga a multa em histórias: uma para cada dia."
)
CORES = ["azul", "verde", "amarela", "vermelha", "branca"]
SEM_ENUNCIADO, ANULADA = 15, 20


def _enunciado(n):
    if n <= 4:
        return (f"De acordo com o texto, qual é o item {n} na ordem em que as informações aparecem?", [
            "O horário da biblioteca.", "O relógio da entrada.", "A multa por atraso.", "O nome da cidade.", "Os dias de atraso."], "")
    if n <= 10:
        return f"O regulamento inventado nº {n} dá ao servidor prazo de *{n} dias* para responder a um pedido.", [], "Certo ou errado"
    if n <= 20:
        return (f"Conforme o artigo {n} do regulamento inventado, o servidor que perde o prazo de resposta deve:", [
            f"pedir {n} dias a mais.", "avisar a chefia no mesmo dia.", "refazer o pedido.", "arquivar o processo.", "aguardar nova ordem."], "")
    if n < 40:
        return (f"Uma nuvem despeja {n * 10} litros em {n - 15} minutos. Mantido o ritmo, a bandeira hasteada ao fim de uma hora será:",
                [f"{cor}, com {n * 10 + i * 5} litros." for i, cor in enumerate(CORES)], "")
    return "Descreva, em até dez linhas, como você organizaria o arquivo de nuvens da cidade.", [], "Discursiva"


def linhas():
    for n in range(1, 41):
        enunciado, alternativas, tipo = _enunciado(n)
        campos = {
            "numero": n,
            "parte": "Conhecimentos gerais" if n <= 20 else "Conhecimentos específicos",
            "tipo": tipo,
            "texto": TEXTO if n <= 4 else None,
            "enunciado": None if n == SEM_ENUNCIADO else enunciado,
            **{f"alternativa_{letra}": a for letra, a in zip("ABCDE", alternativas)},
        }
        yield [campos.get(nome) for nome, _, _ in planilha.COLUNAS]


def arquivo():
    """A planilha-modelo do próprio programa, preenchida."""
    livro = openpyxl.load_workbook(io.BytesIO(planilha.modelo()))
    for valores in linhas():
        livro["Questões"].append(valores)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def gabarito():
    respostas = ["Anulada" if n == ANULADA else "CE"[n % 2] if 5 <= n <= 10 else "ABCDE"[n % 5] for n in range(1, 40)]
    return "\n".join(f"{n} - {r}" for n, r in enumerate(respostas, 1))


def main(destino):
    destino = Path(destino)
    (destino / "prova-inventada.xlsx").write_bytes(arquivo())
    (destino / "gabarito-inventado.txt").write_text(gabarito(), encoding="utf-8")
    (destino / "arvore-inventada.txt").write_text(ARVORE, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
