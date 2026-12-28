"""Cópia de segurança: critérios 1 a 9 de copia-de-seguranca.md e as regras da cópia."""

import errno
import json
import os
import sqlite3
import time
import zipfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl
import pytest

from programa.regras import (arquivos, arvore, banco, cadernos, classificacao, copia, exportacao, favoritas, pastas,
                             preferencias, resolucao, respostas)
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import agora, carimbo
from programa.servidor import copias
from testes import fabrica
from testes.conftest import NoAr
from testes.test_arvore import COLAGEM, achar


@pytest.fixture
def destino(tmp_path):
    pasta = tmp_path / "disco externo" / "cópias"
    pasta.mkdir(parents=True)
    return pasta


def encher(con, pasta, provas=3, quantas=10, vezes=50, etapa2=True):
    """Provas com imagem, original, classificação, respostas, anotação e comentário."""
    arvore.colar(con, COLAGEM)
    codigos = []
    for n in range(provas):
        lista = [
            fabrica.questao(i, enunciado=f"Enunciado inventado {n}-{i}?", imagens=[{"arquivo": arquivos.guardar_imagem(
                pasta, fabrica.imagem_png(4, 4, (n * 20, i * 5, 90))), "descricao": "Quadro"}] if i == 1 else [])
            for i in range(1, quantas + 1)
        ]
        prova, novos = fabrica.prova(con, lista=lista, nome=f"Prova {n}")
        original = arquivos.guardar(pasta, f"original inventado {n}".encode() * 50, "csv")
        con.execute("INSERT INTO prova_arquivo (prova, papel, nome, arquivo, tamanho) VALUES (?, 'planilha', ?, ?, 900)", (prova, f"prova-{n}.csv", original))
        codigos += novos
    classificacao.classificar(con, codigos[:7], achar(con, "Anulação"))
    for i in range(vezes):
        respostas.registrar(con, codigos[i % len(codigos)], "ABCDE"[i % 5], origem="caderno", tempo=30 + i)
    con.execute("INSERT INTO anotacao VALUES (?, 'Rever a cor da bandeira', ?)", (codigos[0], carimbo()))
    con.execute("INSERT INTO comentario VALUES (?, 'A bandeira é azul por causa do céu', ?)", (codigos[1], carimbo()))
    if not etapa2:
        return codigos
    # Etapa 2: pasta, caderno com resposta e marca, favoritas em grupo.
    pasta_nova = cadernos.criar_pasta(con, "Revisão")
    (caderno,) = cadernos.criar(con, "Caderno inventado", [{"tipo": "codigos", "codigos": codigos[:5]}], pasta=pasta_nova)
    cadernos.ligar_atalho(con, caderno)
    cadernos.criar(con, "Segundo caderno", [{"tipo": "codigos", "codigos": codigos[-4:]}])
    cadernos.importar_respostas(con, caderno)  # liga respostas que já existem
    cadernos.remover(con, caderno, [codigos[2]])
    cadernos.adicionar(con, caderno, [codigos[2]])
    resolucao.marcar(con, caderno, codigos[2], "B")
    resolucao.guardar_lugar(con, caderno, codigos[2], 99)
    favoritas.criar_grupo(con, "Bandeiras", guardar=codigos[3])
    favoritas.favoritar_direto(con, codigos[4])
    return codigos


def aberto(pasta):
    return closing(banco.abrir(pasta))


def escolher(con, pasta, destino, **mais):
    copia.configurar(con, pasta, {"pasta": str(destino), **mais})


def nomes(destino):
    return sorted(c.name for c in Path(destino).iterdir())


def tudo(con):
    """Todo o conteúdo, menos as preferências, para comparar dois bancos."""
    tabelas = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
    return {t: sorted(map(repr, (tuple(r) for r in con.execute(f"SELECT * FROM {t}")))) for t in tabelas if t != "preferencia"}


def restaurar(pasta, caminho):
    """Os dois passos da restauração, como a tela faz."""
    con = banco.abrir(pasta)
    try:
        pronta = copia.preparar_restauracao(con, pasta, caminho)
    finally:
        con.close()
    return copia.restaurar(pasta, pronta, copia.PALAVRA_RESTAURAR, pronta["perdas"])


# Criar e levar para outro computador


@pytest.mark.criterio("copia-de-seguranca.md", 1)
def test_outro_computador_recebe_tudo(con, pasta, destino, tmp_path):
    encher(con, pasta)
    preferencias.guardar(con, {"tema": "escuro", "letra": 130})
    escolher(con, pasta, destino)
    feita = copia.copiar(con, pasta)
    assert nomes(destino) == [feita["nome"]]  # um arquivo só

    outra = banco.preparar(tmp_path / "outro computador")
    resultado = restaurar(outra, feita["arquivo"])
    assert resultado["totais"]["provas"] == 3 and resultado["totais"]["respostas"] == 50
    assert (resultado["totais"]["cadernos"], resultado["totais"]["pastas"], resultado["totais"]["favoritas"]) == (2, 2, 2)
    with aberto(outra) as nova:
        assert tudo(nova) == tudo(con)  # posições, tempos e marcas dos cadernos também
        (caderno,) = [c["id"] for c in cadernos.atalhos(nova)]
        reaberto = resolucao.abrir(nova, caderno)
        assert (reaberto["tempo"], reaberto["placar"]["pendentes"]) == (99, 1)
        assert reaberto["posicao"] > 0 and reaberto["itens"][reaberto["posicao"]][2] == "B"  # a marcada, vista por último
        assert preferencias.ler(nova)["tema"] == "escuro" and preferencias.ler(nova)["letra"] == 130
        for nome in arquivos.em_uso(con):
            assert arquivos.caminho(outra, nome).read_bytes() == arquivos.caminho(pasta, nome).read_bytes()


def test_originais_podem_ficar_de_fora(con, pasta, destino, tmp_path):
    encher(con, pasta)
    com = copia.criar(con, pasta, destino)
    sem = copia.criar(con, pasta, destino, originais=False)
    assert sem["tamanho"] < com["tamanho"]
    dentro = {n for n in zipfile.ZipFile(sem["arquivo"]).namelist()}
    imagens = {r[0] for r in con.execute("SELECT arquivo FROM imagem")}
    originais = {r[0] for r in con.execute("SELECT arquivo FROM prova_arquivo")}
    assert all(f"arquivos/{i[:2]}/{i}" in dentro for i in imagens)
    assert not any(f"arquivos/{o[:2]}/{o}" in dentro for o in originais)
    # No mesmo computador, restaurar uma cópia sem originais não apaga os que estão aqui.
    con.close()
    restaurar(pasta, sem["arquivo"])
    assert all(arquivos.caminho(pasta, o).is_file() for o in originais)


def test_copia_com_o_programa_em_uso(con, pasta, destino):
    """Quem está estudando continua gravando, e a cópia é de um instante só."""
    encher(con, pasta)
    outra = banco.abrir(pasta)
    gravou = []

    def avisar(parte, mensagem):
        if mensagem == "Gravando a cópia" and not gravou:
            respostas.registrar(outra, 1, "A", origem="caderno")
            gravou.append(1)

    feita = copia.criar(con, pasta, destino, avisar=avisar)
    outra.close()
    assert gravou and feita["totais"]["respostas"] == 50
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 51


def test_imagem_ausente_nao_impede_a_copia(con, pasta, destino):
    encher(con, pasta)
    some = con.execute("SELECT arquivo FROM imagem").fetchone()[0]
    arquivos.caminho(pasta, some).unlink()
    feita = copia.criar(con, pasta, destino)
    assert feita["ausentes"] == 1
    assert copia.ver(feita["arquivo"])["situacao"] == "boa"


def test_copia_que_nao_passa_na_conferencia_nao_vale(con, pasta, destino, monkeypatch):
    encher(con, pasta)
    escolher(con, pasta, destino)
    boa = copia.copiar(con, pasta)
    escrever = copia._escrever

    def com_defeito(parcial, *resto):
        escrever(parcial, *resto)
        with open(parcial, "r+b") as arquivo:  # um pedaço trocado no meio, como em um disco ruim
            arquivo.seek(2000)
            arquivo.write(b"\x00" * 64)

    monkeypatch.setattr(copia, "_escrever", com_defeito)
    with pytest.raises(ErroDeUso) as erro:
        copia.copiar(con, pasta)
    assert erro.value.codigo == "conferencia"
    assert nomes(destino) == [boa["nome"]]
    s = copia.situacao(con, pasta)
    assert s["estado"] == "falhou" and s["ultima_boa"]["arquivo"] == boa["arquivo"]


# Comparar, restaurar e se arrepender


@pytest.mark.criterio("copia-de-seguranca.md", 2)
@pytest.mark.criterio("copia-de-seguranca.md", 3)
def test_respostas_perdidas_e_arrependimento(con, pasta, destino):
    codigos = encher(con, pasta)
    ontem = copia.criar(con, pasta, destino)
    for c in codigos[:10]:
        respostas.registrar(con, c, "A", origem="caderno")
    pronta = copia.preparar_restauracao(con, pasta, ontem["arquivo"])
    assert pronta["perdas"]["respostas"] == 10
    assert copia.frase_das_perdas(pronta["perdas"]) == "10 respostas"
    assert pronta["atuais"]["respostas"] == 60 and pronta["da_copia"]["respostas"] == 50
    antes = tudo(con)
    con.close()

    # Sem a palavra, nada acontece.
    with pytest.raises(ErroDeUso):
        copia.restaurar(pasta, pronta, "sim", pronta["perdas"])
    feita = copia.restaurar(pasta, pronta, "restaurar", pronta["perdas"])
    assert feita["totais"]["respostas"] == 50

    anteriores = copia.listar_anteriores(pasta)
    assert [a["nome"] for a in anteriores] == [feita["anterior"]]
    assert anteriores[0]["totais"]["respostas"] == 60
    restaurar(pasta, anteriores[0]["arquivo"])
    with aberto(pasta) as volta:
        assert tudo(volta) == antes


def test_resposta_dada_durante_a_comparacao_exige_ver_de_novo(con, pasta, destino):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    pronta = copia.preparar_restauracao(con, pasta, feita["arquivo"])
    respostas.registrar(con, 1, "A", origem="caderno")
    with pytest.raises(ErroDeUso) as erro:
        copia.restaurar(pasta, pronta, "RESTAURAR", pronta["perdas"])
    assert erro.value.codigo == "mudou"
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 51


@pytest.mark.parametrize("onde", ["_guardar_atual", "_trazer_arquivos", "_levar_do_atual", "_juntar_em_um_arquivo"])
def test_falha_na_restauracao_deixa_como_estava(con, pasta, destino, monkeypatch, onde):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    respostas.registrar(con, 1, "A", origem="caderno")
    antes = tudo(con)
    pronta = copia.preparar_restauracao(con, pasta, feita["arquivo"])
    con.close()

    def falhar(*_):
        raise OSError(errno.EIO, "defeito")

    monkeypatch.setattr(copia, onde, falhar)
    with pytest.raises(OSError):
        copia.restaurar(pasta, pronta, "RESTAURAR", pronta["perdas"])
    with aberto(pasta) as igual:
        assert tudo(igual) == antes
        assert igual.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_dados_novos_que_nao_abrem_devolvem_os_antigos(con, pasta, destino, monkeypatch):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    respostas.registrar(con, 1, "A", origem="caderno")
    antes = tudo(con)
    pronta = copia.preparar_restauracao(con, pasta, feita["arquivo"])
    con.close()
    levar = copia._levar_do_atual

    def estragar(atual, pronto):
        levar(atual, pronto)
        Path(pronto).write_bytes(b"isto nao abre" * 1000)

    monkeypatch.setattr(copia, "_levar_do_atual", estragar)
    with pytest.raises(sqlite3.DatabaseError):
        copia.restaurar(pasta, pronta, "RESTAURAR", pronta["perdas"])
    with aberto(pasta) as igual:
        assert tudo(igual) == antes


def test_codigo_nao_e_reaproveitado_depois_de_restaurar(con, pasta, destino):
    """Regra do domínio: o código de uma questão nunca volta a ser usado."""
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    _, novas = fabrica.prova(con, 5, nome="Prova que será perdida")
    con.close()
    restaurar(pasta, feita["arquivo"])
    with aberto(pasta) as volta:
        _, outras = fabrica.prova(volta, 1, nome="Prova depois da volta")
    assert outras[0] > max(novas)


def test_copia_de_versao_antiga_e_convertida(con, pasta, destino, monkeypatch):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    con.close()
    atual = banco.formato_atual()
    monkeypatch.setitem(banco.CONVERSOES, atual + 1, "ALTER TABLE questao ADD COLUMN novidade TEXT NOT NULL DEFAULT 'sim';")
    banco.preparar(pasta)
    assert copia.ver(feita["arquivo"])["formato"] == atual
    restaurar(pasta, feita["arquivo"])
    with aberto(pasta) as volta:
        assert banco.formato_do_banco(volta) == atual + 1
        assert volta.execute("SELECT novidade FROM questao").fetchone()[0] == "sim"


def test_copia_do_formato_1_ganha_as_marcas_de_conferencia(con, pasta, destino, monkeypatch):
    """Cópia feita antes de existirem as questões trazidas de fora: tudo fica como conferido."""
    encher(con, pasta)
    con.close()
    antiga = banco.preparar(pasta.parent / "dados do formato 1")
    with aberto(antiga) as velha:
        encher(velha, antiga, etapa2=False)
        # Volta ao formato 1: sem o que os formatos 2 a 12 criaram, como numa cópia feita antes deles.
        velha.executescript("""DROP TABLE reporte; DROP TABLE cartao_resposta; DROP TABLE cartao; DROP TABLE palpite; DROP INDEX parte_peca; ALTER TABLE parte DROP COLUMN peca; ALTER TABLE prova DROP COLUMN nome_antes_de_juntar; DROP TABLE aparelho; DROP TABLE tentativa_marca; DROP TABLE tentativa; DROP TABLE simulado_questao;
            DROP TABLE simulado_parte; DROP TABLE simulado; DROP TABLE sessao_revisao; DROP TABLE meta_diaria; DROP TABLE materia_estatistica;
            DROP INDEX resposta_data; DROP INDEX resposta_caderno;
            CREATE TABLE resposta_antiga (id INTEGER PRIMARY KEY AUTOINCREMENT,
              questao INTEGER NOT NULL REFERENCES questao (codigo) ON DELETE CASCADE, alternativa TEXT,
              resultado TEXT NOT NULL CHECK (resultado IN ('certa', 'errada', 'anulada', 'sem_gabarito', 'feita')),
              data TEXT NOT NULL, tempo INTEGER,
              origem TEXT NOT NULL CHECK (origem IN ('caderno', 'previa', 'revisao', 'simulado')),
              nota INTEGER CHECK (nota BETWEEN 0 AND 10));
            INSERT INTO resposta_antiga SELECT id, questao, alternativa, resultado, data, tempo, origem, nota FROM resposta;
            DROP TABLE resposta; ALTER TABLE resposta_antiga RENAME TO resposta; CREATE INDEX resposta_questao ON resposta (questao);
            DROP TRIGGER questao_busca_nova; DROP TRIGGER questao_busca_mudou; DROP TRIGGER questao_busca_saiu;
            DROP TRIGGER questao_busca_alternativa_nova; DROP TRIGGER questao_busca_alternativa_mudou; DROP TRIGGER questao_busca_alternativa_saiu;
            DROP TABLE questao_busca; DROP TABLE filtro_salvo; DROP INDEX questao_filtro;
            ALTER TABLE importacao_questao DROP COLUMN origem; ALTER TABLE importacao_questao DROP COLUMN avisos;
            ALTER TABLE importacao_texto DROP COLUMN origem; ALTER TABLE importacao DROP COLUMN arquivos; DROP TABLE caderno_item; DROP TABLE caderno; DROP TABLE pasta; DROP TABLE favorita;
            DROP TABLE grupo; ALTER TABLE resposta DROP COLUMN nota; DROP INDEX questao_externa; ALTER TABLE questao DROP COLUMN externa;
            ALTER TABLE prova DROP COLUMN externa; ALTER TABLE prova DROP COLUMN conferida; PRAGMA user_version = 1;""")
        monkeypatch.setattr(banco, "CONVERSOES", {1: banco.CONVERSOES[1]})
        assert banco.formato_atual() == 1
        feita = copia.criar(velha, antiga, destino)
    monkeypatch.undo()
    assert copia.ver(feita["arquivo"])["formato"] == 1
    restaurar(pasta, feita["arquivo"])
    with aberto(pasta) as volta:
        assert banco.formato_do_banco(volta) == banco.formato_atual()
        assert {r[0] for r in volta.execute("SELECT conferida FROM prova")} == {1}
        assert volta.execute("SELECT count(*) FROM questao WHERE externa IS NOT NULL").fetchone()[0] == 0


def test_pasta_das_copias_deste_computador_e_mantida(con, pasta, destino, tmp_path):
    """DUVIDAS #12: a configuração da cópia é do computador, não dos dados."""
    encher(con, pasta)
    escolher(con, pasta, destino)
    feita = copia.copiar(con, pasta)
    outra = banco.preparar(tmp_path / "outro computador")
    daqui = tmp_path / "pasta daqui"
    daqui.mkdir()
    with aberto(outra) as nova:
        escolher(nova, outra, daqui, guardar=4)
    restaurar(outra, feita["arquivo"])
    with aberto(outra) as nova:
        assert preferencias.ler(nova)["copia.pasta"] == str(daqui)
        assert preferencias.ler(nova)["copia.guardar"] == 4
        # A marca dos dados vem junto, para o rodízio continuar valendo.
        assert preferencias.ler(nova)["copia.serie"] == preferencias.ler(con)["copia.serie"]


# Arquivos com defeito


@pytest.mark.criterio("copia-de-seguranca.md", 4)
def test_arquivo_cortado_aparece_danificado(con, pasta, destino):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    inteiro = Path(feita["arquivo"]).read_bytes()
    Path(feita["arquivo"]).write_bytes(inteiro[: len(inteiro) // 2])
    (vista,) = copia.listar(destino)
    assert vista["situacao"] == "danificada" and "cortado" in vista["motivo"]
    with pytest.raises(ErroDeUso) as erro:
        copia.preparar_restauracao(con, pasta, feita["arquivo"])
    assert erro.value.codigo == "danificada"


def test_defeito_no_meio_e_achado_antes_de_restaurar(con, pasta, destino):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    with open(feita["arquivo"], "r+b") as arquivo:
        arquivo.seek(3000)
        arquivo.write(b"\xff" * 40)
    with pytest.raises(ErroDeUso):
        copia.preparar_restauracao(con, pasta, feita["arquivo"])
    # Depois disso, a lista também mostra o defeito.
    assert copia.listar(destino)[0]["situacao"] == "danificada"
    assert not list((pasta / "temporario").iterdir())


def test_versao_mais_nova_aparece_sem_poder_restaurar(con, pasta, destino):
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    nova = destino / "copia-de-estudo-2031-01-01-000000.zip"
    with zipfile.ZipFile(feita["arquivo"]) as z, zipfile.ZipFile(nova, "w") as outra:
        for nome in z.namelist():
            conteudo = z.read(nome)
            if nome == "manifesto.json":
                conteudo = json.dumps({**json.loads(conteudo), "formato": 99, "data": "2031-01-01T00:00:00-03:00"})
            outra.writestr(nome, conteudo)
    vista = copia.listar(destino)[0]
    assert vista["situacao"] == "versao_nova" and "versão mais nova" in vista["motivo"]
    with pytest.raises(ErroDeUso) as erro:
        copia.preparar_restauracao(con, pasta, nova)
    assert erro.value.codigo == "versao_nova"


def test_outro_zip_nao_e_aceito(con, pasta, destino):
    with zipfile.ZipFile(destino / "fotos.zip", "w") as z:
        z.writestr("foto.txt", "nada a ver")
    assert copia.listar(destino) == []
    with pytest.raises(ErroDeUso, match="não é uma cópia deste programa"):
        copia.preparar_restauracao(con, pasta, destino / "fotos.zip")


# Guardar as últimas


@pytest.mark.criterio("copia-de-seguranca.md", 5)
def test_a_decima_primeira_apaga_a_mais_antiga(con, pasta, destino, monkeypatch):
    encher(con, pasta, provas=1, vezes=3)
    escolher(con, pasta, destino)
    feitas = []
    for dia in range(1, 12):
        monkeypatch.setattr(copia, "agora", lambda d=dia: datetime(2026, 3, d, 9).astimezone())
        if dia == 11:
            assert len(nomes(destino)) == 10
        feitas.append(copia.copiar(con, pasta))
    assert feitas[-1]["apagadas"] == [feitas[0]["nome"]]
    assert nomes(destino) == sorted(f["nome"] for f in feitas[1:])


def test_rodizio_so_mexe_em_copias_boas_dos_mesmos_dados(con, pasta, destino, tmp_path):
    encher(con, pasta, provas=1, vezes=3)
    escolher(con, pasta, destino, guardar=1)
    primeira = copia.copiar(con, pasta)
    (destino / "minhas-fotos.zip").write_bytes(b"x")
    (destino / "copia-de-estudo-2020-01-01-000000.zip").write_bytes(b"cortada")
    # Outro programa, recém-instalado, aponta para a mesma pasta.
    outra = banco.preparar(tmp_path / "outro computador")
    with aberto(outra) as nova:
        fabrica.prova(nova, 1)
        escolher(nova, outra, destino, guardar=1)
        dela = copia.copiar(nova, outra)
        assert dela["apagadas"] == []
    segunda = copia.copiar(con, pasta)
    assert segunda["apagadas"] == [primeira["nome"]]
    assert set(nomes(destino)) == {"minhas-fotos.zip", "copia-de-estudo-2020-01-01-000000.zip", dela["nome"], segunda["nome"]}


# Disco cheio e disco desligado


@pytest.mark.criterio("copia-de-seguranca.md", 6)
def test_disco_cheio_preserva_as_anteriores(con, pasta, destino, monkeypatch):
    encher(con, pasta)
    escolher(con, pasta, destino, guardar=1)
    boa = copia.copiar(con, pasta)
    antes = Path(boa["arquivo"]).read_bytes()
    escrever = copia._escrever

    def cheio(parcial, *resto):
        escrever(parcial, *resto)
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(copia, "_escrever", cheio)
    with pytest.raises(ErroDeUso) as erro:
        copia.copiar(con, pasta)
    assert "Não há espaço livre na pasta das cópias" in erro.value.houve
    assert nomes(destino) == [boa["nome"]] and Path(boa["arquivo"]).read_bytes() == antes
    s = copia.situacao(con, pasta)
    assert s["estado"] == "falhou" and "espaço" in s["ultima_falha"]["motivo"]
    assert not list((pasta / "temporario").iterdir())
    # A cópia automática não insiste a cada minuto, mas tenta de novo depois de uma hora.
    amanha = agora() + timedelta(days=1)
    copia.anotar_falha(con, erro.value)
    assert not copia.esta_na_hora(con, agora() + timedelta(minutes=5))
    assert copia.esta_na_hora(con, amanha)


@pytest.mark.criterio("copia-de-seguranca.md", 7)
def test_disco_desligado_avisa_e_copia_quando_volta(no_ar, destino):
    with no_ar.banco() as con:
        encher(con, no_ar.pasta, provas=1)
        escolher(con, no_ar.pasta, destino)
    disco, guardado = destino.parent, destino.parent.with_name("gaveta")
    disco.rename(guardado)  # o disco foi desligado

    assert copias.olhar(no_ar.programa) is None
    with no_ar.banco() as con:
        s = copia.situacao(con, no_ar.pasta)
        assert s["estado"] == "indisponivel" and s["precisa_de_atencao"]
        assert "não está disponível" in s["ultima_falha"]["motivo"]
    assert not disco.exists()  # nada foi criado no lugar dele

    guardado.rename(disco)  # ligado de novo
    tarefa = copias.olhar(no_ar.programa)
    assert tarefa
    esperar(no_ar, tarefa)
    assert len(nomes(destino)) == 1
    with no_ar.banco() as con:
        assert copia.situacao(con, no_ar.pasta)["estado"] == "em_dia"
    assert copias.olhar(no_ar.programa) is None  # já copiou hoje


def esperar(no_ar, tarefa):
    for _ in range(200):
        t = no_ar.programa.tarefas.ver(tarefa)
        if t["situacao"] != "andando":
            assert t["situacao"] == "pronta", t["erro"]
            return t["resultado"]
        time.sleep(0.05)
    raise AssertionError("o trabalho não terminou")


def test_pasta_de_mesmo_nome_em_outro_disco_nao_serve(con, pasta, destino, monkeypatch):
    """Com o disco externo desligado, pode sobrar uma pasta vazia com o mesmo nome."""
    encher(con, pasta, provas=1)
    escolher(con, pasta, destino)
    preferencias.guardar(con, {"copia.montagem": "/media/disco-de-antes"})
    with pytest.raises(ErroDeUso) as erro:
        copia.copiar(con, pasta)
    assert erro.value.codigo == "indisponivel" and nomes(destino) == []


def test_no_docker_a_pasta_das_copias_continua_disponivel(con, pasta, destino, monkeypatch):
    """No Docker, a pasta escolhida no computador chega ligada sozinha: o ponto dela é ela mesma, e não o disco."""
    escolher(con, pasta, destino)
    preferencias.guardar(con, {"copia.montagem": str(destino.parent)})
    de_verdade = os.path.ismount
    monkeypatch.setattr(os.path, "ismount", lambda c: str(c) == str(destino) or de_verdade(c))
    assert pastas.disponivel(str(destino), preferencias.ler(con, "copia.montagem"))
    # Uma pasta vizinha com o começo do nome igual não é o mesmo disco.
    assert not pastas.disponivel(str(destino), str(destino)[:-1])
    assert not pastas.disponivel(str(destino), "")


def test_resto_de_copia_interrompida_e_limpo(con, pasta, destino):
    encher(con, pasta, provas=1)
    resto = destino / "copia-de-estudo-2026-01-01-000000.zip.parcial"
    resto.write_bytes(b"meia copia")
    ontem = agora().timestamp() - 86400
    os.utime(resto, (ontem, ontem))
    (destino / "outra-coisa.zip.parcial").write_bytes(b"de outro programa")
    # Mexido agora: é a cópia que outro programa está gravando na mesma pasta.
    (destino / "copia-de-estudo-2026-01-02-000000.zip.parcial").write_bytes(b"em andamento")
    feita = copia.criar(con, pasta, destino)
    assert nomes(destino) == sorted([feita["nome"], "outra-coisa.zip.parcial", "copia-de-estudo-2026-01-02-000000.zip.parcial"])


# Quando copiar e quando avisar


def test_frequencia(con, pasta, destino):
    encher(con, pasta, provas=1)
    assert not copia.esta_na_hora(con)  # sem pasta escolhida
    escolher(con, pasta, destino)
    assert copia.esta_na_hora(con)
    copia.copiar(con, pasta)
    hoje = agora()
    assert not copia.esta_na_hora(con, hoje)
    assert copia.esta_na_hora(con, hoje + timedelta(days=1))
    copia.configurar(con, pasta, {"frequencia": "semanal"})
    assert not copia.esta_na_hora(con, hoje + timedelta(days=6))
    assert copia.esta_na_hora(con, hoje + timedelta(days=7))
    copia.configurar(con, pasta, {"frequencia": "desligada"})
    assert not copia.esta_na_hora(con, hoje + timedelta(days=60))


def test_programa_vazio_nao_copia_sozinho(con, pasta, destino):
    """Um programa recém-instalado não enche a pasta de cópias sem nada."""
    escolher(con, pasta, destino)
    assert not copia.esta_na_hora(con)
    fabrica.prova(con, 1)
    assert copia.esta_na_hora(con)


@pytest.mark.parametrize("dias, estado", [(1, "em_dia"), (6, "em_dia"), (8, "atrasada")])
def test_situacao_pela_idade_da_ultima_boa(con, pasta, destino, dias, estado):
    encher(con, pasta, provas=1)
    escolher(con, pasta, destino)
    copia.copiar(con, pasta)
    assert copia.situacao(con, pasta, agora() + timedelta(days=dias))["estado"] == estado


def test_pasta_dos_dados_nao_serve_de_destino(con, pasta):
    for ruim in (pasta, pasta / "arquivos", "/nao/existe", "relativa", ""):
        with pytest.raises(ErroDeUso):
            copia.configurar(con, pasta, {"pasta": str(ruim)})
    assert preferencias.ler(con)["copia.pasta"] == ""


def test_sem_permissao_para_gravar(con, pasta, tmp_path):
    fechada = tmp_path / "fechada"
    fechada.mkdir(mode=0o500)
    with pytest.raises(ErroDeUso, match="não consegue gravar"):
        copia.configurar(con, pasta, {"pasta": str(fechada)})


def test_reconhece_pasta_sincronizada(tmp_path):
    for nome, servico in (("Dropbox", "Dropbox"), ("OneDrive", "OneDrive"), ("Meu Drive", "Google Drive"), ("Comum", None)):
        alvo = tmp_path / nome / "estudo"
        alvo.mkdir(parents=True)
        assert pastas.servico_de_sincronizacao(alvo) == servico


def test_dados_danificados_abrem_o_programa_vazio_e_aceitam_a_copia(con, pasta, destino):
    """O pior caso: o arquivo dos dados estragou. O programa abre e deixa restaurar."""
    encher(con, pasta)
    feita = copia.criar(con, pasta, destino)
    antes = tudo(con)
    con.close()
    (pasta / banco.NOME_DO_BANCO).write_bytes(b"lixo no lugar dos dados" * 4000)
    for resto in ("-wal", "-shm"):
        Path(f"{pasta / banco.NOME_DO_BANCO}{resto}").unlink(missing_ok=True)
    ligado = NoAr(pasta)
    try:
        assert "danificados" in ligado.programa.avisos[0]
        with ligado.banco() as vazia:
            arquivos.limpar_sobras(pasta, vazia)
        assert len(list((pasta / "arquivos").glob("*/*"))) == 6  # as imagens continuam
        esperar(ligado, copias.preparar(ligado.programa, feita["arquivo"]))
        pronta = ligado.programa.restauracao
        esperar(ligado, copias.restaurar(ligado.programa, pronta["id"], "RESTAURAR", pronta["perdas"]))
        with ligado.banco() as volta:
            assert tudo(volta) == antes
    finally:
        ligado.desligar()
    assert list((pasta / "antes-de-restaurar").glob("dados-com-defeito-*.sqlite"))


# Exportar


@pytest.mark.criterio("copia-de-seguranca.md", 9)
def test_uma_linha_por_questao_e_por_resposta(con, pasta, tmp_path):
    codigos = encher(con, pasta)
    with gravacao(con):
        con.execute("UPDATE questao SET enunciado = '=1+1 é uma conta?' WHERE codigo = ?", (codigos[2],))
        con.execute("UPDATE questao SET enunciado = '#N/A' WHERE codigo = ?", (codigos[3],))
        con.execute("UPDATE questao SET enunciado = ? WHERE codigo = ?", ("palavra " * 6000, codigos[4]))
        con.execute("UPDATE questao SET enunciado = ? WHERE codigo = ?", ("com **negrito**\x0b e linha\nnova", codigos[5]))
    arquivo = tmp_path / "saida.xlsx"
    assert exportacao.exportar(con, arquivo, lambda *_: None) == {"questoes": 30, "respostas": 50}
    lida = openpyxl.load_workbook(arquivo)
    assert lida.sheetnames == ["Questões", "Respostas"]
    questoes = list(lida["Questões"].iter_rows(values_only=True))
    respondidas = list(lida["Respostas"].iter_rows(values_only=True))
    assert len(questoes) == 31 and len(respondidas) == 51
    titulos = {nome: i for i, nome in enumerate(questoes[0])}
    linha = questoes[1]
    assert linha[titulos["Código"]] == codigos[0] and linha[titulos["Prova"]] == "Prova 0"
    assert linha[titulos["Matéria"]] == "Direito Inventado"
    assert linha[titulos["Assunto"]] == "Atos de fantasia > Anulação"
    assert linha[titulos["Anotação"]] == "Rever a cor da bandeira"
    enunciados = [q[titulos["Enunciado"]] for q in questoes[1:]]
    assert enunciados[2] == "=1+1 é uma conta?"
    assert lida["Questões"].cell(4, titulos["Enunciado"] + 1).data_type == "s"  # texto, não conta
    assert enunciados[3] == "#N/A"
    assert len(enunciados[4]) <= 32767 and enunciados[4].endswith("limite da planilha]")
    assert enunciados[5] == "com negrito e linha\nnova"
    assert isinstance(respondidas[1][0], datetime) and respondidas[1][1] == codigos[0]


def test_exportar_so_uma_das_partes(con, pasta, tmp_path):
    encher(con, pasta, provas=1)
    exportacao.exportar(con, tmp_path / "r.xlsx", lambda *_: None, questoes=False)
    assert openpyxl.load_workbook(tmp_path / "r.xlsx").sheetnames == ["Respostas"]
    with pytest.raises(ErroDeUso):
        exportacao.exportar(con, tmp_path / "n.xlsx", lambda *_: None, False, False)


# Telas


@pytest.fixture
def com_dados(no_ar, destino):
    """Programa com 3 provas, 50 respostas e uma cópia feita ontem, antes de mais 10 respostas."""
    with no_ar.banco() as con:
        codigos = encher(con, no_ar.pasta)
        escolher(con, no_ar.pasta, destino)
        copia.copiar(con, no_ar.pasta)
        for c in codigos[:10]:
            respostas.registrar(con, c, "A", origem="caderno")
    return no_ar


def quantas_respostas(no_ar):
    with no_ar.banco() as con:
        return con.execute("SELECT count(*) FROM resposta").fetchone()[0]


def confirmar_restauracao(tela):
    caixa = tela.get_by_role("dialog", name="Restaurar esta cópia?")
    caixa.get_by_label("Para confirmar, digite RESTAURAR").fill("restaurar")
    caixa.get_by_role("button", name="Restaurar").click()
    with tela.expect_navigation():
        tela.get_by_role("dialog", name="Cópia restaurada").get_by_role("button", name="Continuar").click()
    tela.get_by_role("heading", name="Cópia de segurança", exact=True).wait_for()


@pytest.mark.criterio("copia-de-seguranca.md", 2)
@pytest.mark.criterio("copia-de-seguranca.md", 3)
def test_restaurar_e_voltar_atras_pela_tela(tela, com_dados):
    tela.ir("preferencias/copia")
    tela.get_by_role("list", name="Cópias na pasta").get_by_role("button", name="Restaurar").click()
    caixa = tela.get_by_role("dialog", name="Restaurar esta cópia?")
    assert caixa.locator("[data-perdas]").inner_text() == "10 respostas serão perdidas"
    assert caixa.get_by_role("row", name="Respostas 60 50").is_visible()
    # A palavra errada não passa.
    caixa.get_by_label("Para confirmar, digite RESTAURAR").fill("sim")
    caixa.get_by_role("button", name="Restaurar").click()
    assert caixa.is_visible() and quantas_respostas(com_dados) == 60
    confirmar_restauracao(tela)
    assert quantas_respostas(com_dados) == 50

    tela.get_by_role("list", name="Guardadas antes de uma restauração").get_by_role("button", name="Restaurar").click()
    confirmar_restauracao(tela)
    assert quantas_respostas(com_dados) == 60


@pytest.mark.criterio("copia-de-seguranca.md", 4)
def test_danificada_na_lista_sem_botao_de_restaurar(tela, com_dados, destino):
    (boa,) = destino.iterdir()
    (destino / "copia-de-estudo-2026-01-02-100000.zip").write_bytes(boa.read_bytes()[: boa.stat().st_size // 2])
    tela.ir("preferencias/copia")
    linha = tela.locator("[data-situacao=danificada]")
    linha.get_by_text("cortado ou danificado").wait_for()
    assert linha.get_by_role("button").count() == 0
    assert tela.locator("[data-situacao=boa]").get_by_role("button", name="Restaurar").count() == 1


@pytest.mark.criterio("copia-de-seguranca.md", 8)
def test_aviso_no_inicio_quando_a_copia_tem_8_dias(tela, com_dados):
    tela.ir("inicio")
    tela.locator("[data-bloco=sequencia]").wait_for()
    assert tela.locator("[data-copia]").count() == 0
    with com_dados.banco() as con:
        boa = preferencias.ler(con, "copia.ultima_boa")
        preferencias.guardar(con, {"copia.ultima_boa": {**boa, "data": carimbo(agora() - timedelta(days=8))}})
    tela.reload()
    tela.locator("[data-copia=atrasada]").get_by_text("há mais de 7 dias").wait_for()
    # O menu também mostra, em qualquer tela.
    tela.locator("[data-item=preferencias]").get_by_text("precisa de atenção").wait_for(state="attached")
    tela.get_by_role("link", name="Abrir a cópia de segurança").click()
    tela.locator("[data-estado=atrasada]").wait_for()
    tela.get_by_role("button", name="Copiar agora").click()
    tela.locator("[data-estado=em_dia]").wait_for()


def test_primeiro_uso_convida_a_escolher_a_pasta(tela, no_ar, tmp_path, monkeypatch):
    (tmp_path / "casa" / "Documentos").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path / "casa"))
    with no_ar.banco() as con:
        fabrica.prova(con, 3)
    tela.ir("inicio")
    tela.get_by_role("link", name="Escolher a pasta").click()
    tela.get_by_role("button", name="Escolher a pasta").first.click()
    caixa = tela.get_by_role("dialog", name="Onde guardar as cópias?")
    # Só com o teclado: entrar em Documentos, criar uma pasta e usar.
    caixa.get_by_role("button", name="Abrir a pasta Documentos").focus()
    tela.keyboard.press("Enter")
    caixa.get_by_role("status").get_by_text(str(tmp_path / "casa" / "Documentos")).wait_for()
    caixa.get_by_role("button", name="Nova pasta aqui").press("Enter")
    tela.keyboard.type("Cópias do estudo")
    tela.keyboard.press("Enter")
    nova = tmp_path / "casa" / "Documentos" / "Cópias do estudo"
    caixa.get_by_role("status").get_by_text(str(nova)).wait_for()
    caixa.get_by_role("button", name="Usar esta pasta").press("Enter")
    # A primeira cópia é feita na hora.
    tela.locator("[data-estado=em_dia]").wait_for()
    assert len(nomes(nova)) == 1


@pytest.mark.criterio("copia-de-seguranca.md", 6)
def test_disco_cheio_aparece_na_tela(tela, com_dados, destino, monkeypatch):
    def cheio(*_):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(copia, "_escrever", cheio)
    antes = nomes(destino)
    tela.ir("preferencias/copia")
    tela.get_by_role("button", name="Copiar agora").click()
    erro = tela.get_by_role("dialog", name="Não deu certo")
    erro.get_by_text("Não há espaço livre na pasta das cópias.").wait_for()
    erro.get_by_role("button", name="Entendi").click()
    tela.locator("[data-estado=falhou]").wait_for()
    assert nomes(destino) == antes
    tela.ir("inicio")
    tela.locator("[data-copia=falhou]").get_by_text("Não há espaço livre").wait_for()


@pytest.mark.criterio("copia-de-seguranca.md", 7)
def test_disco_desligado_aparece_na_tela(tela, com_dados, destino):
    with com_dados.banco() as con:
        boa = preferencias.ler(con, "copia.ultima_boa")
        preferencias.guardar(con, {"copia.ultima_boa": {**boa, "data": carimbo(agora() - timedelta(days=2))}})
    destino.parent.rename(destino.parent.with_name("gaveta"))
    tela.ir("inicio")
    tela.locator("[data-copia=indisponivel]").get_by_text("ligue o disco").wait_for()
    tela.ir("preferencias/copia")
    tela.locator("[data-estado=indisponivel]").wait_for()


def test_avisos_de_senha_e_de_sincronizacao(tela, com_dados, tmp_path):
    nuvem = tmp_path / "Dropbox" / "cópias"
    nuvem.mkdir(parents=True)
    with com_dados.banco() as con:
        escolher(con, com_dados.pasta, nuvem)
    tela.ir("preferencias/copia")
    tela.get_by_text("A cópia não tem senha").wait_for()
    tela.locator("[data-sincronizada]").get_by_text("seus dados saem deste computador").wait_for()


def test_preferencias_da_copia_ficam_guardadas(tela, com_dados):
    tela.ir("preferencias/copia")
    tela.get_by_label("Toda semana").check()
    tela.get_by_label("Quantas guardar").fill("4")
    tela.get_by_label("Quantas guardar").press("Tab")
    tela.get_by_label("Incluir os arquivos originais").uncheck()
    tela.wait_for_timeout(200)
    tela.reload()
    tela.get_by_role("heading", name="Cópia automática").wait_for()
    assert tela.get_by_label("Toda semana").is_checked()
    assert tela.get_by_label("Quantas guardar").input_value() == "4"
    assert not tela.get_by_label("Incluir os arquivos originais").is_checked()


@pytest.mark.criterio("copia-de-seguranca.md", 9)
def test_exportar_pela_tela(tela, com_dados, tmp_path):
    tela.ir("preferencias/copia")
    with tela.expect_download() as baixado:
        tela.get_by_role("button", name="Exportar").click()
    arquivo = tmp_path / baixado.value.suggested_filename
    assert arquivo.name.startswith("questoes-e-respostas-") and arquivo.suffix == ".xlsx"
    baixado.value.save_as(arquivo)
    lida = openpyxl.load_workbook(arquivo)
    assert [lida[n].max_row for n in lida.sheetnames] == [31, 61]


def test_restaurar_de_outro_arquivo(tela, com_dados, tmp_path):
    with com_dados.banco() as con:
        longe = tmp_path / "Baixados"
        longe.mkdir()
        copia.criar(con, com_dados.pasta, longe)
    tela.ir("preferencias/copia")
    tela.get_by_role("button", name="Escolher outro arquivo").click()
    caixa = tela.get_by_role("dialog", name="Escolher uma cópia")
    caixa.get_by_role("status").get_by_text("cópias").wait_for()
    for passo in ("Subir um nível", "Subir um nível", "Abrir a pasta Baixados"):
        caixa.get_by_role("button", name=passo).click()
    caixa.locator("[data-arquivo]").click()
    tela.get_by_role("dialog", name="Restaurar esta cópia?").get_by_text("Nenhum item será perdido.").wait_for()


def test_ninguem_usa_os_dados_durante_a_troca(com_dados):
    with com_dados.programa.exclusivo():
        with pytest.raises(ErroDeUso, match="restaurando uma cópia"):
            with com_dados.programa.conexao():
                pass


def test_no_celular_mostra_so_a_situacao(tela, com_dados):
    tela.set_viewport_size({"width": 390, "height": 780})
    tela.ir("preferencias/copia")
    tela.locator("[data-estado=em_dia]").wait_for()
    assert tela.get_by_role("heading", name="Situação").is_visible()
    assert not tela.get_by_role("heading", name="Restaurar", exact=True).is_visible()
    assert tela.evaluate("document.documentElement.scrollWidth <= innerWidth")
