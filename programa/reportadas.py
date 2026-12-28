"""As questões reportadas que esperam correção, para quem vai corrigi-las. Só lê: pode rodar com o programa aberto.

    .venv/bin/python -m programa.reportadas
    .venv/bin/python -m programa.reportadas --dados PASTA   (outra pasta de dados)

Mostra o reporte, a questão inteira, a resposta e os arquivos da prova. Depois de corrigir, marque como resolvida
em Questões reportadas, dizendo o que foi feito.
"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from programa.regras import arquivos, banco, cadernos, questoes, reportes
from programa.regras.texto import numero


def descrever(con, pasta, r):
    q = questoes.carregar(con, r["questao"])
    motivos = "; ".join(reportes.MOTIVOS[m] for m in r["motivos"]) or "sem motivo marcado"
    linhas = [f"=== Questão {r['questao']} (reporte {r['id']}, de {r['criado_em'][:10]})", f"Reporte: {motivos}"]
    if r["texto"]:
        linhas.append(f"O que foi visto: {r['texto']}")
    linhas.append(f"Matéria: {' > '.join(cadernos._caminho_do_no(con, q['no'])) if q['no'] else 'sem matéria'}")
    for p in con.execute(
        """SELECT p.id, p.nome, p.ano, p.externa, qp.numero FROM questao_prova qp JOIN prova p ON p.id = qp.prova
           WHERE qp.questao = ? ORDER BY p.id""", (r["questao"],)).fetchall():  # fmt: skip
        linhas.append(f"Prova {p['id']}: {p['nome']} ({p['ano']}), questão {p['numero']}" + (f", origem {p['externa']}" if p["externa"] else ""))
        for a in con.execute("SELECT papel, nome, arquivo FROM prova_arquivo WHERE prova = ? ORDER BY id", (p["id"],)):
            linhas.append(f"  {a['papel']}: {a['nome']} -> {arquivos.caminho(pasta, a['arquivo'])}")
    figuras = lambda onde: [f"  [figura: {arquivos.caminho(pasta, i['arquivo'])}]" for i in onde["imagens"]]  # noqa: E731
    if q["texto"]:
        linhas += ["", "Texto associado:", q["texto"]["conteudo"], *figuras(q["texto"])]
    linhas += ["", q["enunciado"], *figuras(q)]
    for letra, a in zip("ABCDEF", q["alternativas"]):
        linhas += [f"  {letra}) {a['texto']}", *figuras(a)]
    linhas += [f"Resposta: {'anulada' if q['situacao'] == 'anulada' else q['resposta'] or 'sem resposta'}", ""]
    return "\n".join(linhas)


def main():
    leitor = argparse.ArgumentParser(prog="programa.reportadas", description=__doc__.splitlines()[0])
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    with closing(sqlite3.connect(f"file:{pasta / banco.NOME_DO_BANCO}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        abertos = reportes.listar(con)
        for r in abertos:
            print(descrever(con, pasta, r))
        print(numero(len(abertos), "questão à espera de correção", "questões à espera de correção") if abertos else "Nenhuma questão à espera de correção.")


if __name__ == "__main__":
    main()
