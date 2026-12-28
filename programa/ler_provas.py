"""Lê as provas baixadas de uma banca e guarda o que achou, para depois trazer para o programa.

    .venv/bin/python -m programa.ler_provas fgv|iades|ufpr|copeve|nucepe|uece|ufsc|coseac|verbena|ceps|msconcursos|funcern|cetrede|ifsp|cefetminas|cebraspe [--pasta PASTA] [--processos N]
    .venv/bin/python -m programa.ler_provas fcc [--origem PASTA]   (as provas que o usuário baixou à mão, em pastas)
    .venv/bin/python -m programa.ler_provas vunesp --lote 20       (só as próximas 20 que o programa ainda não tem)

Cada prova é lida uma vez só; rodar de novo lê apenas as novas. Nada muda nos dados do programa.
"""

import argparse
import time
from pathlib import Path

from programa import fontes
from programa.fontes import baixadas, cebraspe, cefetminas, ceps, cetrede, copeve, coseac, fgv, funcern, iades, ifsp, msconcursos, nucepe, uece, ufpr, ufsc, verbena
from programa.regras import banco, recortes

BANCAS = {"cebraspe": cebraspe, "fgv": fgv, "iades": iades, "ufpr": ufpr, "copeve": copeve, "nucepe": nucepe, "uece": uece, "ufsc": ufsc, "coseac": coseac, "verbena": verbena, "ceps": ceps, "msconcursos": msconcursos, "funcern": funcern, "cetrede": cetrede, "ifsp": ifsp, "cefetminas": cefetminas, **dict.fromkeys(baixadas.BANCAS, baixadas)}

COM_RECORTE_PROPRIO = {"fcc", "vunesp"}  # fontes/baixadas.py já faz o recorte ao ler


def main():
    leitor = argparse.ArgumentParser(prog="programa.ler_provas", description=__doc__.splitlines()[0])
    leitor.add_argument("banca", choices=sorted(BANCAS))
    leitor.add_argument("--pasta", help="onde estão os PDFs baixados")
    leitor.add_argument("--processos", type=int, default=4, help="quantas provas ler ao mesmo tempo")
    leitor.add_argument("--origem", help="só para as provas baixadas à mão: a pasta delas (sem isso, ~/Documents/provas-baixadas/BANCA)")
    leitor.add_argument("--dados", help="só para as provas baixadas à mão: o banco que diz quais provas já entraram e quais palavras existem")
    leitor.add_argument("--lote", type=int, help="só para as provas baixadas à mão: quantas provas novas ler")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.pasta) if opcoes.pasta else fontes.pasta_padrao()
    inicio = time.monotonic()
    a_mais = {}
    if opcoes.banca in baixadas.BANCAS:
        dados = (Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()) / "dados.sqlite"
        a_mais = {"nome": opcoes.banca, "origem": opcoes.origem, "dados": dados if dados.is_file() else None, "lote": opcoes.lote}
    totais = BANCAS[opcoes.banca].preparar(pasta, lambda m: print(m, flush=True), opcoes.processos, **a_mais)
    if opcoes.banca not in COM_RECORTE_PROPRIO:
        recortadas = recortes.completar_banca(pasta / opcoes.banca, opcoes.banca, opcoes.processos)
        print(f"Com a imagem da prova impressa: {recortadas} questões que a leitura não separou")
    print(f"Pronto em {(time.monotonic() - inicio) / 60:.0f} minutos: {totais}")


if __name__ == "__main__":
    main()
