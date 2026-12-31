# AGENTS.md

Instruções para agentes de IA que trabalham neste repositório.

Código do acervo da legislação brasileira em Markdown: os scripts Python que baixam, convertem, auditam e medem as normas, guardadas em repositórios próprios. O `README.md` descreve o formato, as fontes e as pendências; o `scripts/README.md` descreve os prefixos dos nomes dos scripts.

## Repositórios

| Repositório | Conteúdo | Tamanho (31/12/2026) |
| --- | --- | --- |
| `leis-abertas` (este) | código, plano, issues e relatórios | ~750 arquivos, `.git` de ~18 MB |
| `legislacao-federal` | Constituição, `federal/`, `reguladores/`, `jurisprudencia/`, `tratados/` | ~477 mil arquivos, `.git` de ~0,8 GB |
| `legislacao-<uf>` (27) | `estaduais/` e `municipais/` de cada UF | ~742 mil arquivos, `.git`s de ~1 GB |

Os clones ficam lado a lado, e `scripts/ligar_repositorios.py` cria neste os links que os scripts usam. Não percorra com `find`, `grep` ou `git add .` um repositório de legislação inteiro: limite sempre a uma pasta.

**Onde entra cada mudança:** código, plano e issues, aqui. Normas e `_falhas.jsonl`, no repositório da UF ou no federal. As exceções são `municipais/_falhas.jsonl`, `municipais/_edicoes.jsonl` (o registro por edição de diário municipal) e `municipais/_reparos_colunas.json` (o registro das reconciliações e liberações), versionados aqui.

Os originais baixados e as provas de auditoria do acervo anterior à divisão estão em [`ctresb/leis`](https://github.com/ctresb/leis).

## Comandos

Rode tudo a partir da raiz. Não há build nem lint. O GitHub Actions roda os testes em cada PR (`.github/workflows/testes.yml`).

As dependências ficam no `pyproject.toml` e são instaladas com o [uv](https://docs.astral.sh/uv/):

```sh
uv sync                    # só a coleta
uv sync --group auditoria  # coleta e auditorias
uv sync --group test       # coleta, auditorias e testes
```

Use `uv run python -I` nos scripts que precisam de bibliotecas, com `--group auditoria` ou `--group test` conforme o caso: o `python3` do sistema não enxerga o ambiente instalado. Os demais rodam com `python3 -I`.

```sh
# criar os links para os repositórios de legislação clonados ao lado
python3 -I scripts/ligar_repositorios.py

# um arquivo de teste
uv run --group test python -I -m unittest discover -s scripts -p test_progresso_integralidade.py
uv run --group test python -I -m unittest discover -s scripts/estados -p test_ba_numero_epigrafe.py

# um só teste, por parte do nome
uv run --group test python -I -m unittest discover -s scripts -p test_progresso_integralidade.py -k excesso

# toda a suíte (segundos); são dois diretórios
uv run --group test python -I -m unittest discover -s scripts -p 'test_*.py'
uv run --group test python -I -m unittest discover -s scripts/estados -p 'test_*.py'

# auditar uma pasta ou o stage dos repositórios de legislação
python3 -I scripts/auditar.py estaduais/MS
python3 -I scripts/auditar.py --staged

# medir o acervo sem gravar nada
python3 -I scripts/progresso.py --conferir

# compilar o OCR (só macOS)
mkdir -p scripts/bin && swiftc -O scripts/ocr.swift -o scripts/bin/ocr
```

- **A suíte passa em um clone só deste repositório.** O teste que precisa de um arquivo do acervo ou de uma dependência não instalada é pulado, com o nome na mensagem. Use `pular_se_faltar`, de `scripts/pular.py`.
- `normalizar.py`, `corrigir_ocr.py` e `corrigir_datas_invalidas.py` só simulam, a menos que recebam `--aplicar`. **`reconverter.py` e `relatorio.py` gravam direto.**
- `PROGRESSO.md` e `progresso.svg` são gravados por `python3 -I scripts/progresso.py`, que exige todos os links.

## Arquitetura

**Fluxo:** um coletor baixa o original, `comum.py` e `html2md.py` o convertem, e o resultado é um `.md` com cabeçalho YAML na pasta da esfera. O original comprimido vai para `_fonte/`, o que permite refazer a conversão com `reconverter.py` sem baixar de novo.

- **`scripts/pastas.py` é a única fonte das pastas divididas por mês, classe ou faixa** (as séries de `SERIES`); o resto é `<tipo>/<ano>/`. `dividir_pastas.py --aplicar` move o que estiver fora do lugar: rode-o depois de `normalizar.py --aplicar`, e antes de coletar num clone de legislação ainda na estrutura antiga, ou o coletor baixa tudo de novo.
- **`scripts/repositorios.py` é a única fonte da tabela de links.** Um `os.walk` que parta de uma pasta acima deles precisa de `followlinks=True`, e o `rg`, de `--follow --no-ignore`.
- **Todo coletor estende `Coletor`** (`scripts/coletor.py`): declara os `destinos` e implementa `coletar`; `rodar()` confere os links antes. Coletor novo entra na lista de `scripts/test_coletores_exigem_links.py`, que falha se faltar.
- **`scripts/plano.py` é a única fonte de verdade do escopo.** Cada `Item` liga um tipo de norma a uma pasta, uma meta e uma fonte. `progresso.py` mede o acervo contra ele e acusa pastas que nenhum item cobre. Um tipo de norma novo entra primeiro ali. Mudar uma `meta` exige evidência do índice oficial; não a reduza ao volume coletado.
- **`scripts/comum.py` concentra o que os coletores dividem:** `Rede` e `Limitador` (rede com limite de taxa), `CANONICO` (vocabulário de `tipo` e nomes de pasta, definido em `scripts/vocabulario.py`), `documento_para_md` (escolhe entre HTML, PDF, imagem e OCR), `gravar` (cabeçalho e escrita atômica) e `executar` (paralelismo e registro em `_falhas.jsonl`). `normalizar.py` reaplica o mesmo `CANONICO` ao acervo já gravado.
- **Coletores:** `baixar_*.py` para as fontes federais e municipais; `estados/<uf>.py` para os estados, com `sapl.py` e `spl_agape.py` atendendo várias UFs. A docstring de cada um documenta a API ou o caminho usado. Todos são retomáveis e pulam o que já existe.
- **Diários das associações de municípios:** `baixar_municipal.py` usa `extrair_diario_municipal.py` para reconstruir o texto do PDF por coordenadas, separa os atos pelo "Código Identificador" e grava uma norma por arquivo. Um layout ambíguo deve falhar, e não gerar texto errado. Tudo o que decide a classificação fica em `classificador_municipal.py`, `vocabulario.py`, `data_extenso.py` e `data_do_corpo.py`, que só usam a biblioteca padrão: o `sha256_classificador` das normas é o SHA-256 dos quatro, e mudá-los faz as edições já coletadas pedirem reconciliação. O caminho do arquivo não entra nessa impressão: mudá-lo exige migrar o que já foi gravado.
- **O limite de taxa é por servidor, não por processo.** Rodar dois coletores contra o mesmo servidor não aumenta o ritmo, eles só esperam um pelo outro; `fila.sh` existe para encadeá-los.
- **`scripts/limites_de_requisicao/intervalos.json`** é o único lugar do ritmo de cada site. `scripts/ritmo.py` o aplica a toda requisição do `urllib`: um coletor importa `comum` ou `ritmo`, usa `ritmo.criar_opener` no lugar de `build_opener` e não fixa taxa no código.

Scripts com data, versão (`_v2`) ou `privado` no nome pertencem a um lote já publicado e servem para verificá-lo de novo. Não os use como base para uma coleta nova.

## Testes

Este projeto **não usa specs de aceite** (BDD, arquivos `.feature`): não peça nem escreva. Cubra o comportamento novo com testes `unittest`, sem rede.

## Regras do acervo

- **Bloqueios de acesso automatizado não são contornados.**
- `titulo`, `tipo`, `numero`, `data`, `versao_texto`, `fonte` e `baixado_em` são obrigatórios no cabeçalho, e a ordem dos campos é fixa. `data` fica vazia quando a fonte não informa.
- Não deduza o que a fonte não diz, como data, revogação ou vigência. `revogada: null` é um valor válido.
- O que não pôde ser obtido ganha uma linha, com o motivo, no `_falhas.jsonl` da pasta, que é versionado.
- `_fonte/`, `_indice/` e `_referencias/` estão no `.gitignore`, mas há arquivos versionados pontualmente dentro delas (no `legislacao-rs` e, aqui, os manifestos e revisões em `municipais/_indice/_reconciliacao-geometria/`). Não os apague como se fossem cache. Num clone novo, quase todos os originais faltam.
- O `.gitattributes` preserva os bytes de snapshots oficiais, conferidos por SHA-256. Não os reformate.
- `PROGRESSO.md`, `progresso.svg`, `COBERTURA.md` e `estatisticas.html` são gerados; não os edite à mão.
- Cada pasta tem um `README.md` que não é norma. Todo script que percorra os `.md` do acervo deve ignorá-lo.
- Normas novas entram em commits de lote, um por coleta, e não um commit por norma.

## Pull requests

- **`git worktree` só neste repositório, e criado ao lado dos clones** (`git worktree add ../leis-abertas-<branch>`), nunca dentro dele, onde os links não encontram os clones. Depois rode `python3 -I scripts/ligar_repositorios.py` no worktree. Os links apontam para os mesmos clones de legislação: não use worktrees para coletar ou commitar em paralelo no mesmo `legislacao-*`, e neles crie a branch no próprio checkout.
- **Toda PR é mesclada com squash.** O título do commit segue o formato `Close #issue: Headline (#PR)`, em que `#issue` é o número da issue e `#PR` o da PR. Por exemplo: `Close #4: Registra os limites de requisição de cada site de legislação (#6)`. Se a PR não tiver issue, omita o prefixo `Close #issue:`.

## OCR indisponível

O OCR de PDFs escaneados só existe no macOS e precisa ser compilado (veja Comandos). Sem `scripts/bin/ocr`, ou quando ele termina com erro ou excede o tempo limite, o documento que precisa de OCR não é convertido, e o motivo registrado começa com `OCR indisponível:`, seguido da causa. Um arquivo que o programa não consegue abrir é registrado como `documento ilegível:`, porque rodar de novo não resolve. PDFs com texto e páginas HTML continuam sendo convertidos. Um PDF curto, com menos de 300 caracteres por página, é tratado como escaneado.

O `ocr.swift` termina com erro se qualquer página falhar. Quem já o compilou precisa compilar de novo.
