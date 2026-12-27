# Banquest

> **Aviso: o Banquest é 1.300.000% vibecodado.** Todo o código foi escrito por IA, a partir de pedidos em conversa. Tem
> muitos testes automáticos, mas pode ter defeitos. Faça cópias de segurança e, se achar um problema, abra uma issue.

Banco de questões de concursos que roda no seu computador. Você importa as provas e os gabaritos, resolve pelo
navegador e acompanha o seu desempenho. As questões, as respostas e as anotações ficam só na sua máquina.

**O Banquest vem sem nenhuma questão.** O conteúdo é você quem traz, das provas e dos gabaritos oficiais que as bancas
publicam.

## Telas

As questões, os órgãos e as bancas das imagens são inventados.

![Tela inicial: cadernos abertos por último, desempenho dos últimos sete dias e calendário da meta de estudo](imagens/inicio.png)

| Resolver | Estatísticas |
|---|---|
| ![Questão de múltipla escolha respondida, com a alternativa certa em verde](imagens/questao.png) | ![Porcentagem de acertos, acertos e erros e gráfico por matéria](imagens/estatisticas.png) |
| **Raio-X da banca** | **Tema escuro** |
| ![Matérias que a banca mais cobra, com a porcentagem de cada uma](imagens/raio-x.png) | ![A tela inicial no tema escuro](imagens/inicio-escuro.png) |

<img src="imagens/celular.png" alt="Uma questão aberta no celular" width="280">

## O que ele faz

- **Importar:** lê a prova e o gabarito em PDF, ou uma planilha do Excel. Você confere tudo antes de gravar. Dá para
  importar várias provas de uma vez, e ele avisa quando uma prova parece já existir.
- **Resolver:** questões de múltipla escolha e de certo ou errado, com anotações e comentários.
- **Encontrar:** busca por palavra e filtros por matéria, assunto, banca, órgão, cargo e ano.
- **Organizar:** cadernos, pastas, provas completas e simulados com tempo.
- **Revisar:** revisão espaçada com o FSRS-6, o algoritmo usado pelo Anki.
- **Acompanhar:** estatísticas de acertos e o raio-X da banca, com o que cada uma mais cobra.
- **Classificar:** sugere a matéria das questões novas a partir das que você já classificou.
- **Guardar:** cópia de segurança em um arquivo só, e uso pelo celular na rede de casa.

## Instalar

Com o Docker, dentro da pasta do programa:

```bash
docker compose up -d
```

Depois, abra **http://localhost:8641**. O passo a passo, o Windows, o Mac e o jeito sem Docker estão em
[INSTALAR.md](INSTALAR.md).

## Experimentar

A pasta [`exemplo`](exemplo) tem uma prova inventada de 40 questões (`prova-inventada.xlsx`), o gabarito e uma árvore de
matérias. No Banquest, vá em Importar e escolha a planilha.

## Provas em quantidade

Além da tela de importação, há comandos para quem tem muitas provas:

| Comando | O que faz |
|---|---|
| `python -m programa.coletar` | baixa provas e gabaritos do site oficial de algumas bancas, devagar |
| `python -m programa.ler_provas BANCA` | lê os PDFs baixados, sem mexer nos seus dados |
| `python -m programa.trazer_provas BANCA` | grava as provas lidas (com o programa fechado) |
| `python -m programa.classificar_todas` | sugere a matéria de todas as questões sem matéria |

Faça uma cópia de segurança antes de gravar. Respeite as regras de uso de cada site e os direitos sobre as provas: as
questões que você importar são para o seu estudo.

A leitura de PDF erra. Os defeitos mais comuns são títulos e rodapés colados no enunciado, fórmulas quebradas e provas
escaneadas, que não têm texto para ler. Confira uma amostra antes de confiar em um lote.

## Testes

```bash
.venv/bin/pip install -r requisitos-testes.txt
```

```bash
.venv/bin/playwright install chromium
```

```bash
.venv/bin/python -m pytest
```

Todas as questões dos testes são inventadas.

## Para quem for ler o código

Python com a biblioteca padrão e SQLite no servidor, e JavaScript sem framework nas telas. As únicas dependências são o
PyMuPDF e o openpyxl. Alguns comentários citam `PLANO.md`, `DUVIDAS` e uma especificação: são notas internas do projeto,
que não fazem parte deste repositório.

## Licença

[AGPL-3.0](LICENSE). Quem mudar o programa e oferecer a versão mudada a outras pessoas, mesmo pela internet, precisa
abrir o código dela também.
