"""Atualiza as provas de uma banca que já estão nos dados com a leitura nova. Rode com o programa fechado.

    .venv/bin/python -m programa.atualizar_provas fgv
    .venv/bin/python -m programa.atualizar_provas fgv --dados PASTA   (outra pasta de dados)
    .venv/bin/python -m programa.atualizar_provas fcc --textos        (os textos, e não as figuras)
    .venv/bin/python -m programa.atualizar_provas todas --respostas   (as respostas, pelo gabarito das provas lidas)
    .venv/bin/python -m programa.atualizar_provas iades --ilegiveis   (a imagem impressa no lugar dos sinais ilegíveis)
    .venv/bin/python -m programa.atualizar_provas cebraspe --leitura-antiga PASTA   (o que o leitor lia errado; PASTA tem cebraspe/lidas de antes)

Antes: programa.ler_provas (lê de novo, com o leitor novo). Sem outra opção, só as figuras: a questão em
que a leitura nova achou mais figuras ganha a leitura nova. Com --textos, ver regras/atualizar_textos.py; com
--respostas, regras/atualizar_respostas.py; com --ilegiveis (fgv, iades e ufpr), regras/ilegiveis.py; com
--leitura-antiga, regras/trocar_leitura.py (antes do --textos).
A questão que você mudou fica como está.
Ver PLANO-MAIS-QUESTOES.md.
"""

import argparse
import fcntl
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from programa import fontes
from programa.regras import arquivos, atualizar_respostas, atualizar_textos, banco, bancas, ilegiveis, trocar_leitura
from programa.regras.erros import ErroDeUso
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.atualizar_provas", description=__doc__.splitlines()[0])
    leitor.add_argument("banca", help="fgv, fcc, vunesp...; com --respostas, também \"todas\"")
    leitor.add_argument("--textos", action="store_true", help="atualiza os textos de apoio e os enunciados, em vez das figuras")
    leitor.add_argument("--respostas", action="store_true", help="confere as respostas com o gabarito das provas lidas")
    leitor.add_argument("--ilegiveis", action="store_true", help="põe a imagem da prova impressa nas questões com sinais que não se leem")
    leitor.add_argument("--leitura-antiga", metavar="PASTA", help="troca pela leitura nova o que nos dados ainda está como nesta leitura antiga")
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

        if opcoes.ilegiveis:
            _ilegiveis(pasta, origem, opcoes.banca, avisar)
            return
        if opcoes.respostas:
            _respostas(pasta, origem, opcoes.banca, avisar)
            return
        if opcoes.leitura_antiga:
            _trocar(pasta, Path(opcoes.leitura_antiga), origem, opcoes.banca, avisar)
            return
        try:
            with closing(banco.abrir(pasta)) as con:
                fazer = atualizar_textos.atualizar if opcoes.textos else bancas.atualizar_figuras
                r, relatorio = fazer(con, pasta, origem, opcoes.banca, avisar)
                arquivos.limpar_sobras(pasta, con)  # figuras antigas que saíram
        except ErroDeUso as erro:
            print()
            sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
        print()
        destino = origem / opcoes.banca / f"atualizacao-{datetime.now():%Y-%m-%d-%H%M}.txt"
        bancas.escrever_relatorio(destino, r, relatorio)
        minutos = (time.monotonic() - inicio) / 60
        print(f"Pronto em {minutos:.1f} minutos, em {pasta}:")
        if opcoes.textos:
            print(f"  {numero(r['questoes'], 'questão corrigida', 'questões corrigidas')}, em {numero(r['provas'], 'prova', 'provas')}:"
                  f" {r['ganharam_texto']} ganharam o texto de apoio, {r['texto_completado']} tiveram o texto completado,"
                  f" {r['leitura_melhor']} tiveram a frase posta em ordem (lacunas e sinais),"
                  f" {r['forma']} tiveram as linhas arrumadas (frases inteiras e um item por linha),"
                  f" {r['enunciado_limpo']} perderam o título ou o aviso do começo, {r['alternativa_limpa']} tiveram a última alternativa limpa e {r['resposta_mudou']} mudaram de resposta pelos recursos")
            print(f"  Ficaram como estavam: {r['mudadas_por_voce']} que você mudou e {r['diferentes']} em que a leitura nova não é igual.")
            print(f"  O relatório está em {destino}")
            return
        print(f"  {numero(r['questoes'], 'questão ganhou', 'questões ganharam')} a leitura nova"
              f" ({numero(r['imagens'], 'imagem', 'imagens')}), em {numero(r['provas'], 'prova', 'provas')}")
        print(f"  Ficaram como estavam: {numero(r['mudadas_por_voce'], 'questão que você mudou', 'questões que você mudou')} e"
              f" {numero(r['diferentes'], 'questão', 'questões')} em que a leitura nova não parece a mesma.")
        print(f"  O relatório está em {destino}")


def _trocar(pasta, antigas, origem, banca, avisar):
    with closing(banco.abrir(pasta)) as con:
        try:
            r, relatorio = trocar_leitura.trocar(con, pasta, antigas, origem, banca, avisar)
        except ErroDeUso as erro:
            print()
            sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
        arquivos.limpar_sobras(pasta, con)  # figuras antigas que saíram
    print(f"\r{banca}: {numero(r['enunciados'], 'enunciado trocado', 'enunciados trocados')} e {numero(r['textos'], 'texto de apoio trocado', 'textos de apoio trocados')}"
          f" pela leitura nova, em {numero(r['provas'], 'prova', 'provas')}. {r['separadas']} se separaram das de outra prova e {r['outra_questao']} eram outra questão."
          f" {numero(r['nomes'], 'prova mudou', 'provas mudaram')} de nome, órgão ou cargo."
          f" Ficaram como estavam: {r['mudadas_por_voce']} que você mudou e"
          f" {r['corrigidas_depois']} que já tinham sido corrigidas nos dados.")  # fmt: skip
    destino = origem / banca / f"troca-{datetime.now():%Y-%m-%d-%H%M}.txt"
    bancas.escrever_relatorio(destino, r, relatorio)
    print(f"  O relatório está em {destino}")


def _ilegiveis(pasta, origem, banca, avisar):
    with closing(banco.abrir(pasta)) as con:
        try:
            r, relatorio = ilegiveis.trocar(con, pasta, origem, banca, avisar)
        except ErroDeUso as erro:
            print()
            sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
    print(f"\r{banca}: {numero(r['ilegiveis'], 'questão com sinal ilegível', 'questões com sinais ilegíveis')}; {numero(r['trocadas'], 'ganhou', 'ganharam')}"
          f" a imagem da prova impressa, em {numero(r['provas'], 'prova', 'provas')}. Ficaram como estavam: {r['mudadas_por_voce']} que você mudou"
          f", {r['sem_desenho']} com a figura longe da questão e {r['nao_achadas']} que não achei inteiras na página.")  # fmt: skip
    if relatorio:
        destino = origem / banca / f"ilegiveis-{datetime.now():%Y-%m-%d-%H%M}.txt"
        bancas.escrever_relatorio(destino, r, relatorio)
        print(f"   O relatório está em {destino}")


def _respostas(pasta, origem, banca, avisar):
    anterior = atualizar_respostas.ANTERIOR
    todas = [*atualizar_respostas.lidas_de_todas(origem), anterior] if banca == "todas" else [banca]
    with closing(banco.abrir(pasta)) as con:
        for uma in todas:
            try:
                r, relatorio = (atualizar_respostas.acertar_anterior(con, origem) if uma == anterior
                                else atualizar_respostas.atualizar(con, pasta, origem, uma, avisar))  # fmt: skip
            except ErroDeUso as erro:
                print()
                sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
            if r["provas_tiradas"]:
                arquivos.limpar_sobras(pasta, con)  # figuras das provas que saíram
            print(f"\r{uma}: {numero(r['conferidas'], 'questão conferida', 'questões conferidas')}; {numero(r['questoes'], 'mudou', 'mudaram')} de resposta"
                  f" ({numero(r['anuladas'], 'anulada', 'anuladas')}), em {numero(r['provas'], 'prova', 'provas')}."
                  f" Ficaram como estavam: {r['mudadas_por_voce']} que você mudou e {r['em_duvida']} em que as provas não concordam."
                  f" Provas tiradas: {r['provas_tiradas']}.")
            if relatorio:
                (origem / uma).mkdir(exist_ok=True)
                destino = origem / uma / f"respostas-{datetime.now():%Y-%m-%d-%H%M}.txt"
                bancas.escrever_relatorio(destino, r, relatorio)
                print(f"   O relatório está em {destino}")


if __name__ == "__main__":
    main()
