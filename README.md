# Banquest

Plataforma gratuita e de código aberto para estudar para concursos públicos com provas anteriores. Funciona no seu
computador, pelo navegador, sem cadastro, assinatura ou anúncios.

> **Aviso:** o Banquest é 100% vibecodado: todo o código foi escrito por IA. Há uma bateria extensa de testes
> automáticos, mas pode haver defeitos. Mantenha cópias de segurança e relate problemas em
> [Issues](https://github.com/realBruno/banquest/issues).

![Tela inicial do Banquest](imagens/inicio.png)

## Recursos

- **Questões:** resolução com correção imediata, comentários, anotações e reporte de questões com erro.
- **Filtros e cadernos:** seleção por matéria, assunto, banca, cargo, órgão e ano.
- **Simulados:** provas com tempo marcado.
- **Revisão espaçada:** agenda cada questão com o FSRS, o algoritmo usado pelo Anki.
- **Estatísticas:** desempenho por matéria e evolução ao longo do tempo.
- **Raio-X da banca:** os assuntos que cada banca mais cobra.
- **Celular:** acesso pela rede de casa.

| | |
|---|---|
| ![Questão respondida, com a alternativa certa em verde](imagens/questao.png) | ![Estatísticas de acertos por matéria](imagens/estatisticas.png) |
| ![Assuntos que a banca mais cobra](imagens/raio-x.png) | ![Tema escuro](imagens/inicio-escuro.png) |

*As questões das imagens são inventadas.*

## Instalação

1. Instale e abra o [Docker Desktop](https://www.docker.com/products/docker-desktop/), gratuito para uso pessoal.
2. Nesta página, clique em **Code**, depois em **Download ZIP**, e extraia o arquivo.
3. Abra o terminal na pasta extraída. No Windows, clique nela com o botão direito e escolha **Abrir no Terminal**.
4. Execute o comando:

   ```bash
   docker compose -f compose.portas.yaml up -d
   ```

5. Acesse **http://localhost:8641** no navegador.

A primeira execução leva alguns minutos. Nas seguintes, o Banquest inicia junto com o Docker. O
[guia de instalação](INSTALAR.md) traz mais detalhes, inclusive para Linux.

## Onde obter as provas

O Banquest não vem com questões. As bancas publicam em seus sites as provas e os gabaritos de concursos encerrados, e o
acesso é gratuito. Para cada concurso, baixe a **prova** e o **gabarito definitivo**.

| Banca | Atuação principal | Site |
|---|---|---|
| FGV | nacional | [conhecimento.fgv.br](https://conhecimento.fgv.br/concursos) |
| Cebraspe (antigo Cespe) | nacional | [concursos encerrados](https://www.cebraspe.org.br/concursos/encerrado) e [concursos antigos](https://cdn.cebraspe.org.br/concursos/_antigos/) |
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

Para outras bancas, procure a página de concursos encerrados no site oficial. O
[PCI Concursos](https://www.pciconcursos.com.br/provas/) reúne provas de muitas bancas, mas não permite que programas
baixem os PDFs. Nesse site, faça o download manualmente.

## Importar as provas

1. No menu, abra **Importar**.
2. Em **PDF da prova**, clique em **Ler PDF da prova**, preencha os dados e selecione a prova e o gabarito. Para importar
   muitos arquivos de uma vez, use **Várias provas**.
3. Confira as questões. A página original aparece ao lado, e nada é gravado antes da sua revisão.

Para testar sem baixar nada, importe a planilha `exemplo/prova-inventada.xlsx` em **Usar planilha**.

## Usar um assistente de IA

Assistentes que trabalham com os arquivos do computador, como Claude Code, Codex e Gemini CLI, podem localizar e baixar
as provas. Abra o assistente na pasta do Banquest, preencha os colchetes e envie:

```text
Quero importar provas de concursos para o Banquest.

Antes de começar, leia o arquivo PARA-A-IA.md desta pasta e siga as regras dele.

Vou prestar concurso para [cargo], de [órgão ou cidade]. A banca é [banca, ou "ainda não definida"].

Encontre até 10 provas semelhantes, com o gabarito definitivo, apenas em sites que permitem o download. Salve os
arquivos na pasta provas-para-importar. No final, informe a origem de cada prova, o que não foi possível baixar e o
motivo, e explique como importar.
```

O arquivo [PARA-A-IA.md](PARA-A-IA.md) orienta o assistente a respeitar as regras de cada site, a não contornar bloqueios
e a nunca inventar questões. Ainda assim, confira o resultado.

## Cuidados

- **Uso das provas:** use-as para o seu estudo. Não republique os arquivos nem as questões.
- **Leitura de PDF:** pode haver erros, principalmente em fórmulas e tabelas. Em caso de dúvida, consulte a prova original.
- **Seus dados:** questões, respostas e anotações ficam apenas no seu computador. Configure as cópias de segurança em
  **Preferências**.

## Desenvolvimento e licença

As instruções para quem quer contribuir estão em [CONTRIBUIR.md](CONTRIBUIR.md). O Banquest é distribuído sob a licença
[AGPL-3.0](LICENSE).
