"""Traz para o programa as provas de uma banca já baixadas e lidas. Rode com o programa fechado.

    .venv/bin/python -m programa.trazer_provas fgv|iades|ufpr|copeve|nucepe|uece|ufsc|coseac|verbena|ceps|msconcursos|funcern|cetrede|ifsp|cefetminas|cebraspe|fcc
    .venv/bin/python -m programa.trazer_provas todas --completar   (as questões que faltavam, em todas as bancas de uma vez)
    .venv/bin/python -m programa.trazer_provas fgv --dados PASTA   (outra pasta de dados)

Antes: programa.coletar (baixa), programa.ler_provas (lê) e programa.conferir_provas (confere). Ver PLANO-MAIS-QUESTOES.md.
Das provas baixadas à mão (FCC, Vunesp) só entra o que passou na conferência; nas outras bancas, se ela foi feita, também.
Pode rodar de novo quando houver provas novas: as que já entraram ficam como estão.
"""

import argparse
import fcntl
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from programa import fontes
from programa.regras import arquivos, banco, bancas, conferencia
from programa.regras.classificador import Classificador
from programa.regras.erros import ErroDeUso
from programa.regras.texto import numero

BANCAS = ["fgv", "iades", "ufpr", "copeve", "nucepe", "uece", "ufsc", "coseac", "verbena", "ceps", "msconcursos", "funcern", "cetrede", "ifsp", "cefetminas", "cebraspe", "fcc", "vunesp"]


def main():
    leitor = argparse.ArgumentParser(prog="programa.trazer_provas", description=__doc__.splitlines()[0])
    leitor.add_argument("banca", choices=[*BANCAS, "todas"])
    leitor.add_argument("--completar", action="store_true", help="a prova que já está ganha as questões que faltavam nela")
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    leitor.add_argument("--fontes", help="onde estão as provas lidas")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    origem = Path(opcoes.fontes) if opcoes.fontes else fontes.pasta_padrao()
    pasta.mkdir(parents=True, exist_ok=True)

    with open(pasta / "programa.trava", "a+", encoding="utf-8") as trava:
        try:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("O programa está aberto. Desligue-o em Preferências, Desligar o programa, e tente de novo.")
        banco.preparar(pasta)
        inicio = time.monotonic()

        def avisar(parte, mensagem=""):
            print(f"\r{int(parte * 100):3d}%  {mensagem:<60}", end="", flush=True)

        bancas_pedidas = [opcoes.banca] if opcoes.banca != "todas" else [b for b in BANCAS if bancas.lidas(origem, b)]
        with closing(banco.abrir(pasta)) as con:
            modelo = None if len(bancas_pedidas) == 1 else Classificador.do_banco(con, lambda p, m="": avisar(0.05, m))  # um só para todas
            for banca in bancas_pedidas:
                inicio = time.monotonic()
                try:
                    conferidas = conferencia.guardada(origem, banca) or ({} if banca in conferencia.SO_CONFERIDAS else None)
                    r, relatorio = bancas.trazer(con, pasta, origem, banca, avisar, modelo, completar=opcoes.completar, conferidas=conferidas)
                except ErroDeUso as erro:
                    print()
                    sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
                print()
                if len(bancas_pedidas) > 1:
                    print(f"== {banca}")
                _contar(r, relatorio, origem / banca, pasta, (time.monotonic() - inicio) / 60, opcoes.completar)
            arquivos.limpar_sobras(pasta, con)


def _contar(r, relatorio, pasta_banca, pasta, minutos, completar):
    destino = pasta_banca / f"relatorio-{datetime.now():%Y-%m-%d-%H%M}.txt"
    bancas.escrever_relatorio(destino, r, relatorio)
    print(f"Pronto em {minutos:.1f} minutos, em {pasta}:")
    print(f"  {numero(r['provas'], 'prova', 'provas')}, {numero(r['questoes'], 'questão nova', 'questões novas')}"
          f" e {numero(r['reaproveitadas'], 'repetida ligada à que já existia', 'repetidas ligadas às que já existiam')}")
    print(f"  {numero(r['classificadas'], 'com matéria e assunto', 'com matéria e assunto')},"
          f" {numero(r['so_materia'], 'só com matéria', 'só com matéria')} e {numero(r['na_fila'], 'na fila', 'na fila')}")
    print(f"  {numero(r['imagens'], 'imagem', 'imagens')}; {numero(r['ja_estavam'], 'prova já estava', 'provas já estavam')}")
    if completar:
        print(f"  {numero(r['completadas'], 'prova que já estava ganhou', 'provas que já estavam ganharam')} questões que faltavam")
    print(f"  Ficaram de fora: {numero(r['provas_de_fora'], 'prova', 'provas')} e"
          f" {numero(r['questoes_de_fora'], 'questão', 'questões')} de provas que entraram.")
    print(f"  O relatório, prova por prova, está em {destino}")


if __name__ == "__main__":
    main()
