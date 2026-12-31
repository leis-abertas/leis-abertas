# AGENTS.md

Instruções para agentes de IA que trabalham neste repositório.

Acervo da legislação brasileira em Markdown, mais os scripts Python que baixam, convertem, auditam e medem esse acervo. O `README.md` descreve o formato, as fontes e as pendências; o `scripts/README.md` descreve os prefixos dos nomes dos scripts.

## Tamanho do repositório

São ~1,49 milhão de arquivos versionados e um `.git` de ~8,5 GB. Não percorra a raiz inteira com `find`, `grep` ou `git add .`: limite sempre a uma pasta. O código está todo em `scripts/`.

## Comandos

Rode tudo a partir da raiz. Não há build, lint nem CI.

As dependências ficam no `pyproject.toml` e são instaladas com o [uv](https://docs.astral.sh/uv/):

```sh
uv sync                    # só a coleta
uv sync --group auditoria  # coleta e auditorias
uv sync --group test       # coleta, auditorias e testes
```

Use `uv run python -I` nos scripts que precisam de bibliotecas, com `--group auditoria` ou `--group test` conforme o caso: o `python3` do sistema não enxerga o ambiente instalado. Os demais rodam com `python3 -I`.

```sh
# um arquivo de teste
uv run --group test python -I -m unittest discover -s scripts -p test_progresso_integralidade.py
uv run --group test python -I -m unittest discover -s scripts/estados -p test_ba_numero_epigrafe.py

# um só teste, por parte do nome
uv run --group test python -I -m unittest discover -s scripts -p test_progresso_integralidade.py -k excesso

# toda a suíte (segundos); são dois diretórios
uv run --group test python -I -m unittest discover -s scripts -p 'test_*.py'
uv run --group test python -I -m unittest discover -s scripts/estados -p 'test_*.py'

# auditar uma pasta ou exatamente o que vai entrar no próximo commit
python3 -I scripts/auditar.py estaduais/MS
python3 -I scripts/auditar.py --staged

# medir o acervo sem gravar nada
python3 -I scripts/progresso.py --conferir

# compilar o OCR (só macOS)
mkdir -p scripts/bin && swiftc -O scripts/ocr.swift -o scripts/bin/ocr
```

- **A suíte completa já falha na `main`.** Há testes que dependem de arquivos ausentes num clone novo e outros que falham por motivos próprios. Compare com o resultado de antes da sua mudança.
- `normalizar.py`, `corrigir_ocr.py` e `corrigir_datas_invalidas.py` só simulam, a menos que recebam `--aplicar`. **`reconverter.py` e `relatorio.py` gravam direto.**
- O hook em `.githooks/pre-commit` atualiza `PROGRESSO.md` e `progresso.svg` e os inclui no commit. Ele só roda com `git config core.hooksPath .githooks`.

## Arquitetura

**Fluxo:** um coletor baixa o original, `comum.py` e `html2md.py` o convertem, e o resultado é um `.md` com cabeçalho YAML na pasta da esfera. O original comprimido vai para `_fonte/`, o que permite refazer a conversão com `reconverter.py` sem baixar de novo.

- **`scripts/plano.py` é a única fonte de verdade do escopo.** Cada `Item` liga um tipo de norma a uma pasta, uma meta e uma fonte. `progresso.py` mede o acervo contra ele e acusa pastas que nenhum item cobre. Um tipo de norma novo entra primeiro ali. Mudar uma `meta` exige evidência do índice oficial; não a reduza ao volume coletado.
- **`scripts/comum.py` concentra o que os coletores dividem:** `Rede` e `Limitador` (rede com limite de taxa), `CANONICO` (vocabulário de `tipo` e nomes de pasta), `documento_para_md` (escolhe entre HTML, PDF, imagem e OCR), `gravar` (cabeçalho e escrita atômica) e `executar` (paralelismo e registro em `_falhas.jsonl`). `normalizar.py` reaplica o mesmo `CANONICO` ao acervo já gravado.
- **Coletores:** `baixar_*.py` para as fontes federais e municipais; `estados/<uf>.py` para os estados, com `sapl.py` e `spl_agape.py` atendendo várias UFs. A docstring de cada um documenta a API ou o caminho usado. Todos são retomáveis e pulam o que já existe.
- **Diários das associações de municípios:** `baixar_municipal.py` usa `extrair_diario_municipal.py` para reconstruir o texto do PDF por coordenadas, separa os atos pelo "Código Identificador" e grava uma norma por arquivo. Um layout ambíguo deve falhar, e não gerar texto errado.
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
- `_fonte/`, `_indice/` e `_referencias/` estão no `.gitignore`, mas há arquivos versionados pontualmente dentro delas, como provas de auditoria. Não os apague como se fossem cache. Num clone novo, quase todos os originais faltam.
- O `.gitattributes` preserva os bytes de snapshots oficiais, conferidos por SHA-256. Não os reformate.
- `PROGRESSO.md`, `progresso.svg`, `COBERTURA.md` e `estatisticas.html` são gerados; não os edite à mão.
- Cada pasta tem um `README.md` que não é norma. Todo script que percorra os `.md` do acervo deve ignorá-lo.
- Normas novas entram em commits de lote, um por coleta, e não um commit por norma.

## Pull requests

- **Não use `git worktree`:** o repositório é grande demais para uma segunda cópia dos arquivos. Crie a branch no próprio checkout.
- **Toda PR é mesclada com squash.** O título do commit segue o formato `Close #issue: Headline (#PR)`, em que `#issue` é o número da issue e `#PR` o da PR. Por exemplo: `Close #4: Registra os limites de requisição de cada site de legislação (#6)`. Se a PR não tiver issue, omita o prefixo `Close #issue:`.

## Problema conhecido

Sem `scripts/bin/ocr`, `comum.py` não faz OCR de PDFs escaneados: recusa a maioria com um motivo errado e pode gravar texto incompleto (issue #5). Compile o OCR antes de coletar PDFs.
