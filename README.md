# Banquest

**Um banco de questões de concursos só seu, de graça, no seu computador.**

Você traz as provas, resolve pelo navegador e vê em que matéria está errando. Não tem anúncio, mensalidade nem cadastro.

> **Aviso: o Banquest é 1.300.000% vibecodado.** Todo o código foi escrito por IA. Ele tem muitos testes, mas pode ter
> defeitos. Faça cópias de segurança (em Preferências) e conte o problema em
> [Issues](https://github.com/realBruno/banquest/issues).

![Tela inicial do Banquest](imagens/inicio.png)

## O que dá para fazer

- Resolver questões e ver na hora se acertou.
- Filtrar por matéria, banca, cargo e ano, e montar cadernos.
- Fazer simulados com tempo.
- Rever o que errou no dia certo, com o mesmo método do Anki.
- Ver o que cada banca mais cobra.
- Estudar pelo celular, na rede de casa.

| | |
|---|---|
| ![Uma questão respondida, com a alternativa certa em verde](imagens/questao.png) | ![Estatísticas de acertos por matéria](imagens/estatisticas.png) |
| ![O que a banca mais cobra](imagens/raio-x.png) | ![Tema escuro](imagens/inicio-escuro.png) |

*As questões das imagens são inventadas.*

## Como instalar

1. Instale o [Docker Desktop](https://www.docker.com/products/docker-desktop/) e abra-o. É um programa gratuito para
   uso pessoal que prepara tudo o que o Banquest precisa.
2. Nesta página, clique no botão verde **Code** e depois em **Download ZIP**. Extraia o arquivo.
3. Abra o terminal dentro da pasta extraída. No Windows, clique na pasta com o botão direito e escolha
   **Abrir no Terminal**.
4. Copie o comando abaixo, cole no terminal e aperte Enter:

   ```bash
   docker compose -f compose.portas.yaml up -d
   ```

5. Abra **http://localhost:8641** no navegador e guarde nos favoritos.

A primeira vez demora alguns minutos. Depois, o Banquest liga sozinho junto com o Docker: é só abrir o endereço. Travou em algum passo? Veja o [guia de instalação](INSTALAR.md), que também explica
o Linux.

## Onde conseguir provas de graça

O Banquest vem **sem nenhuma questão**. As bancas publicam as provas antigas e os gabaritos nos sites delas, e qualquer
pessoa pode baixar. Entre no site, abra um concurso já encerrado e baixe dois arquivos: a **prova** e o **gabarito
definitivo**.

| Banca | Onde atua mais | Site |
|---|---|---|
| FGV | todo o Brasil | [conhecimento.fgv.br](https://conhecimento.fgv.br/concursos) |
| Cebraspe (antigo Cespe) | todo o Brasil | [concursos encerrados](https://www.cebraspe.org.br/concursos/encerrado) e [concursos antigos](https://cdn.cebraspe.org.br/concursos/_antigos/) |
| IADES | Distrito Federal | [iades.com.br](https://iades.com.br) |
| MS Concursos | vários estados | [msconcursos.com.br](https://www.msconcursos.com.br/antigo/) |
| Fundação CEFETMINAS | Minas Gerais | [fundacaocefetminas.org.br](https://concurso5.fundacaocefetminas.org.br/site/processo_seletivo.aspx) |
| COSEAC (UFF) | Rio de Janeiro | [coseac.uff.br](https://portal.coseac.uff.br) |
| IFSP | São Paulo | [concursopublico.ifsp.edu.br](https://concursopublico.ifsp.edu.br/editais) |
| NC (UFPR) | Paraná | [nc.ufpr.br](https://servicos.nc.ufpr.br) |
| Coperve (UFSC) | Santa Catarina | [coperve.ufsc.br](https://coperve.ufsc.br/outros-concursos/) |
| Instituto Verbena (UFG) | Goiás | [institutoverbena.ufg.br](https://sistemas.institutoverbena.ufg.br/cms/home) |
| COPEVE (UFAL) | Alagoas | [copeve.ufal.br](https://copeve.ufal.br) |
| CEV (UECE) | Ceará | [cev.uece.br](https://www.cev.uece.br) |
| Cetrede | Ceará | [cetredeneoconcursos.com.br](https://www.cetredeneoconcursos.com.br) |
| NUCEPE (UESPI) | Piauí | [nucepe.uespi.br](https://nucepe.uespi.br) |
| FUNCERN | Rio Grande do Norte | [funcern.br](https://funcern.br/concursos/) |
| CEPS (UFPA) | Pará | [ceps.ufpa.br](https://ceps.ufpa.br) |

Sua banca não está aqui? Procure "provas anteriores" e o nome dela. O
[PCI Concursos](https://www.pciconcursos.com.br/provas/) também reúne provas de muitas bancas. Lá, baixe você mesmo, pelo
navegador: o site pede que robôs não baixem os PDFs, e isso inclui a sua IA.

## Como colocar as provas no Banquest

1. No menu, clique em **Importar**.
2. Em **PDF da prova**, clique em **Ler PDF da prova**, preencha os dados e escolha a prova e o gabarito. Tem muitas?
   Use **Várias provas** e escolha todos os arquivos de uma vez.
3. Confira as questões. A página original aparece ao lado, e nada é gravado antes de você revisar.

Só quer ver como funciona? Em **Usar planilha**, escolha o arquivo `prova-inventada.xlsx`, da pasta `exemplo`.

## Peça para a sua IA fazer isso

Um assistente de IA que mexe nos arquivos do computador, como o Claude Code, o Codex ou o Gemini CLI, pode baixar as
provas para você. Um chat comum no navegador normalmente não consegue.

Abra o assistente na pasta do Banquest, troque o que está entre colchetes e envie:

```text
Quero encher o meu Banquest com questões de concursos.

Antes de tudo, leia o arquivo PARA-A-IA.md desta pasta e siga as regras dele.

Vou fazer concurso para [cargo], de [órgão ou cidade]. A banca é [banca, ou "ainda não sei"].

Ache até 10 provas parecidas, com o gabarito definitivo, só em sites que permitem baixar. Guarde tudo na pasta
provas-para-importar. No fim, me diga de onde veio cada prova, o que você não conseguiu baixar e por quê, e me ensine
passo a passo a importar.
```

O `PARA-A-IA.md` manda a IA respeitar as regras de cada site, ir devagar, não burlar senha nem "não sou um robô" e
**nunca inventar questão**. Mesmo assim, confira: a IA erra.

Deu certo? Para trazer mais, peça "agora faça o mesmo com mais 10 provas".

## Antes de usar

- As provas que você baixar são para o seu estudo. Não republique os arquivos nem as questões.
- A leitura do PDF às vezes junta um título ao enunciado ou estraga uma fórmula. Na dúvida, vale a prova original.
- Suas questões e respostas ficam só no seu computador. Faça cópias de segurança.

## Para quem programa

Veja [CONTRIBUIR.md](CONTRIBUIR.md). A licença é a [AGPL-3.0](LICENSE).
