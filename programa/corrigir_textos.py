"""Corrige os hífens de quebra de linha e os textos de apoio das questões. Rode com o programa fechado.

    .venv/bin/python -m programa.corrigir_textos
    .venv/bin/python -m programa.corrigir_textos --dados PASTA   (outra pasta de dados)
    .venv/bin/python -m programa.corrigir_textos --so-hifens     (depois de trazer provas: os textos de apoio delas já vêm certos)

Ver programa/regras/correcao.py.
"""

import argparse
import fcntl
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from programa import fontes
from programa.regras import banco, correcao
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.corrigir_textos", description=__doc__.splitlines()[0])
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    leitor.add_argument("--fontes", help="onde estão as provas lidas")
    leitor.add_argument("--so-hifens", action="store_true", help="corrige só os hífens e as linhas dos itens, e não mexe nos textos de apoio")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    origem = Path(opcoes.fontes) if opcoes.fontes else fontes.pasta_padrao()

    with open(pasta / "programa.trava", "a+", encoding="utf-8") as trava:
        try:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("O programa está aberto. Desligue-o em Preferências, Desligar o programa, e tente de novo.")
        banco.preparar(pasta)
        inicio = time.monotonic()

        def avisar(parte, mensagem=""):
            print(f"\r{int(parte * 100):3d}%  {mensagem:<60}", end="", flush=True)

        with closing(banco.abrir(pasta)) as con:
            r, relatorio = correcao.corrigir(con, origem, avisar, opcoes.so_hifens)
        print()
        destino = origem / f"correcao-de-textos-{datetime.now():%Y-%m-%d-%H%M}.txt"
        correcao.escrever_relatorio(destino, r, relatorio)
        print(f"Pronto em {(time.monotonic() - inicio) / 60:.1f} minutos, em {pasta}:")
        print(f"  {numero(r['hifens'], 'hífen corrigido', 'hífens corrigidos')}, em {numero(r['questoes_com_hifen'], 'questão', 'questões')}"
              f" e {numero(r['textos_com_hifen'], 'texto de apoio', 'textos de apoio')}")
        print(f"  {numero(r['itens'], 'questão ficou', 'questões ficaram')} com cada item na sua linha")
        print(f"  {numero(r['titulos'], 'questão ou texto perdeu', 'questões ou textos perderam')} um título de parte da prova que estava colado")
        print(f"  {numero(r['marcas'], 'questão ou texto perdeu', 'questões ou textos perderam')} asteriscos e traços soltos")
        print(f"  {numero(r['soltas'], 'questão perdeu', 'questões perderam')} um texto que não era dela"
              f" e {numero(r['religadas'], 'ganhou', 'ganharam')} o texto certo")
        print(f"  {numero(r['colados'], 'texto colado cortado', 'textos colados cortados')};"
              f" {numero(r['vazios'], 'questão ganhou', 'questões ganharam')} o texto que faltava")
        print(f"  Questões sobre a escrita, que ficaram como estavam: {r['sobre_a_escrita']}")
        print(f"  Questões que agora são iguais a outra: {r['iguais']}")
        print(f"  O relatório está em {destino}")


if __name__ == "__main__":
    main()
