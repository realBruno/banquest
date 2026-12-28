"""Cópia de segurança: criar, conferir, guardar as últimas e restaurar.

Uma cópia é um arquivo .zip com:

    manifesto.json      data, versão, totais e a impressão digital dos dados
    dados.sqlite        tudo o que está gravado
    arquivos/           imagens e, se o usuário quiser, os arquivos originais

Ela é escrita com outro nome, lida de volta e só então recebe o nome final. Por isso, um
arquivo com nome de cópia já passou pela conferência.
"""

import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
import zipfile
import zlib
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from programa.regras import arquivos, banco, pastas, preferencias
from programa.regras.erros import ErroDeUso, exigir_confirmacao
from programa.regras.tempo import agora, carimbo, ler
from programa.regras.texto import numero

# Não depende do nome do produto, que ainda pode mudar (DUVIDAS #8).
TIPO = "copia-de-estudo"
VERSAO_DO_ARQUIVO = 1
NOME_DE_COPIA = re.compile(r"^copia-de-estudo-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.zip$")
PALAVRA_RESTAURAR = "RESTAURAR"
DIAS_PARA_AVISAR = 7
ESPERA_DEPOIS_DE_FALHA = timedelta(hours=1)
PARADO_HA = 3600  # segundos sem mexer num arquivo parcial para ele ser resto, e não cópia em andamento
BLOCO = 1 << 20

TOTAIS = {
    "provas": "SELECT count(*) FROM {}prova WHERE excluida_em IS NULL",
    "na_lixeira": "SELECT count(*) FROM {}prova WHERE excluida_em IS NOT NULL",
    "questoes": "SELECT count(*) FROM {}questao",
    "respostas": "SELECT count(*) FROM {}resposta",
    "nos": "SELECT count(*) FROM {}no",
    "anotacoes": "SELECT count(*) FROM {}anotacao",
    "comentarios": "SELECT count(*) FROM {}comentario",
    "imagens": "SELECT count(DISTINCT arquivo) FROM {}imagem",
    "rascunhos": "SELECT count(*) FROM {}importacao",
    "cadernos": "SELECT count(*) FROM {}caderno WHERE excluido_em IS NULL",
    "pastas": "SELECT count(*) FROM {}pasta",
    "favoritas": "SELECT count(*) FROM {}favorita",
    "reportes": "SELECT count(*) FROM {}reporte",
    "grupos": "SELECT count(*) FROM {}grupo WHERE excluido_em IS NULL",
}

# O que identifica cada item. O que está nos dados atuais e não está na cópia será perdido.
_IDENTIDADE = {
    "provas": ("prova", "id, criada_em"),
    "questoes": ("questao", "codigo, criada_em"),
    "respostas": ("resposta", "id, questao, alternativa, data"),
    "nos": ("no", "id, chave"),
    "anotacoes": ("anotacao", "questao, texto"),
    "comentarios": ("comentario", "questao, texto"),
    "cadernos": ("caderno", "id, criado_em"),
    "favoritas": ("favorita", "questao"),
    "reportes": ("reporte", "id, criado_em"),
}

_DANOS = (zipfile.BadZipFile, zlib.error, EOFError, KeyError, ValueError, TypeError, NotImplementedError, RuntimeError)


class _Danificada(ErroDeUso):
    def __init__(self, motivo, codigo="danificada"):
        super().__init__(
            motivo,
            preservado="Seus dados continuam como estão.",
            fazer="Escolha outra cópia.",
            codigo=codigo,
        )


def _calado(parte, mensagem):
    pass


def totais(con, de=""):
    """Contagens para mostrar e comparar. Dados de formato antigo não têm as tabelas novas: contam zero."""
    tabelas = {r[0] for r in con.execute(f"SELECT name FROM {de}sqlite_master WHERE type = 'table'")}
    return {
        nome: con.execute(sql.format(de)).fetchone()[0] if sql.split("{}")[1].split()[0] in tabelas else 0
        for nome, sql in TOTAIS.items()
    }


def vazio(con):
    """Sem nada que valha uma cópia. PROVISORIO: ver DUVIDAS #13."""
    return not any(con.execute(f"SELECT EXISTS (SELECT 1 FROM {t})").fetchone()[0] for t in ("prova", "questao", "no", "importacao"))


# Erros do disco, em português


def _explicar(erro, onde):
    motivos = {
        errno.ENOSPC: (f"Não há espaço livre {onde}.", "Libere espaço ou escolha outra pasta."),
        errno.EDQUOT: (f"Não há espaço livre {onde}.", "Libere espaço ou escolha outra pasta."),
        errno.EFBIG: (
            f"A cópia passa do tamanho de arquivo que o disco aceita {onde}.",
            "Escolha outra pasta ou deixe os arquivos originais de fora.",
        ),
        errno.EACCES: (f"O programa não tem permissão para gravar {onde}.", "Escolha outra pasta."),
        errno.EPERM: (f"O programa não tem permissão para gravar {onde}.", "Escolha outra pasta."),
        errno.EROFS: (f"Só é possível ler, e não gravar, {onde}.", "Escolha outra pasta."),
        errno.EIO: (f"O disco deu erro de leitura ou de gravação {onde}.", "Confira o disco ou escolha outra pasta."),
        errno.ENOENT: (
            "A pasta das cópias sumiu durante o trabalho.",
            "Confira se o disco continua ligado e tente de novo.",
        ),
    }
    houve, fazer = motivos.get(
        erro.errno, (f"O sistema não deixou gravar {onde}: {erro.strerror or erro}.", "Tente de novo ou escolha outra pasta.")
    )
    return ErroDeUso(
        houve,
        preservado="Seus dados e as cópias anteriores continuam como estavam.",
        fazer=fazer,
        codigo="disco_cheio" if erro.errno in (errno.ENOSPC, errno.EDQUOT) else "disco",
    )


@contextmanager
def _disco(onde):
    try:
        yield
    except OSError as erro:
        raise _explicar(erro, onde) from erro
    except sqlite3.OperationalError as erro:
        if erro.sqlite_errorcode & 0xFF == sqlite3.SQLITE_FULL:
            raise _explicar(OSError(errno.ENOSPC, ""), onde) from erro
        raise


NO_DESTINO = "na pasta das cópias"
NOS_DADOS = "no disco onde ficam os seus dados"


# Criar


def _retrato(con, arquivo):
    """Os dados de um instante, em um arquivo só. Quem está usando o programa não espera."""
    arquivo.unlink(missing_ok=True)
    novo = sqlite3.connect(str(arquivo), isolation_level=None)
    try:
        con.backup(novo)
        novo.execute("PRAGMA journal_mode = DELETE")
        novo.row_factory = sqlite3.Row
        _conferir_dados(novo)
        usados = arquivos.em_uso(novo)
        originais = {r[0] for r in novo.execute("SELECT DISTINCT arquivo FROM prova_arquivo")}
        originais |= {
            json.loads(r[0])["arquivo"] for r in novo.execute("SELECT original FROM importacao WHERE original IS NOT NULL")
        }
        originais |= arquivos.escolhidos_na_importacao(novo)
        imagens = {r[0] for r in novo.execute("SELECT DISTINCT arquivo FROM imagem")}
        return totais(novo), usados, originais - imagens, banco.formato_do_banco(novo)
    finally:
        novo.close()


def _conferir_dados(con):
    problema = con.execute("PRAGMA integrity_check(1)").fetchone()[0]
    if problema != "ok":
        raise _Danificada("Os dados têm um defeito e não passaram na conferência.", codigo="dados_com_defeito")


def criar(con, pasta, destino, originais=True, avisar=_calado, inicio=TIPO):
    """Cria a cópia, lê de volta e só então dá o nome final. Se algo falhar, não sobra nada."""
    pasta, destino = Path(pasta), Path(destino)
    momento = agora()
    avisar(0.02, "Juntando os dados")
    retrato = pasta / "temporario" / f"copia-{uuid.uuid4().hex}.sqlite"
    parcial = None
    try:
        with _disco(NOS_DADOS):
            contas, usados, so_originais, formato = _retrato(con, retrato)
            if not originais:
                usados -= so_originais
            lista = [(nome, arquivos.caminho(pasta, nome)) for nome in sorted(usados)]
            presentes = [(nome, c) for nome, c in lista if c.is_file()]
            tamanho_total = retrato.stat().st_size + sum(c.stat().st_size for _, c in presentes) or 1
        with _disco(NO_DESTINO):
            _limpar_parciais(destino)
            final = _nome_livre(destino, f"{inicio}-{momento:%Y-%m-%d-%H%M%S}")
            parcial = final.with_name(final.name + ".parcial")
            _escrever(parcial, retrato, presentes, tamanho_total, avisar, {
                "tipo": TIPO,
                "versao": VERSAO_DO_ARQUIVO,
                "formato": formato,
                "data": carimbo(momento),
                "serie": preferencias.ler(con, "copia.serie"),
                "originais": bool(originais),
                "totais": contas,
                "arquivos": len(presentes),
                "ausentes": sorted({n for n, _ in lista} - {n for n, _ in presentes}),
            })
            avisar(0.6, "Conferindo a cópia")
            try:
                conferir(parcial, lambda p, m: avisar(0.6 + p * 0.38, m), agora_mesmo=True)
            except _Danificada as erro:
                raise ErroDeUso(
                    "A cópia foi gravada, mas não passou na conferência.",
                    preservado="Seus dados e as cópias anteriores continuam como estavam. A cópia com defeito foi apagada.",
                    fazer="Tente de novo. Se repetir, o disco de destino pode estar com defeito: escolha outra pasta.",
                    codigo="conferencia",
                ) from erro
            os.replace(parcial, final)
            _sincronizar_pasta(destino)
            return {
                "arquivo": str(final),
                "nome": final.name,
                "data": carimbo(momento),
                "tamanho": final.stat().st_size,
                "totais": contas,
                "ausentes": len(lista) - len(presentes),
            }
    finally:
        for sobra in (retrato, parcial):
            if sobra is not None:
                try:
                    sobra.unlink(missing_ok=True)
                except OSError:
                    pass


def _nome_livre(destino, nome):
    for n in range(1, 1000):
        tentativa = destino / (f"{nome}.zip" if n == 1 else f"{nome}-{n}.zip")
        if not tentativa.exists():
            return tentativa
    raise OSError(errno.EEXIST, "nomes esgotados")


def _limpar_parciais(destino):
    """Restos de cópias interrompidas, por exemplo por falta de luz.

    Um arquivo mexido há pouco pode ser a cópia que outro programa está gravando na mesma pasta: esse fica.
    """
    for resto in destino.glob("*.zip.parcial"):
        if resto.name.startswith((TIPO, "antes-de-restaurar")) and time.time() - resto.stat().st_mtime > PARADO_HA:
            resto.unlink(missing_ok=True)


def _escrever(parcial, retrato, presentes, total, avisar, manifesto):
    feito = 0

    def andou(quanto):
        nonlocal feito
        feito += quanto
        avisar(0.1 + 0.5 * feito / total, "Gravando a cópia")

    with open(parcial, "wb") as saida:
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            manifesto["dados"] = {"sha256": _por(z, retrato, "dados.sqlite", andou), "tamanho": retrato.stat().st_size}
            for nome, caminho in presentes:
                _por(z, caminho, _guardado_como_esta(f"arquivos/{nome[:2]}/{nome}"), andou)
            z.writestr("manifesto.json", json.dumps(manifesto, ensure_ascii=False, indent=1))
        saida.flush()
        os.fsync(saida.fileno())
        # Para a conferência ler do disco, e não da memória.
        os.posix_fadvise(saida.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def _guardado_como_esta(nome):
    """Imagens e PDFs já vêm comprimidos."""
    info = zipfile.ZipInfo(nome)
    info.compress_type = zipfile.ZIP_STORED
    return info


def _por(z, origem, nome, andou):
    """Põe o arquivo na cópia e devolve a impressão digital do que foi lido."""
    digital = hashlib.sha256()
    with open(origem, "rb") as entrada, z.open(nome, "w", force_zip64=True) as saida:
        while bloco := entrada.read(BLOCO):
            digital.update(bloco)
            saida.write(bloco)
            andou(len(bloco))
    return digital.hexdigest()


def _sincronizar_pasta(pasta):
    try:
        descritor = os.open(pasta, os.O_RDONLY)
        try:
            os.fsync(descritor)
        finally:
            os.close(descritor)
    except OSError:
        pass  # alguns discos externos não aceitam


# Ler e conferir


def _manifesto(z):
    """Confere a forma do arquivo, sem ler tudo."""
    try:
        m = json.loads(z.read("manifesto.json"))
    except KeyError:
        raise _Danificada("Este arquivo não é uma cópia deste programa.", codigo="outro_arquivo") from None
    if not isinstance(m, dict) or m.get("tipo") != TIPO:
        raise _Danificada("Este arquivo não é uma cópia deste programa.", codigo="outro_arquivo")
    if m["versao"] > VERSAO_DO_ARQUIVO or m["formato"] > banco.formato_atual():
        raise ErroDeUso(
            "Esta cópia foi feita por uma versão mais nova do programa.",
            preservado="Seus dados continuam como estão.",
            fazer="Restaure com a versão mais nova do programa.",
            codigo="versao_nova",
        )
    if z.getinfo("dados.sqlite").file_size != m["dados"]["tamanho"]:
        raise _Danificada("O arquivo está incompleto.")
    if sum(nome.startswith("arquivos/") for nome in z.namelist()) != m["arquivos"]:
        raise _Danificada("O arquivo está incompleto.")
    return m


# Arquivos que falharam na conferência completa, para a lista lembrar.
_reprovadas = {}


def _assinatura(caminho):
    s = os.stat(caminho)
    return (str(caminho), s.st_size, s.st_mtime_ns)


def conferir(caminho, avisar=_calado, dados_em=None, agora_mesmo=False):
    """Lê a cópia inteira e compara cada parte com a impressão digital.

    Com `dados_em`, deixa os dados prontos nesse arquivo.
    """
    caminho = Path(caminho)
    try:
        with zipfile.ZipFile(caminho) as z:
            m = _manifesto(z)
            total = sum(i.file_size for i in z.infolist()) or 1
            lido = 0
            for info in z.infolist():
                nome = info.filename
                if nome == "manifesto.json":
                    continue
                esperado = m["dados"]["sha256"] if nome == "dados.sqlite" else Path(nome).name.split(".")[0]
                digital = hashlib.sha256()
                copiar_em = open(dados_em, "wb") if dados_em and nome == "dados.sqlite" else None
                try:
                    with z.open(info) as entrada:
                        while bloco := entrada.read(BLOCO):
                            digital.update(bloco)
                            if copiar_em:
                                with _disco(NOS_DADOS):
                                    copiar_em.write(bloco)
                            lido += len(bloco)
                            avisar(lido / total, "Conferindo a cópia")
                    if copiar_em:
                        with _disco(NOS_DADOS):
                            copiar_em.flush()
                finally:
                    if copiar_em:
                        copiar_em.close()
                if digital.hexdigest() != esperado:
                    raise _Danificada("Uma parte do arquivo foi alterada ou se perdeu.")
            return m
    except _Danificada as erro:
        if not agora_mesmo:
            _reprovadas[_assinatura(caminho)] = erro.houve
        raise
    except _DANOS as erro:
        if not agora_mesmo:
            _reprovadas[_assinatura(caminho)] = "O arquivo está cortado ou danificado."
        raise _Danificada("O arquivo está cortado ou danificado.") from erro
    except FileNotFoundError:
        raise ErroDeUso("Esta cópia não está mais na pasta.", fazer="Atualize a lista.", codigo="nao_encontrado") from None
    except OSError as erro:
        raise _Danificada("O disco não conseguiu ler este arquivo.") from erro


def ver(caminho):
    """Situação de um arquivo, olhando só o índice dele. A conferência completa é feita ao restaurar."""
    caminho = Path(caminho)
    resumo = {"arquivo": str(caminho), "nome": caminho.name, "tamanho": 0, "data": None, "totais": None,
              "formato": None, "originais": None, "serie": None, "situacao": "boa", "motivo": ""}
    try:
        resumo["tamanho"] = caminho.stat().st_size
        resumo["data"] = carimbo(_data_pelo_nome(caminho))
        with zipfile.ZipFile(caminho) as z:
            try:
                m = _manifesto(z)
            except ErroDeUso as erro:
                if erro.codigo == "versao_nova":
                    data = json.loads(z.read("manifesto.json")).get("data")
                    resumo["data"] = data or resumo["data"]
                raise
        resumo.update({c: m[c] for c in ("data", "totais", "formato", "originais", "serie")})
        if motivo := _reprovadas.get(_assinatura(caminho)):
            resumo.update(situacao="danificada", motivo=motivo)
    except ErroDeUso as erro:
        resumo.update(situacao="versao_nova" if erro.codigo == "versao_nova" else "danificada", motivo=erro.houve)
    except _DANOS:
        resumo.update(situacao="danificada", motivo="O arquivo está cortado ou danificado.")
    except OSError:
        resumo.update(situacao="danificada", motivo="O disco não conseguiu ler este arquivo.")
    return resumo


def _data_pelo_nome(caminho):
    """Para arquivos com defeito, que não deixam ler a data de dentro."""
    try:
        achado = re.search(r"(\d{4}-\d{2}-\d{2}-\d{6})", caminho.name)
        return datetime.strptime(achado[1], "%Y-%m-%d-%H%M%S").astimezone()
    except (TypeError, ValueError):
        return datetime.fromtimestamp(caminho.stat().st_mtime).astimezone()


def listar(destino):
    """Cópias da pasta, da mais nova para a mais antiga."""
    if not destino:
        return []
    try:
        achados = [c for c in Path(destino).iterdir() if c.name.startswith(TIPO) and c.suffix == ".zip" and c.is_file()]
    except OSError:
        return []
    return sorted(map(ver, achados), key=_idade, reverse=True)


def _idade(c):
    """Duas cópias no mesmo segundo são desempatadas pela hora do arquivo."""
    try:
        return c["data"] or "", os.stat(c["arquivo"]).st_mtime_ns
    except OSError:
        return c["data"] or "", 0


def listar_anteriores(pasta):
    """Cópias que o programa fez sozinho antes de cada restauração."""
    achados = (Path(pasta) / "antes-de-restaurar").glob("*.zip")
    return sorted(map(ver, achados), key=_idade, reverse=True)


def apagar_anterior(pasta, nome):
    # PROVISORIO: ver DUVIDAS #7 (estas cópias não entram na rotação; só o usuário apaga).
    caminho = Path(pasta) / "antes-de-restaurar" / Path(nome).name
    if not re.fullmatch(r"antes-de-restaurar-[\d-]+\.zip", caminho.name) or not caminho.is_file():
        raise ErroDeUso("Esta cópia não existe mais.", codigo="nao_encontrado")
    caminho.unlink()


def _rodizio(destino, guardar, serie, nova):
    """Apaga as mais antigas além do limite. Só conta cópias boas destes mesmos dados.

    PROVISORIO: ver DUVIDAS #14.
    """
    boas = [
        c for c in listar(destino)
        if c["situacao"] == "boa" and c["serie"] == serie and NOME_DE_COPIA.match(c["nome"])
    ]
    apagadas = []
    for velha in boas[guardar:]:
        if velha["arquivo"] == nova:
            continue
        try:
            os.unlink(velha["arquivo"])
            apagadas.append(velha["nome"])
        except OSError:
            pass  # fica para a próxima vez
    return apagadas


# Copiar para a pasta escolhida


def _serie(con):
    """Marca destes dados. Um programa recém-instalado não apaga as cópias de outro."""
    serie = preferencias.ler(con, "copia.serie")
    if not serie:
        serie = uuid.uuid4().hex
        preferencias.guardar(con, {"copia.serie": serie})
    return serie


def copiar(con, pasta, avisar=_calado):
    """Cria a cópia na pasta escolhida e anota o resultado."""
    p = preferencias.ler(con)
    if not p["copia.pasta"]:
        raise ErroDeUso("A pasta das cópias ainda não foi escolhida.", fazer="Escolha a pasta.", codigo="sem_pasta")
    try:
        conferir_disponivel(p)
        serie = _serie(con)
        feita = criar(con, pasta, p["copia.pasta"], p["copia.originais"], avisar)
    except ErroDeUso as erro:
        anotar_falha(con, erro)
        raise
    except Exception:
        anotar_falha(con, ErroDeUso("O programa encontrou um erro inesperado.", fazer="Tente de novo.", codigo="inesperado"))
        raise
    preferencias.guardar(con, {
        "copia.ultima_boa": {c: feita[c] for c in ("data", "arquivo", "tamanho")},
        "copia.ultima_falha": None,
    })
    avisar(0.99, "Arrumando a pasta das cópias")
    feita["apagadas"] = _rodizio(p["copia.pasta"], p["copia.guardar"], serie, feita["arquivo"])
    return feita


def conferir_disponivel(p):
    if not pastas.disponivel(p["copia.pasta"], p["copia.montagem"]):
        raise ErroDeUso(
            "A pasta das cópias não está disponível. Se ela fica em um disco externo, ele pode estar desligado.",
            preservado="Seus dados e as cópias anteriores continuam como estavam.",
            fazer="Ligue o disco. Com o programa aberto, a cópia é feita quando ele voltar.",
            codigo="indisponivel",
        )


def anotar_falha(con, erro):
    preferencias.guardar(con, {
        "copia.ultima_falha": {"data": carimbo(), "motivo": erro.houve, "fazer": erro.fazer, "codigo": erro.codigo}
    })


def configurar(con, pasta, mudancas):
    """Guarda as escolhas da cópia automática."""
    novas = {f"copia.{c}": mudancas[c] for c in ("frequencia", "guardar", "originais") if c in mudancas}
    if "pasta" in mudancas:
        destino = pastas.conferir_destino(mudancas["pasta"], pasta)
        novas.update({"copia.pasta": destino, "copia.montagem": pastas.montagem(destino), "copia.ultima_falha": None})
    preferencias.guardar(con, novas)


def venceu(p, momento=None):
    """Se já passou da hora da próxima cópia automática."""
    if p["copia.frequencia"] == "desligada" or not p["copia.pasta"]:
        return False
    momento = momento or agora()
    if not p["copia.ultima_boa"]:
        return True
    ultima = ler(p["copia.ultima_boa"]["data"])
    dias = (momento.date() - ultima.astimezone(momento.tzinfo).date()).days
    # Data no futuro quer dizer que o relógio estava errado.
    return dias < 0 or dias >= (7 if p["copia.frequencia"] == "semanal" else 1)


def esta_na_hora(con, momento=None):
    """Se a cópia automática deve rodar agora."""
    p = preferencias.ler(con)
    momento = momento or agora()
    if not venceu(p, momento) or vazio(con):
        return False
    falha = p["copia.ultima_falha"]
    if falha and falha["codigo"] != "indisponivel":
        # Não insiste a cada minuto em um disco cheio. PROVISORIO: ver DUVIDAS #16.
        return not timedelta(0) <= momento - ler(falha["data"]) < ESPERA_DEPOIS_DE_FALHA
    return True


def situacao(con, pasta, momento=None):
    """O que a tela e o painel mostram sobre a cópia."""
    p = preferencias.ler(con)
    momento = momento or agora()
    boa, falha, destino = p["copia.ultima_boa"], p["copia.ultima_falha"], p["copia.pasta"]
    disponivel = bool(destino) and pastas.disponivel(destino, p["copia.montagem"])
    atrasada = bool(boa) and momento - ler(boa["data"]) > timedelta(days=DIAS_PARA_AVISAR)
    if not destino:
        estado = "sem_pasta"
    elif not disponivel and venceu(p, momento):
        estado = "indisponivel"
    elif falha and not (falha["codigo"] == "indisponivel" and disponivel):
        estado = "falhou"
    elif not boa:
        estado = "nunca"
    else:
        estado = "atrasada" if atrasada else "em_dia"
    return {
        "estado": estado,
        "atrasada": atrasada,
        "ultima_boa": boa,
        "ultima_falha": falha,
        "pasta": destino,
        "disponivel": disponivel,
        "frequencia": p["copia.frequencia"],
        "guardar": p["copia.guardar"],
        "originais": p["copia.originais"],
        "sincronizada": pastas.servico_de_sincronizacao(destino) if destino else None,
        "mesmo_disco": disponivel and pastas.mesmo_disco(destino, pasta),
        "vazio": vazio(con),
        "precisa_de_atencao": estado in ("falhou", "indisponivel") or (estado != "em_dia" and not vazio(con)),
    }


# Restaurar


def perdas(con, outro):
    """O que está nos dados atuais e não está na cópia."""
    con.execute("ATTACH ? AS copia", (str(outro),))
    try:
        perdidos = {
            nome: con.execute(
                f"SELECT count(*) FROM (SELECT {campos} FROM main.{tabela} EXCEPT SELECT {campos} FROM copia.{tabela})"
            ).fetchone()[0]
            for nome, (tabela, campos) in _IDENTIDADE.items()
        }
        return {"atuais": totais(con, "main."), "da_copia": totais(con, "copia."), "perdas": perdidos}
    finally:
        con.execute("DETACH copia")


def preparar_restauracao(con, pasta, caminho, avisar=_calado):
    """Confere a cópia inteira e compara com os dados atuais. Não muda nada."""
    pronto = Path(pasta) / "temporario" / f"restaurar-{uuid.uuid4().hex}.sqlite"
    try:
        m = conferir(caminho, lambda p, t: avisar(p * 0.8, t), dados_em=pronto)
        avisar(0.82, "Conferindo os dados da cópia")
        novo = banco.conectar(pronto)
        try:
            try:
                novo.execute("PRAGMA journal_mode = DELETE")
                _conferir_dados(novo)
                # Cópias de versões antigas são convertidas aqui, fora dos dados atuais.
                banco.converter(novo)
                if novo.execute("PRAGMA foreign_key_check").fetchone():
                    raise _Danificada("Os dados da cópia não fecham entre si.")
            except sqlite3.DatabaseError as erro:
                raise _Danificada("Os dados da cópia têm um defeito.") from erro
        finally:
            novo.close()
        avisar(0.95, "Comparando com os dados atuais")
        return {
            "pronto": str(pronto),
            "arquivo": str(caminho),
            "assinatura": _assinatura(caminho),
            "data": m["data"],
            "originais": m["originais"],
            "ausentes": len(m["ausentes"]),
            **perdas(con, pronto),
        }
    except BaseException:
        pronto.unlink(missing_ok=True)
        raise


def restaurar(pasta, preparada, confirmacao, informado, avisar=_calado):
    """Troca todos os dados pelos da cópia. Quem chama garante que ninguém mais está usando."""
    exigir_confirmacao(confirmacao, PALAVRA_RESTAURAR)
    pasta, pronto = Path(pasta), Path(preparada["pronto"])
    if not pronto.is_file() or _assinatura_ou_nada(preparada["arquivo"]) != tuple(preparada["assinatura"]):
        raise ErroDeUso("A cópia mudou depois de ser conferida.", fazer="Escolha a cópia de novo.", codigo="mudou")
    atual = banco.abrir(pasta)
    try:
        if perdas(atual, pronto)["perdas"] != informado:
            raise ErroDeUso(
                "Os seus dados mudaram depois que a comparação apareceu.",
                fazer="Veja a comparação de novo antes de confirmar.",
                codigo="mudou",
            )
        avisar(0.05, "Guardando uma cópia dos dados atuais")
        anterior = _guardar_atual(atual, pasta, lambda p, t: avisar(0.05 + p * 0.5, "Guardando uma cópia dos dados atuais"))
        avisar(0.6, "Trazendo as imagens e os arquivos")
        _trazer_arquivos(preparada["arquivo"], pasta, lambda p: avisar(0.6 + p * 0.3, "Trazendo as imagens e os arquivos"))
        avisar(0.92, "Trocando os dados")
        _levar_do_atual(atual, pronto)
    finally:
        atual.close()
    _trocar(pasta, pronto)
    con = banco.abrir(pasta)
    try:
        return {"totais": totais(con), "anterior": anterior}
    finally:
        con.close()


def _assinatura_ou_nada(caminho):
    try:
        return _assinatura(caminho)
    except OSError:
        return None


def _guardar_atual(con, pasta, avisar):
    """Cópia do estado atual, com tudo, para quem se arrepender."""
    destino = pasta / "antes-de-restaurar"
    try:
        return criar(con, pasta, destino, True, avisar, inicio="antes-de-restaurar")["nome"]
    except _Danificada:
        # Os dados atuais estão com defeito, e a restauração é justamente a saída.
        # Guarda o arquivo como está e segue.
        nome = f"dados-com-defeito-{agora():%Y-%m-%d-%H%M%S}.sqlite"
        with _disco(NOS_DADOS):
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            shutil.copyfile(pasta / banco.NOME_DO_BANCO, destino / nome)
        return nome


def _trazer_arquivos(caminho, pasta, avisar):
    """Um arquivo nunca muda de conteúdo, então só entram os que faltam."""
    with zipfile.ZipFile(caminho) as z, _disco(NOS_DADOS):
        lista = [i for i in z.infolist() if i.filename.startswith("arquivos/")]
        for n, info in enumerate(lista, 1):
            nome = Path(info.filename).name
            if not arquivos.NOME_VALIDO.match(nome):
                raise _Danificada("Há um arquivo estranho dentro da cópia.")
            if not arquivos.caminho(pasta, nome).is_file():
                conteudo = z.read(info)
                if arquivos.guardar(pasta, conteudo, nome.split(".")[1]) != nome:
                    raise _Danificada("Uma parte do arquivo foi alterada ou se perdeu.")
            avisar(n / len(lista))


def _levar_do_atual(atual, pronto):
    """O que não pode voltar no tempo: os códigos já usados e a pasta de cópias deste computador."""
    sequencias = {r[0]: r[1] for r in atual.execute("SELECT name, seq FROM sqlite_sequence")}
    # PROVISORIO: ver DUVIDAS #12 (a configuração da cópia é deste computador).
    daqui = [tuple(r) for r in atual.execute("SELECT chave, valor FROM preferencia WHERE chave LIKE 'copia.%' AND chave <> 'copia.serie'")]
    novo = banco.conectar(pronto)
    try:
        with banco.gravacao(novo):
            dela = {r[0]: r[1] for r in novo.execute("SELECT name, seq FROM sqlite_sequence")}
            for nome, seq in sequencias.items():
                if nome not in dela:
                    novo.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (nome, seq))
                elif seq > dela[nome]:
                    novo.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = ?", (seq, nome))
            novo.execute("DELETE FROM preferencia WHERE chave LIKE 'copia.%' AND chave <> 'copia.serie'")
            novo.executemany("INSERT INTO preferencia (chave, valor) VALUES (?, ?)", daqui)
    finally:
        novo.close()


def _trocar(pasta, pronto):
    """A troca em si. Se os dados novos não abrirem, os antigos voltam."""
    dados = pasta / banco.NOME_DO_BANCO
    reserva = pasta / "temporario" / "antes-da-troca.sqlite"
    try:
        _juntar_em_um_arquivo(pasta)
        with _disco(NOS_DADOS):
            shutil.copyfile(dados, reserva)
            with open(pronto, "rb+") as arquivo:
                os.fsync(arquivo.fileno())
            os.replace(pronto, dados)
            _sincronizar_pasta(pasta)
    except BaseException:
        reserva.unlink(missing_ok=True)
        banco.preparar(pasta)  # volta ao modo normal de gravação, com os dados de antes
        raise
    try:
        banco.preparar(pasta)
        con = banco.abrir(pasta)
        try:
            totais(con)
        finally:
            con.close()
    except Exception:
        for resto in ("-wal", "-shm"):
            Path(f"{dados}{resto}").unlink(missing_ok=True)
        os.replace(reserva, dados)
        banco.preparar(pasta)
        raise
    reserva.unlink(missing_ok=True)


def _juntar_em_um_arquivo(pasta):
    """No modo normal, parte do que foi gravado fica em um arquivo ao lado (-wal)."""
    con = banco.abrir(pasta)
    try:
        modo = con.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
    except sqlite3.OperationalError:
        modo = None
    finally:
        con.close()
    if modo != "delete":
        raise ErroDeUso(
            "Outro programa está usando o arquivo dos dados.",
            fazer="Feche o outro programa e tente de novo.",
            codigo="em_uso",
        )


def frase_das_perdas(perdidos):
    """Para o aviso: 10 respostas e 2 questões serão perdidas."""
    nomes = {
        "respostas": ("resposta", "respostas"),
        "questoes": ("questão", "questões"),
        "provas": ("prova", "provas"),
        "anotacoes": ("anotação", "anotações"),
        "comentarios": ("comentário", "comentários"),
        "nos": ("matéria ou assunto", "matérias e assuntos"),
        "cadernos": ("caderno", "cadernos"),
        "favoritas": ("favorita", "favoritas"),
        "reportes": ("reporte", "reportes"),
    }
    partes = [numero(perdidos[c], *nomes[c]) for c in nomes if perdidos[c]]
    if not partes:
        return ""
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} e {partes[-1]}"
