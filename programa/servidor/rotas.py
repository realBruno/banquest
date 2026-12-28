"""Endereços que as telas usam. Cada um só repassa para as regras."""

import threading

from programa import produto
from programa.regras import (
    anki, aparelhos, arquivos, arvore, busca, cadernos, classificacao, classificar_todas, copia, espacada, estatisticas, favoritas, filtro, gabarito, importacao, lote,
    pastas, pecas, planilha, preferencias, provas, questoes, raio_x, reportes, resolucao, revisao, simulados,
)
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.servidor import copias
from programa.servidor.aplicacao import Arquivo, Conteudo, enderecos_na_rede, rota, so_no_computador


def sem_dados(funcao):
    """Marca endereços que respondem mesmo durante a restauração."""
    funcao.sem_dados = True
    return funcao


# Geral


@rota("GET", "/api/estado")
def estado(p):
    um = lambda sql: p.con.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "nome": produto.NOME,
        "pasta": str(p.pasta),
        "preferencias": preferencias.ler(p.con),
        "avisos": p.programa.avisos,
        "copia_precisa_de_atencao": copia.situacao(p.con, p.pasta)["precisa_de_atencao"],
        "totais": {
            "provas": um("SELECT count(*) FROM prova WHERE excluida_em IS NULL"),
            "questoes": um("SELECT count(*) FROM questao WHERE oculta = 0"),
            "sem_materia": um("SELECT count(*) FROM questao WHERE oculta = 0 AND no IS NULL"),
            "so_materia": um(
                "SELECT count(*) FROM questao WHERE oculta = 0 AND no IN (SELECT id FROM no WHERE pai IS NULL)"
            ),
            "nos": um("SELECT count(*) FROM no"),
            "rascunhos": um("SELECT count(*) FROM importacao"),
            "lixeira": um("SELECT (SELECT count(*) FROM prova WHERE excluida_em IS NOT NULL)"
                          " + (SELECT count(*) FROM caderno WHERE excluido_em IS NOT NULL)"
                          " + (SELECT count(*) FROM grupo WHERE excluido_em IS NOT NULL)"),
            "cadernos": um("SELECT count(*) FROM caderno WHERE excluido_em IS NULL"),
            "pendentes": um(f"SELECT count(*) FROM ({revisao.PENDENTES})"),
            "revisar_hoje": espacada.para_hoje(p.con),
            "simulado_aberto": um("SELECT count(*) FROM tentativa WHERE entregue_em IS NULL"),
            "reportadas": reportes.quantos(p.con),
        },
        "no_celular": p.da_rede,
        # A tela só pergunta por pedidos de acesso (/api/contato) enquanto o acesso pelo celular está ligado.
        "celular_ligado": p.programa.rede is not None,
        "pode_desligar": not p.da_rede and not p.programa.no_conteiner,
    }


@rota("POST", "/api/contato")
@sem_dados
def contato(p):
    # O computador avisa quando um aparelho pede acesso (regras-gerais.md, "Uso pelo celular"). O aparelho só
    # confere se continua autorizado.
    return {} if p.da_rede else {"pedidos_de_acesso": len(p.programa.pedidos_de_acesso.esperando())}


@rota("POST", "/api/desligar")
@sem_dados
@so_no_computador
def desligar(p):
    """Fechar a aba não desliga o programa: isto desliga."""
    if p.programa.no_conteiner:
        raise ErroDeUso("Aqui, quem desliga o programa é o Docker.", fazer="Use o comando docker compose stop.", codigo="no_conteiner")
    if p.programa.tarefas.andando():
        raise ErroDeUso("Há um trabalho em andamento.", preservado="O programa continua ligado.",
                        fazer="Espere terminar, ou cancele, e tente de novo.", codigo="ocupado")  # fmt: skip
    threading.Timer(0.3, p.programa.desligamento.set).start()  # depois de responder à tela
    return {}


@rota("GET", "/api/tarefas/{id}")
@sem_dados
def tarefa(p):
    encontrada = p.programa.tarefas.ver(p.numero("id"))
    if not encontrada:
        raise NaoEncontrado("Este trabalho")
    return encontrada


@rota("POST", "/api/tarefas/{id}/cancelar")
@sem_dados
def cancelar_tarefa(p):
    encontrada = p.programa.tarefas.cancelar(p.numero("id"))
    if not encontrada:
        raise NaoEncontrado("Este trabalho")
    return encontrada


# Uso pelo celular na rede de casa (regras-gerais.md). Só o computador liga, autoriza e remove.


def _celular(p):
    ligado = preferencias.ler(p.con, "celular.ligado")
    porta = preferencias.ler(p.con, "celular.porta")
    return {
        "ligado": ligado,
        "porta": porta,
        "no_ar": p.programa.rede is not None,
        "rede_do_docker": p.programa.rede_do_docker,
        "enderecos": [f"http://{ip}:{porta}/" for ip in enderecos_na_rede()] if ligado else [],
        "pedidos": p.programa.pedidos_de_acesso.esperando() if ligado else [],
        "aparelhos": aparelhos.listar(p.con),
    }


@rota("GET", "/api/celular")
@so_no_computador
def ver_celular(p):
    return _celular(p)


@rota("PUT", "/api/celular")
@so_no_computador
def configurar_celular(p):
    d = p.json
    ligado = d.get("ligado")
    if type(ligado) is not bool:
        raise ErroDeUso("O pedido chegou incompleto.", fazer="Tente de novo.", codigo="pedido")
    porta = d.get("porta", preferencias.ler(p.con, "celular.porta"))
    preferencias.validar("celular.porta", porta)
    if ligado:
        p.programa.ligar_rede(porta)  # porta ocupada: avisa, e a preferência fica como estava
    else:
        p.programa.desligar_rede()
    preferencias.guardar(p.con, {"celular.ligado": ligado, "celular.porta": porta})
    return _celular(p)


@rota("POST", "/api/celular/pedidos/{id}/autorizar")
@so_no_computador
def autorizar_aparelho(p):
    autorizado = p.programa.pedidos_de_acesso.confirmar(p.con, p.numero("id"), p.json.get("codigo"))
    return _celular(p) | {"autorizado": autorizado["nome"]}


@rota("POST", "/api/celular/pedidos/{id}/recusar")
@so_no_computador
def recusar_aparelho(p):
    p.programa.pedidos_de_acesso.recusar(p.numero("id"))
    return _celular(p)


@rota("DELETE", "/api/celular/aparelhos/{id}")
@so_no_computador
def remover_aparelho(p):
    aparelhos.remover(p.con, p.numero("id"))
    return _celular(p)


@rota("PUT", "/api/preferencias")
def guardar_preferencias(p):
    aceitas = {c: v for c, v in p.json.items() if not c.startswith(("copia.", "celular."))}
    preferencias.guardar(p.con, aceitas)
    return preferencias.ler(p.con)


# Imagens e arquivos


@rota("GET", "/arquivos/{nome}")
def abrir_imagem(p):
    return Arquivo(arquivos.caminho(p.pasta, p.texto("nome")), guardar=True)


@rota("POST", "/api/imagens")
def enviar_imagem(p):
    with p.programa.trava_arquivos:
        return {"arquivo": arquivos.guardar_imagem(p.pasta, p.corpo), "descricao": ""}


# Provas e lixeira


@rota("GET", "/api/provas")
def listar_provas(p):
    return provas.listar(p.con, p.consulta("busca"), p.consulta_numero("pular", 0))


@rota("GET", "/api/provas/sugestoes")
def sugestoes(p):
    return provas.sugestoes(p.con)


@rota("GET", "/api/provas/{id}")
def ver_prova(p):
    return provas.pagina(p.con, p.numero("id")) | {"pecas": pecas.da_prova(p.con, p.numero("id"))}


# Peças de prova: blocos comuns gravados como provas separadas (PLANO.md, etapa 8, parte 1)


@rota("GET", "/api/pecas")
def sugestoes_de_pecas(p):
    return pecas.sugestoes(p.con)


@rota("POST", "/api/pecas/juntar")
def juntar_pecas(p):
    return pecas.juntar(p.con, p.json.get("pares"))


@rota("POST", "/api/pecas/separar")
def separar_pecas(p):
    return pecas.separar(p.con, p.json.get("pares"))


@rota("GET", "/api/provas/{id}/pecas")
def pecas_candidatas(p):
    return pecas.candidatas(p.con, p.numero("id"))


@rota("PUT", "/api/provas/{id}")
def editar_prova(p):
    return provas.editar(p.con, p.numero("id"), p.json)


@rota("DELETE", "/api/provas/{id}")
def excluir_prova(p):
    provas.excluir(p.con, p.numero("id"))


@rota("POST", "/api/provas/{id}/restaurar")
def restaurar_prova(p):
    provas.restaurar(p.con, p.numero("id"))


@rota("POST", "/api/provas/{id}/apagar")
def apagar_prova(p):
    dados = p.json
    return provas.apagar_de_vez(p.con, p.numero("id"), dados.get("confirmacao"), dados.get("informado") or {})


@rota("GET", "/api/provas/{id}/arquivos/{arquivo}")
def abrir_original(p):
    linha = p.con.execute(
        "SELECT * FROM prova_arquivo WHERE id = ? AND prova = ?", (p.numero("arquivo"), p.numero("id"))
    ).fetchone()
    if not linha:
        raise NaoEncontrado("Este arquivo")
    return Arquivo(arquivos.caminho(p.pasta, linha["arquivo"]), nome=linha["nome"])


@rota("GET", "/api/lixeira")
def ver_lixeira(p):
    return {"provas": provas.lixeira(p.con), "cadernos": cadernos.na_lixeira(p.con), "grupos": favoritas.na_lixeira(p.con),
            "dias": provas.DIAS_NA_LIXEIRA, "palavra": provas.PALAVRA_APAGAR}


# Árvore


def _arvore_mudou(p, registro, **extra):
    """Guarda o registro para desfazer e devolve a árvore nova."""
    if registro:
        p.programa.arvore_desfazer.append((p.json.get("sessao"), registro))
        del p.programa.arvore_desfazer[:-200]
    return {"nos": arvore.ler(p.con), "descricao": registro["descricao"] if registro else "", **extra}


@rota("GET", "/api/arvore")
def ver_arvore(p):
    return {"nos": arvore.ler(p.con), "ordem": preferencias.ler(p.con, "ordem_arvore")}


@rota("GET", "/api/arvore/{id}")
def ver_no(p):
    return arvore.pagina(p.con, p.numero("id"))


@rota("GET", "/api/arvore/{id}/impacto")
def ver_impacto(p):
    return arvore.impacto(p.con, p.numero("id"))


@rota("POST", "/api/arvore")
def criar_no(p):
    novo, registro = arvore.criar(p.con, p.json.get("nome"), p.json.get("pai"))
    return _arvore_mudou(p, registro, no=novo)


@rota("POST", "/api/arvore/{id}/renomear")
def renomear_no(p):
    return _arvore_mudou(p, arvore.renomear(p.con, p.numero("id"), p.json.get("nome")), no=p.numero("id"))


@rota("POST", "/api/arvore/{id}/mover")
def mover_no(p):
    return _arvore_mudou(p, arvore.mover(p.con, p.numero("id"), p.json.get("destino")), no=p.numero("id"))


@rota("POST", "/api/arvore/{id}/ordem")
def reordenar_no(p):
    passo = -1 if p.json.get("passo") == -1 else 1
    return _arvore_mudou(p, arvore.reordenar(p.con, p.numero("id"), passo), no=p.numero("id"))


@rota("POST", "/api/arvore/{id}/unir")
def unir_no(p):
    return _arvore_mudou(p, arvore.unir(p.con, p.numero("id"), p.json.get("destino")), no=p.json.get("destino"))


@rota("POST", "/api/arvore/{id}/excluir")
def excluir_no(p):
    return _arvore_mudou(p, arvore.excluir(p.con, p.numero("id")))


@rota("PUT", "/api/arvore/{id}/nota")
def guardar_nota(p):
    return {"nota_em": arvore.guardar_nota(p.con, p.numero("id"), p.json.get("nota"))}


@rota("POST", "/api/arvore/colar/previa")
def previa_da_colagem(p):
    return arvore.previa_da_colagem(p.con, p.json.get("texto") or "", p.json.get("pai"))


@rota("POST", "/api/arvore/colar")
def colar_arvore(p):
    contas, registro = arvore.colar(p.con, p.json.get("texto") or "", p.json.get("pai"))
    return _arvore_mudou(p, registro, **contas)


@rota("POST", "/api/arvore/desfazer")
def desfazer_na_arvore(p):
    pilha = p.programa.arvore_desfazer
    sessao = p.json.get("sessao")
    if not any(s == sessao for s, _ in pilha):
        raise ErroDeUso("Não há nada para desfazer.", codigo="desfazer")
    if pilha[-1][0] != sessao:
        raise ErroDeUso(
            "A árvore foi mudada em outra janela depois disso.",
            preservado="A árvore continua como está.",
            fazer="Desfaça primeiro na outra janela.",
            codigo="desfazer",
        )
    registro = pilha[-1][1]
    arvore.desfazer(p.con, registro)
    pilha.pop()
    return {"nos": arvore.ler(p.con), "descricao": registro["descricao"], "restam": sum(s == sessao for s, _ in pilha)}


# Classificação


@rota("GET", "/api/fila")
def ver_fila(p):
    return classificacao.fila(
        p.con,
        p.consulta("recorte"),
        p.consulta_numero("prova", 0),
        p.consulta_numero("parte", 0),
        p.consulta("depois"),
        p.consulta_numero("limite", 1),
        p.consulta("completas") == "1",
        p.consulta("sugestoes") == "1",
    )


@rota("POST", "/api/classificacao")
def classificar(p):
    return {"anteriores": classificacao.classificar(p.con, p.json.get("questoes"), p.json.get("no"))}


@rota("POST", "/api/classificacao/aceitar-seguras")
def aceitar_sugestoes_seguras(p):
    programa, prova, parte = p.programa, p.json.get("prova"), p.json.get("parte")

    def trabalho(avisar):
        with programa.conexao() as con:
            return classificacao.aceitar_as_seguras(con, prova, parte, avisar)

    return {"tarefa": programa.tarefas.iniciar("sugestoes", trabalho), "total": classificacao.restam(p.con, "sem_materia", prova, parte)}


@rota("POST", "/api/classificacao/todas")
def classificar_todas_as_questoes(p):
    programa = p.programa

    def trabalho(avisar):
        palpites = classificar_todas.em_outro_processo(programa.pasta, avisar)
        with programa.conexao() as con:
            return classificar_todas.aplicar(con, palpites)

    return {"tarefa": programa.tarefas.iniciar("classificar_todas", trabalho)}


@rota("POST", "/api/classificacao/desfazer")
def desfazer_classificacao(p):
    return {"voltaram": classificacao.desfazer(p.con, p.json.get("anteriores"), p.json.get("no"))}


# Importação


@rota("GET", "/api/planilha-modelo")
def baixar_modelo(p):
    return Conteudo(planilha.modelo(), "planilha-modelo.xlsx")


@rota("GET", "/api/importacoes")
def listar_importacoes(p):
    return {"importacoes": importacao.listar(p.con)}


@rota("POST", "/api/importacoes")
def criar_importacao(p):
    dados = p.json
    return {"id": importacao.criar(p.con, dados.get("caminho"), dados.get("dados") or {}, dados.get("mesma"))}


@rota("GET", "/api/importacoes/{id}")
def abrir_importacao(p):
    return importacao.abrir(p.con, p.numero("id"))


@rota("DELETE", "/api/importacoes/{id}")
def descartar_importacao(p):
    importacao.descartar(p.con, p.numero("id"))


@rota("PUT", "/api/importacoes/{id}/dados")
def editar_dados_da_importacao(p):
    return importacao.editar_dados(p.con, p.numero("id"), p.json)


@rota("POST", "/api/importacoes/{id}/planilha")
def ler_planilha(p):
    with p.programa.trava_arquivos:
        importacao.ler_planilha(p.con, p.pasta, p.numero("id"), p.corpo, p.nome_do_arquivo())
    return importacao.abrir(p.con, p.numero("id"))


# PDF da prova e do gabarito (etapa 3)


@rota("POST", "/api/importacoes/{id}/arquivos/{papel}")
def escolher_arquivo_da_importacao(p):
    with p.programa.trava_arquivos:
        return importacao.escolher_arquivo(
            p.con, p.pasta, p.numero("id"), p.texto("papel"), p.corpo, p.nome_do_arquivo(), p.consulta("versao")
        )


@rota("PUT", "/api/importacoes/{id}/arquivos/{papel}")
def mudar_versao_do_arquivo(p):
    importacao.mudar_versao(p.con, p.numero("id"), p.texto("papel"), p.json.get("versao"))
    return importacao.abrir(p.con, p.numero("id"))


@rota("GET", "/api/importacoes/{id}/arquivos/{papel}")
def abrir_arquivo_da_importacao(p):
    achado, _ = importacao.arquivo_do_papel(p.con, p.pasta, p.numero("id"), p.texto("papel"))
    return Arquivo(arquivos.caminho(p.pasta, achado["arquivo"]), nome=achado["nome"])


@rota("POST", "/api/importacoes/{id}/ler")
def ler_pdf(p):
    programa, imp = p.programa, p.numero("id")

    def trabalho(avisar):
        with programa.trava_arquivos, programa.conexao() as con:
            return importacao.ler_pdf(con, programa.pasta, imp, avisar)

    return {"tarefa": programa.tarefas.iniciar("leitura", trabalho)}


# Várias provas de uma vez (PLANO.md, etapa 8, parte 2)


def _lote(p):
    """O lote, sem a marca de "lendo" que ficou de uma leitura interrompida (programa fechado no meio)."""
    vista = lote.vista(p.con)
    if vista["lendo"] and not any(t["nome"] == "leitura" for t in p.programa.tarefas.andando()):
        lote.terminar_leitura(p.con)
        vista = lote.vista(p.con)
    return vista


@rota("GET", "/api/lote")
def ver_lote(p):
    return _lote(p)


@rota("POST", "/api/lote/arquivos")
def acrescentar_ao_lote(p):
    with p.programa.trava_arquivos:
        return lote.acrescentar(p.con, p.pasta, p.corpo, p.nome_do_arquivo(), p.consulta("origem"))


@rota("PUT", "/api/lote/arquivos/{id}")
def mudar_no_lote(p):
    d = p.json
    if "papel" in d:
        return lote.mudar_papel(p.con, p.pasta, p.numero("id"), d["papel"])
    return lote.editar(p.con, p.numero("id"), d)


@rota("DELETE", "/api/lote/arquivos/{id}")
def tirar_do_lote(p):
    return lote.tirar(p.con, p.numero("id"), descartar=p.consulta("descartar") == "1")


@rota("POST", "/api/lote/arquivos/{id}/completar")
def completar_no_lote(p):
    return lote.completar(p.con, p.numero("id"))


@rota("POST", "/api/lote/arquivos/{id}/resumo")
def resumo_no_lote(p):
    return lote.resumo_para_gravar(p.con, p.numero("id"))


@rota("POST", "/api/lote/arquivos/{id}/gravar")
def gravar_do_lote(p):
    return lote.gravar(p.con, p.numero("id"), p.json.get("gabarito"))


@rota("POST", "/api/lote/preencher")
def preencher_o_lote(p):
    return lote.preencher(p.con, p.json.get("campo"), p.json.get("valor"))


@rota("POST", "/api/lote/ler")
def ler_o_lote(p):
    programa = p.programa
    _lote(p)
    numeros = lote.comecar_leitura(p.con)

    def trabalho(avisar):
        with programa.conexao() as con:
            return lote.ler(con, programa.pasta, numeros, avisar, programa.trava_arquivos)

    try:
        return {"tarefa": programa.tarefas.iniciar("leitura", trabalho), "provas": len(numeros)}
    except ErroDeUso:
        lote.terminar_leitura(p.con)
        raise


@rota("DELETE", "/api/lote")
def esvaziar_o_lote(p):
    return lote.esvaziar(p.con)


@rota("POST", "/api/importacoes/{id}/digitar")
def digitar_com_a_pagina(p):
    importacao.para_digitacao(p.con, p.numero("id"))
    return importacao.abrir(p.con, p.numero("id"))


@rota("GET", "/api/importacoes/{id}/paginas/{papel}/{n}")
def pagina_da_importacao(p):
    largura = min(max(p.consulta_numero("largura", 900), 300), 1800)
    png = importacao.pagina(p.con, p.pasta, p.numero("id"), p.texto("papel"), p.numero("n"), largura)
    return Conteudo(png, "pagina.png", baixar=False)


@rota("POST", "/api/importacoes/{id}/recorte")
def recortar_da_pagina(p):
    d = p.json
    pagina = d.get("pagina")
    with p.programa.trava_arquivos:
        return importacao.recortar(
            p.con, p.pasta, p.numero("id"), d.get("papel") or "prova", pagina if isinstance(pagina, int) else 0, d.get("retangulo")
        )


@rota("GET", "/api/importacoes/{id}/gabarito/versoes")
def versoes_do_gabarito(p):
    return importacao.versoes_do_gabarito(p.con, p.pasta, p.numero("id"))


@rota("POST", "/api/importacoes/{id}/questoes")
def incluir_questao(p):
    return importacao.incluir(p.con, p.numero("id"), p.json.get("numero"))


@rota("PUT", "/api/importacoes/{id}/questoes/{item}")
def guardar_questao_do_rascunho(p):
    d = p.json
    return importacao.guardar_questao(
        p.con, p.numero("id"), p.numero("item"), d.get("dados"), d.get("confirmada"), d.get("descartada")
    )


@rota("POST", "/api/importacoes/{id}/questoes/{item}/juntar")
def juntar_questao(p):
    return importacao.juntar(p.con, p.numero("id"), p.numero("item"))


@rota("GET", "/api/importacoes/{id}/questoes/{item}/linhas")
def linhas_da_questao(p):
    q = importacao._item(p.con, p.numero("id"), p.numero("item"))
    return {"linhas": [{"lugar": lugar, "texto": texto} for lugar, texto in importacao.linhas_para_dividir(q)]}


@rota("POST", "/api/importacoes/{id}/questoes/{item}/dividir")
def dividir_questao(p):
    return importacao.dividir(p.con, p.numero("id"), p.numero("item"), p.json.get("corte") or 0)


@rota("PUT", "/api/importacoes/{id}/questoes/{item}/repetida")
def decidir_repetida(p):
    importacao.decidir_repetida(p.con, p.numero("id"), p.numero("item"), p.json.get("codigo"), p.json.get("decisao"))


@rota("POST", "/api/importacoes/{id}/desfazer")
def desfazer_no_rascunho(p):
    return importacao.desfazer(p.con, p.numero("id"))


@rota("POST", "/api/importacoes/{id}/textos")
def ligar_texto(p):
    d = p.json
    if d.get("item"):
        return importacao.ligar_texto_a_uma(p.con, p.numero("id"), d["item"], d.get("conteudo"), d.get("imagens"))
    return importacao.ligar_texto(
        p.con, p.numero("id"), d.get("texto"), d.get("conteudo"), d.get("imagens"), d.get("de"), d.get("ate")
    )


@rota("PUT", "/api/importacoes/{id}/textos/{texto}")
def guardar_texto(p):
    importacao.guardar_texto(p.con, p.numero("id"), p.numero("texto"), p.json.get("conteudo"), p.json.get("imagens"))


@rota("POST", "/api/importacoes/{id}/gabarito/comparar")
def comparar_gabarito_do_rascunho(p):
    return importacao.comparar_gabarito(p.con, p.numero("id"), p.json.get("texto"))


@rota("POST", "/api/importacoes/{id}/gabarito")
def aplicar_gabarito_no_rascunho(p):
    return importacao.aplicar_gabarito(p.con, p.numero("id"), p.json.get("texto"), p.json.get("situacao"))


@rota("POST", "/api/importacoes/{id}/resumo")
def resumo_da_importacao(p):
    return importacao.resumo(p.con, p.numero("id"))


@rota("POST", "/api/importacoes/{id}/completar")
def completar_prova_existente(p):
    return importacao.completar(p.con, p.numero("id"), p.json.get("prova"))


@rota("POST", "/api/importacoes/{id}/gravar")
def gravar_importacao(p):
    return importacao.gravar(p.con, p.numero("id"), p.json.get("gabarito"))


# Questão gravada e gabarito da prova


@rota("GET", "/api/questoes/proprias")
def questoes_proprias(p):
    return questoes.proprias(p.con, p.consulta_numero("pular", 0))


@rota("GET", "/api/questoes/{codigo}")
def ver_questao(p):
    return questoes.carregar(p.con, p.numero("codigo"))


@rota("PUT", "/api/questoes/{codigo}")
def alterar_questao(p):
    return questoes.alterar(p.con, p.numero("codigo"), p.json)


@rota("DELETE", "/api/questoes/{codigo}")
def excluir_questao(p):
    questoes.excluir_propria(p.con, p.numero("codigo"))


@rota("POST", "/api/provas/{id}/gabarito/comparar")
def comparar_gabarito(p):
    return gabarito.comparar(p.con, p.numero("id"), p.json.get("texto"), p.json.get("parte"))


@rota("POST", "/api/provas/{id}/gabarito")
def aplicar_gabarito(p):
    d = p.json
    return gabarito.aplicar(p.con, p.numero("id"), d.get("texto"), d.get("situacao"), d.get("parte"))


# Cópia de segurança, restauração e exportação


@rota("GET", "/api/copia")
def ver_copia(p):
    andando = [t["id"] for t in p.programa.tarefas.andando() if t["nome"] == copias.TRABALHO]
    return {**copia.situacao(p.con, p.pasta), "tarefa": andando[0] if andando else None}


@rota("PUT", "/api/copia")
@so_no_computador
def configurar_copia(p):
    copia.configurar(p.con, p.pasta, p.json)
    return copia.situacao(p.con, p.pasta)


@rota("POST", "/api/copia")
@so_no_computador
def copiar_agora(p):
    return {"tarefa": copias.copiar(p.programa)}


@rota("GET", "/api/copia/lista")
@so_no_computador
def listar_copias(p):
    return {
        "copias": copia.listar(preferencias.ler(p.con, "copia.pasta")),
        "anteriores": copia.listar_anteriores(p.pasta),
    }


@rota("DELETE", "/api/copia/anteriores/{nome}")
@so_no_computador
def apagar_anterior(p):
    copia.apagar_anterior(p.pasta, p.texto("nome"))


@rota("POST", "/api/copia/preparar")
@so_no_computador
def preparar_restauracao(p):
    return {"tarefa": copias.preparar(p.programa, p.json.get("arquivo") or "")}


@rota("POST", "/api/copia/restaurar")
@so_no_computador
def restaurar_copia(p):
    d = p.json
    return {"tarefa": copias.restaurar(p.programa, d.get("id"), d.get("confirmacao"), d.get("informado"))}


@rota("GET", "/api/pastas")
@so_no_computador
def olhar_pasta(p):
    return pastas.olhar(p.consulta("caminho"), p.consulta("arquivos") == "1")


@rota("POST", "/api/pastas")
@so_no_computador
def criar_pasta(p):
    return {"caminho": pastas.criar(p.json.get("dentro"), p.json.get("nome"))}


@rota("POST", "/api/exportacao")
@so_no_computador
def exportar(p):
    d = p.json
    return {"tarefa": copias.exportar(p.programa, bool(d.get("questoes")), bool(d.get("respostas")))}


@rota("GET", "/api/exportacao")
@so_no_computador
def baixar_exportacao(p):
    if not p.programa.exportacao:
        raise NaoEncontrado("Esta planilha")
    caminho, nome = p.programa.exportacao
    return Arquivo(caminho, nome=nome)


# Cadernos e pastas de cadernos


@rota("GET", "/api/cadernos")
def lista_de_cadernos(p):
    return {"pastas": cadernos.listar_pastas(p.con), "atalhos": cadernos.atalhos(p.con),
            "recentes": cadernos.recentes(p.con), "organizacoes": cadernos.ORGANIZACOES}


@rota("GET", "/api/cadernos/destinos")
def destinos(p):
    return {"pastas": cadernos.todas_as_pastas(p.con), "inicial": cadernos.pasta_inicial(p.con)}


@rota("GET", "/api/cadernos/busca")
def buscar_cadernos(p):
    return {"cadernos": cadernos.buscar(p.con, p.consulta("texto"))}


@rota("POST", "/api/cadernos/desempenho")
def desempenho_dos_cadernos(p):
    d = p.json
    saida = {"cadernos": {}, "pastas": {}}
    for c in d.get("cadernos") or []:
        saida["cadernos"][c] = cadernos.desempenho(p.con, [c])
    for pasta in d.get("pastas") or []:
        saida["pastas"][pasta] = cadernos.desempenho_da_pasta(p.con, pasta)
    return saida


@rota("POST", "/api/cadernos/pastas")
def nova_pasta(p):
    return {"id": cadernos.criar_pasta(p.con, p.json.get("nome"), p.json.get("mae"))}


@rota("GET", "/api/cadernos/pastas/{id}")
def ver_pasta(p):
    pasta = p.numero("id")
    return cadernos.conteudo_da_pasta(p.con, pasta, p.consulta("ordem", "nome"))


@rota("POST", "/api/cadernos/pastas/{id}/renomear")
def renomear_pasta(p):
    cadernos.renomear_pasta(p.con, p.numero("id"), p.json.get("nome"))


@rota("GET", "/api/cadernos/pastas/{id}/impacto")
def impacto_da_pasta(p):
    return cadernos.impacto_da_pasta(p.con, p.numero("id")) | {"palavra": cadernos.PALAVRA_PASTA}


@rota("POST", "/api/cadernos/pastas/{id}/excluir")
def excluir_pasta(p):
    return cadernos.excluir_pasta(p.con, p.numero("id"), p.json.get("confirmacao"))


@rota("POST", "/api/cadernos/previa")
def previa_do_caderno(p):
    d = p.json
    return {"questoes": cadernos.contar_da_origem(p.con, d.get("origem"))}


@rota("POST", "/api/cadernos")
def novo_caderno(p):
    d = p.json
    return {"cadernos": cadernos.criar(p.con, d.get("nome"), d.get("origem"), d.get("pasta"), d.get("quantidade"),
                                       bool(d.get("sorteio")), d.get("organizacao"), bool(d.get("serie")))}


@rota("POST", "/api/cadernos/unir")
def unir_cadernos(p):
    d = p.json
    return {"caderno": cadernos.unir(p.con, d.get("cadernos") or [], d.get("nome"), d.get("pasta"),
                                     bool(d.get("importar_respostas")), bool(d.get("excluir_originais")))}


@rota("POST", "/api/cadernos/da-pasta/previa")
def previa_da_pasta(p):
    d = p.json
    return {"questoes": cadernos.previa_da_pasta(p.con, d.get("incluir") or {}, d.get("remover") or {})}


@rota("POST", "/api/cadernos/da-pasta")
def caderno_da_pasta(p):
    d = p.json
    return {"cadernos": cadernos.da_pasta(p.con, d.get("nome"), d.get("incluir") or {}, d.get("remover") or {},
                                          d.get("pasta"), d.get("quantidade"), bool(d.get("sorteio")), bool(d.get("serie")))}


@rota("POST", "/api/cadernos/mover")
def mover_cadernos(p):
    cadernos.mover(p.con, p.json.get("cadernos") or [], p.json.get("pasta"))


@rota("POST", "/api/cadernos/excluir")
def excluir_cadernos(p):
    cadernos.excluir(p.con, p.json.get("cadernos") or [])


@rota("GET", "/api/cadernos/{id}")
def abrir_caderno(p):
    return resolucao.abrir(p.con, p.numero("id"))


@rota("GET", "/api/cadernos/{id}/dados")
def dados_do_caderno(p):
    return cadernos.dados(p.con, p.numero("id"))


@rota("POST", "/api/cadernos/{id}/renomear")
def renomear_caderno(p):
    cadernos.renomear(p.con, p.numero("id"), p.json.get("nome"))


@rota("POST", "/api/cadernos/{id}/atalho")
def atalho_do_caderno(p):
    cadernos.ligar_atalho(p.con, p.numero("id"), bool(p.json.get("ligado", True)))


@rota("PUT", "/api/cadernos/{id}/lugar")
def lugar_no_caderno(p):
    resolucao.guardar_lugar(p.con, p.numero("id"), p.json.get("questao"), p.json.get("tempo"))


@rota("POST", "/api/cadernos/{id}/zerar-tempo")
def zerar_tempo(p):
    resolucao.zerar_tempo(p.con, p.numero("id"))


@rota("GET", "/api/cadernos/{id}/questoes/{codigo}")
def questao_do_caderno(p):
    return resolucao.questao(p.con, p.numero("codigo"), p.numero("id"))


@rota("POST", "/api/cadernos/{id}/questoes/{codigo}/responder")
def responder_no_caderno(p):
    d = p.json
    return _com_comemoracao(p, lambda: resolucao.responder(p.con, p.numero("codigo"), d.get("alternativa"), d.get("tempo"), p.numero("id"), d.get("nota"), d.get("chave")))


def _com_comemoracao(p, responder):
    """Responde e, se a resposta cumpriu a meta do dia, avisa (a tela comemora se a animação estiver ligada)."""
    antes = estatisticas.acertos_de_hoje(p.con)
    r = responder()
    if not r.get("repetida"):
        cumprida = estatisticas.comemoracao(p.con, antes)
        if cumprida:
            r["meta_cumprida"] = cumprida
    return r


@rota("PUT", "/api/cadernos/{id}/questoes/{codigo}/marca")
def marcar_no_caderno(p):
    return resolucao.marcar(p.con, p.numero("id"), p.numero("codigo"), p.json.get("alternativa"))


@rota("POST", "/api/cadernos/{id}/questoes/{codigo}/desfazer-feita")
def desfazer_feita(p):
    return resolucao.desfazer_feita(p.con, p.numero("id"), p.numero("codigo"))


@rota("POST", "/api/cadernos/{id}/enviar")
def enviar_pendentes(p):
    return _com_comemoracao(p, lambda: resolucao.enviar_pendentes(p.con, p.numero("id"), p.json.get("codigos")))


@rota("GET", "/api/cadernos/{id}/estatisticas")
def estatisticas_do_caderno(p):
    return resolucao.estatisticas(p.con, p.numero("id"), p.consulta("base", "todas"), p.consulta("calculo", "normal"))


@rota("POST", "/api/cadernos/{id}/zerar")
def zerar_caderno(p):
    return resolucao.zerar(p.con, p.numero("id"), p.json.get("recorte"))


@rota("POST", "/api/cadernos/{id}/recorte")
def caderno_do_recorte(p):
    d = p.json
    return {"caderno": resolucao.de_recorte(p.con, p.numero("id"), d.get("recorte"), d.get("nome"), d.get("pasta"))}


@rota("POST", "/api/cadernos/{id}/temas")
def caderno_dos_temas(p):
    d = p.json
    return {"caderno": resolucao.de_temas(p.con, p.numero("id"), d.get("nos") or [], d.get("quais"), d.get("nome"), d.get("pasta"))}


@rota("GET", "/api/cadernos/{id}/gabarito")
def gabarito_do_caderno(p):
    return resolucao.gabarito(p.con, p.numero("id"))


@rota("GET", "/api/cadernos/{id}/busca")
def buscar_no_caderno(p):
    return {"numeros": resolucao.buscar_no_caderno(p.con, p.numero("id"), p.consulta("texto"))}


@rota("POST", "/api/cadernos/{id}/organizar")
def organizar_caderno(p):
    cadernos.reorganizar(p.con, p.numero("id"), p.json.get("organizacao"), p.json.get("ordem_topico", "data"))


@rota("POST", "/api/cadernos/{id}/adicionar")
def adicionar_ao_caderno(p):
    return cadernos.adicionar(p.con, p.numero("id"), p.json.get("codigos") or [])


@rota("POST", "/api/cadernos/{id}/remover")
def remover_do_caderno(p):
    return {"total": cadernos.remover(p.con, p.numero("id"), p.json.get("codigos") or [])}


@rota("GET", "/api/cadernos/{id}/verificar")
def verificar_caderno(p):
    return cadernos.verificar(p.con, p.numero("id"))


@rota("POST", "/api/cadernos/{id}/verificar")
def concluir_verificacao(p):
    return cadernos.concluir_verificacao(p.con, p.numero("id"), p.json.get("entram") or [], p.json.get("saem") or [])


@rota("POST", "/api/cadernos/{id}/importar-respostas")
def importar_respostas(p):
    return cadernos.importar_respostas(p.con, p.numero("id"))


@rota("POST", "/api/cadernos/{id}/restaurar")
def restaurar_caderno(p):
    cadernos.restaurar(p.con, p.numero("id"), p.json.get("pasta"))


@rota("POST", "/api/cadernos/{id}/apagar")
def apagar_caderno(p):
    d = p.json
    cadernos.apagar_de_vez(p.con, p.numero("id"), d.get("confirmacao"), d.get("informado") or {})


@rota("GET", "/api/cadernos/{id}/impressao")
def impressao_do_caderno(p):
    return resolucao.impressao(p.con, p.numero("id"), {
        "quantidade": p.consulta_numero("quantidade"), "inicio": p.consulta_numero("inicio", 1),
        "sorteio": p.consulta("sorteio") == "1", "excluir": p.consulta("excluir", "nenhuma"),
    })


# Questão para resolver (no caderno, a resposta passa pelo caderno; aqui, fora de cadernos)


@rota("GET", "/api/resolver/{codigo}")
def questao_para_resolver(p):
    return resolucao.questao(p.con, p.numero("codigo"))


@rota("POST", "/api/resolver/{codigo}")
def responder_fora(p):
    d = p.json
    return _com_comemoracao(p, lambda: resolucao.responder(p.con, p.numero("codigo"), d.get("alternativa"), d.get("tempo"), nota=d.get("nota"), chave=d.get("chave")))


@rota("GET", "/api/resolver/{codigo}/solucao")
def solucao(p):
    return resolucao.gabarito_e_teoria(p.con, p.numero("codigo"))


@rota("GET", "/api/resolver/{codigo}/teoria")
def teoria(p):
    return {"teoria": resolucao.teoria(p.con, p.numero("codigo"))}


@rota("GET", "/api/resolver/{codigo}/desempenho")
def desempenho_da_questao(p):
    return resolucao.desempenho(p.con, p.numero("codigo"))


@rota("PUT", "/api/resolver/{codigo}/anotacao")
def guardar_anotacao(p):
    return resolucao.guardar_anotacao(p.con, p.numero("codigo"), p.json.get("texto"), p.json.get("imagens") or [])


@rota("DELETE", "/api/resolver/{codigo}/anotacao")
def apagar_anotacao(p):
    resolucao.apagar_anotacao(p.con, p.numero("codigo"))


@rota("PUT", "/api/resolver/{codigo}/comentario")
def guardar_comentario(p):
    return {"comentario": resolucao.guardar_comentario(p.con, p.numero("codigo"), p.json.get("texto"))}


# Reportes: as questões que parecem erradas


@rota("GET", "/api/reportes")
def ver_reportes(p):
    return reportes.ver(p.con)


@rota("GET", "/api/reportes/motivos")
def motivos_de_reporte(p):
    return {"motivos": reportes.MOTIVOS}


@rota("PUT", "/api/resolver/{codigo}/reporte")
def reportar(p):
    return reportes.reportar(p.con, p.numero("codigo"), p.json.get("motivos"), p.json.get("texto"))


@rota("DELETE", "/api/resolver/{codigo}/reporte")
def retirar_reporte(p):
    reportes.retirar(p.con, p.numero("codigo"))


@rota("POST", "/api/reportes/{id}/resolver")
def resolver_reporte(p):
    return reportes.resolver(p.con, p.numero("id"), p.json.get("solucao"))


@rota("POST", "/api/reportes/{id}/reabrir")
def reabrir_reporte(p):
    return reportes.reabrir(p.con, p.numero("id"))


# Favoritas


@rota("GET", "/api/favoritas")
def ver_favoritas(p):
    return favoritas.grupos(p.con)


@rota("POST", "/api/favoritas/grupos")
def novo_grupo(p):
    grupo = favoritas.criar_grupo(p.con, p.json.get("nome"), p.json.get("guardar"))
    return {"id": grupo, **favoritas.grupos(p.con)}


@rota("POST", "/api/favoritas/grupos/{id}/renomear")
def renomear_grupo(p):
    favoritas.renomear_grupo(p.con, p.numero("id"), p.json.get("nome"))


@rota("DELETE", "/api/favoritas/grupos/{id}")
def excluir_grupo(p):
    favoritas.excluir_grupo(p.con, p.numero("id"))


@rota("POST", "/api/favoritas/grupos/{id}/restaurar")
def restaurar_grupo(p):
    return favoritas.restaurar_grupo(p.con, p.numero("id"))


@rota("POST", "/api/favoritas/grupos/{id}/apagar")
def apagar_grupo(p):
    favoritas.apagar_grupo_de_vez(p.con, p.numero("id"), p.json.get("confirmacao"))


@rota("PUT", "/api/favoritas/{codigo}")
def favoritar(p):
    return {"favorita": favoritas.favoritar(p.con, p.numero("codigo"), p.json.get("grupo"))}


@rota("POST", "/api/favoritas/{codigo}/direto")
def favoritar_direto(p):
    return favoritas.favoritar_direto(p.con, p.numero("codigo"))


@rota("DELETE", "/api/favoritas/{codigo}")
def desfavoritar(p):
    favoritas.desfavoritar(p.con, p.numero("codigo"))
    return {"favorita": None}


# Filtro e busca (etapa 4)


@rota("POST", "/api/filtro/previa")
def previa_do_filtro(p):
    d = p.json
    return filtro.previa(p.con, d.get("criterios"), d.get("posicao") or 0, d.get("sem"), d.get("vizinha_de"), d.get("sentido", 1))


@rota("GET", "/api/filtro/valores")
def valores_do_filtro(p):
    pai = p.consulta("pai", None)
    return {"valores": filtro.valores(p.con, p.consulta("dimensao"), pai, p.consulta("trecho"))}


@rota("POST", "/api/filtro/termo")
def termo_do_filtro(p):
    d = p.json
    return filtro.termo(p.con, d.get("formato") or "objetivas", d.get("termo"))


@rota("POST", "/api/filtro/quantidades")
def quantidades_do_filtro(p):
    d = p.json
    return filtro.quantidades(p.con, d.get("criterios"), d.get("organizacao") or "hierarquia", d.get("sem"))


@rota("POST", "/api/filtro/gerar")
def gerar_do_filtro(p):
    d = p.json
    return filtro.gerar(p.con, d.get("criterios"), d.get("nome"), d.get("pasta"), d.get("quantidades"),
                        d.get("organizacao") or "hierarquia", d.get("escolha") or "acaso", d.get("quantidade"), d.get("sem"))


@rota("POST", "/api/filtro/planilha")
def preparar_planilha_do_filtro(p):
    d = p.json
    p.programa.planilha_do_filtro = (filtro.planilha(d.get("linhas"), d.get("total")), "quantidades-do-filtro.xlsx")
    return {"pronta": True}


@rota("GET", "/api/filtro/planilha")
def baixar_planilha_do_filtro(p):
    feita = getattr(p.programa, "planilha_do_filtro", None)
    if not feita:
        raise NaoEncontrado("Esta planilha")
    return Conteudo(feita[0], feita[1])


@rota("GET", "/api/filtro/da-prova/{id}")
def filtro_da_prova(p):
    return {"criterios": filtro.da_prova(p.con, p.numero("id"))}


@rota("POST", "/api/filtro/descrever")
def descrever_filtro(p):
    return {"texto": filtro.descrever(p.con, p.json.get("criterios"))}


@rota("GET", "/api/filtros")
def filtros_salvos(p):
    return {"filtros": filtro.salvos(p.con)}


@rota("POST", "/api/filtros")
def salvar_filtro(p):
    d = p.json
    return filtro.salvar(p.con, d.get("nome"), d.get("criterios"))


@rota("GET", "/api/filtros/{id}")
def carregar_filtro(p):
    return filtro.carregar(p.con, p.numero("id"))


@rota("POST", "/api/filtros/{id}/renomear")
def renomear_filtro(p):
    return filtro.renomear(p.con, p.numero("id"), p.json.get("nome"))


@rota("DELETE", "/api/filtros/{id}")
def excluir_filtro(p):
    return filtro.excluir(p.con, p.numero("id"))


@rota("POST", "/api/busca")
def buscar_questoes(p):
    d = p.json
    return busca.buscar(p.con, d.get("texto"), d.get("posicao") or 0, d.get("vizinha_de"), d.get("sentido", 1))


@rota("POST", "/api/busca/gerar")
def gerar_da_busca(p):
    d = p.json
    return busca.gerar(p.con, d.get("texto"), d.get("nome"), d.get("pasta"))


@rota("GET", "/api/cadernos/{id}/filtros/{grupo}")
def filtro_do_caderno(p):
    return cadernos.filtro_do_caderno(p.con, p.numero("id"), p.numero("grupo"))


@rota("POST", "/api/cadernos/{id}/filtros/{grupo}/previa")
def previa_do_filtro_do_caderno(p):
    return cadernos.previa_do_filtro_editado(p.con, p.numero("id"), p.numero("grupo"), p.json.get("criterios"))


@rota("POST", "/api/cadernos/{id}/filtros/{grupo}")
def salvar_filtro_do_caderno(p):
    return cadernos.salvar_filtro_editado(p.con, p.numero("id"), p.numero("grupo"), p.json.get("criterios"))


# Estatísticas (etapa 5)


@rota("GET", "/api/estatisticas/valores")
def valores_das_estatisticas(p):
    return estatisticas.valores(p.con)


@rota("POST", "/api/estatisticas/desempenho")
def desempenho_geral(p):
    return estatisticas.desempenho(p.con, p.json.get("recorte"))


@rota("POST", "/api/estatisticas/evolucao")
def evolucao(p):
    return estatisticas.evolucao(p.con, p.json.get("recorte"))


@rota("POST", "/api/estatisticas/atividades")
def atividades(p):
    return estatisticas.atividades(p.con, p.json.get("recorte"))


@rota("POST", "/api/estatisticas/caderno/previa")
def previa_do_caderno_das_estatisticas(p):
    d = p.json
    return estatisticas.previa_do_caderno(p.con, d.get("recorte"), d.get("nos"), d.get("quais") or "todas")


@rota("POST", "/api/estatisticas/caderno")
def caderno_das_estatisticas(p):
    d = p.json
    return estatisticas.gerar_caderno(p.con, d.get("recorte"), d.get("nos"), d.get("quais") or "todas", d.get("nome"), d.get("pasta"))


@rota("POST", "/api/estatisticas/planilha")
def preparar_planilha_das_estatisticas(p):
    p.programa.planilha_das_estatisticas = (estatisticas.planilha(p.json.get("linhas")), "desempenho.xlsx")
    return {"pronta": True}


@rota("GET", "/api/estatisticas/planilha")
def baixar_planilha_das_estatisticas(p):
    feita = getattr(p.programa, "planilha_das_estatisticas", None)
    if not feita:
        raise NaoEncontrado("Esta planilha")
    return Conteudo(feita[0], feita[1])


@rota("GET", "/api/estatisticas/configuracao")
def configuracao_das_estatisticas(p):
    return estatisticas.configuracao(p.con)


@rota("PUT", "/api/estatisticas/configuracao")
def guardar_configuracao_das_estatisticas(p):
    d = p.json
    return estatisticas.guardar_configuracao(p.con, d.get("pontuacao"), d.get("contagem"), d.get("materias"))


@rota("POST", "/api/estatisticas/apagar/previa")
def previa_de_apagar_historico(p):
    return estatisticas.previa_de_apagar(p.con, p.json.get("nos"))


@rota("POST", "/api/estatisticas/apagar")
def apagar_historico(p):
    return estatisticas.apagar_historico(p.con, p.json.get("nos"), p.json.get("confirmacao"))


@rota("GET", "/api/estatisticas/sequencia")
def sequencia(p):
    return estatisticas.sequencia(p.con, p.consulta("de"), p.consulta("ate"))


@rota("GET", "/api/estatisticas/dia")
def resumo_do_dia(p):
    return estatisticas.dia(p.con, p.consulta("data"))


@rota("GET", "/api/meta")
def ver_meta(p):
    return {"meta": estatisticas.meta(p.con)}


@rota("PUT", "/api/meta")
def mudar_meta(p):
    return {"meta": estatisticas.mudar_meta(p.con, p.json.get("valor"))}


# Revisão em um só lugar (etapa 5)


@rota("GET", "/api/revisao")
def recortes_da_revisao(p):
    return {**revisao.contar(p.con), **revisao.filtros_dos_recortes(p.con),
            "sessao": revisao.sessao(p.con), "programada": espacada.resumo(p.con),
            "ordens": revisao.ORDENS}


@rota("POST", "/api/revisao/lista")
def lista_da_revisao(p):
    d = p.json
    return revisao.listar(p.con, d.get("recortes"), bool(d.get("todos")), d.get("grupos"), d.get("nos"), d.get("provas"),
                          d.get("de"), d.get("ate"), d.get("erros_min"), d.get("ordem") or "antigo")


@rota("POST", "/api/revisao/caderno")
def caderno_da_revisao(p):
    d = p.json
    return revisao.gerar_caderno(p.con, d.get("codigos"), d.get("nome"), d.get("pasta"))


@rota("GET", "/api/revisao/sessao")
def ver_sessao(p):
    return {"sessao": revisao.sessao(p.con)}


@rota("POST", "/api/revisao/sessao")
def iniciar_sessao(p):
    return {"sessao": revisao.iniciar(p.con, p.json.get("codigos"), bool(p.json.get("descartar")))}


@rota("PUT", "/api/revisao/sessao/posicao")
def posicao_da_sessao(p):
    return {"sessao": revisao.ir(p.con, p.json.get("posicao"))}


@rota("POST", "/api/revisao/sessao/terminar")
def terminar_sessao(p):
    return {"sessao": revisao.terminar(p.con)}


@rota("POST", "/api/revisao/sessao/repetir")
def repetir_sessao(p):
    return {"sessao": revisao.repetir_erradas(p.con)}


@rota("DELETE", "/api/revisao/sessao")
def descartar_sessao(p):
    revisao.descartar(p.con)
    return {"sessao": None}


@rota("POST", "/api/revisao/sessao/{codigo}")
def responder_na_sessao(p):
    d = p.json
    return _com_comemoracao(p, lambda: revisao.responder(p.con, p.numero("codigo"), d.get("alternativa"), d.get("tempo"), d.get("nota"), d.get("chave")))


# Revisão espaçada (pedido do usuário em 25/12/2026)


@rota("GET", "/api/espacada")
def resumo_da_espacada(p):
    return espacada.resumo(p.con)


@rota("GET", "/api/espacada/proxima")
def proxima_da_espacada(p):
    return espacada.proxima(p.con)


@rota("POST", "/api/espacada/questoes/{codigo}")
def responder_na_espacada(p):
    d = p.json
    return _com_comemoracao(p, lambda: espacada.responder(p.con, p.numero("codigo"), d.get("alternativa"), d.get("tempo"), d.get("chave")))


@rota("PUT", "/api/espacada/respostas/{id}")
def avaliar_na_espacada(p):
    return espacada.avaliar(p.con, p.numero("id"), p.json.get("nota"))


@rota("POST", "/api/espacada/acoes/{acao}")
def agir_na_espacada(p):
    return espacada.agir(p.con, p.texto("acao"), p.json.get("codigos"))


@rota("POST", "/api/espacada/erradas")
def trazer_erradas_para_a_espacada(p):
    return espacada.trazer_erradas(p.con)


@rota("GET", "/api/espacada/opcoes")
def opcoes_da_espacada(p):
    return espacada.configuracao(p.con)


@rota("PUT", "/api/espacada/opcoes")
def mudar_opcoes_da_espacada(p):
    return espacada.configurar(p.con, p.json)


@rota("POST", "/api/anki")
def preparar_pacote_do_anki(p):
    dados, foram, de_fora = anki.exportar(p.con, p.pasta, p.json.get("codigos"), p.json.get("nome"))
    p.programa.pacote_do_anki = (dados, "banquest.apkg")
    return {"foram": foram, "de_fora": de_fora}


@rota("GET", "/api/anki")
def baixar_pacote_do_anki(p):
    feito = getattr(p.programa, "pacote_do_anki", None)
    if not feito:
        raise NaoEncontrado("Este arquivo")
    return Conteudo(*feito)


# Raio-X da banca (pedido do usuário em 25/12/2026)


@rota("GET", "/api/raio-x/valores")
def valores_do_raio_x(p):
    return raio_x.valores(p.con)


@rota("POST", "/api/raio-x/nomes")
def nomes_do_raio_x(p):
    d = p.json
    return raio_x.nomes(p.con, d.get("campo"), d.get("trecho") or "", d.get("recorte"))


@rota("POST", "/api/raio-x")
def montar_raio_x(p):
    return raio_x.montar(p.con, p.json)


@rota("POST", "/api/raio-x/quantas")
def quantas_no_raio_x(p):
    d = p.json
    return raio_x.quantas(p.con, d.get("recorte"), d.get("no"), d.get("quais") or "todas")


@rota("POST", "/api/raio-x/caderno")
def caderno_do_raio_x(p):
    d = p.json
    return raio_x.caderno(p.con, d.get("recorte"), d.get("no"), d.get("quais") or "todas", d.get("quantidade"), d.get("nome"), d.get("pasta"))


# Simulado com tempo (simulado-com-tempo.md)


@rota("GET", "/api/simulados")
def listar_simulados(p):
    return simulados.listar(p.con)


@rota("POST", "/api/simulados/preparacao")
def preparar_simulado(p):
    return simulados.preparacao(p.con, p.json.get("origem"))


@rota("POST", "/api/simulados")
def criar_simulado(p):
    d = p.json
    simulado = simulados.criar(
        p.con, d.get("origem"), d.get("nome"), d.get("tempo"), d.get("pontuacao", "normal"),
        d.get("anuladas_pontuam", True), d.get("pausa", False), d.get("partes"),
    )
    return {"simulado": simulado}


@rota("POST", "/api/simulados/{id}/comecar")
def comecar_simulado(p):
    return {"tentativa": simulados.comecar(p.con, p.numero("id"))}


@rota("GET", "/api/tentativas/{id}")
def estado_da_tentativa(p):
    return simulados.estado(p.con, p.numero("id"))


@rota("POST", "/api/tentativas/{id}/sinal")
def sinal_da_tentativa(p):
    return simulados.sinal(p.con, p.numero("id"), p.json.get("posicao"))


@rota("GET", "/api/tentativas/{id}/questoes/{posicao}")
def questao_da_tentativa(p):
    return simulados.questao(p.con, p.numero("id"), p.numero("posicao"))


@rota("PUT", "/api/tentativas/{id}/questoes/{posicao}/marca")
def marcar_na_tentativa(p):
    return simulados.marcar(p.con, p.numero("id"), p.numero("posicao"), p.json.get("alternativa"))


@rota("PUT", "/api/tentativas/{id}/questoes/{posicao}/rever")
def rever_na_tentativa(p):
    return simulados.rever(p.con, p.numero("id"), p.numero("posicao"), bool(p.json.get("ligado")))


@rota("POST", "/api/tentativas/{id}/pausar")
def pausar_tentativa(p):
    return simulados.pausar(p.con, p.numero("id"))


@rota("POST", "/api/tentativas/{id}/retomar")
def retomar_tentativa(p):
    return simulados.retomar(p.con, p.numero("id"))


@rota("POST", "/api/tentativas/{id}/interromper")
def interromper_tentativa(p):
    return simulados.interromper(p.con, p.numero("id"))


@rota("POST", "/api/tentativas/{id}/entregar")
def entregar_tentativa(p):
    return _com_comemoracao(p, lambda: simulados.entregar(p.con, p.numero("id")))


@rota("DELETE", "/api/tentativas/{id}")
def abandonar_tentativa(p):
    return simulados.abandonar(p.con, p.numero("id"))


@rota("GET", "/api/tentativas/{id}/resultado")
def resultado_da_tentativa(p):
    return simulados.resultado(p.con, p.numero("id"))


@rota("POST", "/api/tentativas/{id}/caderno")
def caderno_das_erradas_do_simulado(p):
    caderno = simulados.caderno_das_erradas(p.con, p.numero("id"), p.json.get("nome"), p.json.get("pasta"))
    return {"caderno": caderno}
