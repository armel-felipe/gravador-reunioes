# Lista de participantes nas notas e versão Word — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Adicionar uma lista padrão de participantes ao início de toda nota Markdown e criar uma versão Word desta reunião com Felipe Armel e Rodrigo identificados.

**Architecture:** A geração da nota adicionará uma seção `Participantes` após o título, usando a transcrição diarizada para listar rótulos `SPEAKER_XX` e a presença de um arquivo de microfone válido para incluir Felipe Armel. A criação DOCX será uma transformação derivada, guiada pela skill existente, preservando o Markdown e os rótulos de fala sem mapeamento confirmado.

**Tech Stack:** Python 3, pytest, Markdown, `python-docx` (se disponível no ambiente) para o `.docx`.

## Global Constraints

- Nunca ler, expor, editar ou versionar `.env`.
- `99_material/` é material gerado: não apagar, mover ou reorganizar sem pedido explícito.
- Preservar a nota Markdown e transcrição como fontes; a cópia Word é derivada.
- Não atribuir rótulos diarizados a nomes com base apenas em sotaque, contexto fraco ou presença de arquivo de microfone.
- Não sobrescrever arquivos existentes; selecionar nome de saída novo se necessário.
- Atualizar a skill somente em `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`, sem reformatar ou substituir os arquivos de trabalho já existentes nessa pasta.
- Executar os testes do projeto: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v` e `node --test extension/*.test.js`.

---

## Arquivos e responsabilidades

- `scripts/notas.py`: construir a seção padrão de participantes e inseri-la no documento final após o título.
- `scripts/test_notas.py`: cobrir extração dos rótulos, presença/ausência do microfone, seção vazia/fallback e inserção em `main`.
- `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`: definir o fluxo de identificação assistida para DOCX ou pedido explícito, mantendo desconhecidos como `SPEAKER_XX`.
- `99_material/2026_11_17_20_10_ralfton_-_checkpoint/notas/2026_11_17_20_10_ralfton_-_checkpoint.md`: acrescentar a seção padrão sem modificar o restante.
- `99_material/2026_11_17_20_10_ralfton_-_checkpoint/notas/2026_11_17_20_10_ralfton_-_checkpoint_identificada.docx`: criar a versão Word derivada com a lista Felipe Armel e Rodrigo.

### Task 1: Adicionar lista padrão ao pipeline Markdown

**Files:**
- Modify: `scripts/notas.py`
- Test: `scripts/test_notas.py`

**Interface:**
- Add `montar_secao_participantes(transcricao: str, microfone_capturado: bool) -> str`, devolvendo cabeçalho `## Participantes` e uma entrada por rótulo speaker encontrado, sem duplicatas.
- A função inclui `Felipe Armel (microfone)` quando `microfone_capturado` for verdadeiro. Não associa esse nome a `SPEAKER_XX`.
- A função mantém participantes diarizados sem nome como `SPEAKER_XX`; se não houver entradas, inclui `Não foi possível identificar os participantes pela transcrição.`
- Add `inserir_secao_participantes(notas: str, secao: str) -> str`, colocando a seção após o primeiro título Markdown e sem duplicar seção existente.

- [ ] **Step 1: Escrever testes falhando para extração e composição**

```python
def test_montar_secao_participantes_lista_speakers_e_microfone():
    transcricao = (
        "**[00:00:00] SPEAKER_00:** fala\n"
        "**[00:00:01] SPEAKER_01:** fala\n"
        "**[00:00:02] SPEAKER_00:** fala repetida"
    )
    secao = montar_secao_participantes(transcricao, microfone_capturado=True)
    assert secao == (
        "## Participantes\n\n"
        "- Felipe Armel (microfone)\n"
        "- SPEAKER_00\n"
        "- SPEAKER_01"
    )


def test_montar_secao_participantes_sem_microfone_nao_inclui_felipe():
    secao = montar_secao_participantes(
        "**[00:00:00] SPEAKER_02:** fala",
        microfone_capturado=False,
    )
    assert "Felipe Armel" not in secao
    assert "- SPEAKER_02" in secao


def test_inserir_secao_participantes_apos_titulo_sem_duplicar():
    notas = "# Notas — evento\n\n## Resumo executivo\n\nResumo.\n"
    secao = "## Participantes\n\n- Felipe Armel (microfone)"
    resultado = inserir_secao_participantes(notas, secao)
    assert resultado.startswith("# Notas — evento\n\n## Participantes\n")
    assert resultado.count("## Participantes") == 1
    assert "## Resumo executivo" in resultado
```

- [ ] **Step 2: Executar os testes focados e confirmar falha**

Run: `.venv/bin/python -m pytest scripts/test_notas.py -k 'participantes' -q`

Expected: FAIL inicialmente porque as funções de composição ainda não existem.

- [ ] **Step 3: Implementar parsing e inserção mínima**

Extrair rótulos com regex ancorada ao formato diarizado, preservar ordem de primeira ocorrência, eliminar repetidos; inserir a seção apenas depois da primeira linha de título `# `.

```python
def montar_secao_participantes(transcricao: str, microfone_capturado: bool) -> str:
    speakers = list(dict.fromkeys(re.findall(
        r"^\*\*\[[^\]]+\]\s+(SPEAKER_\d+):\*\*",
        transcricao,
        flags=re.MULTILINE,
    )))
    participantes = ["- Felipe Armel (microfone)"] if microfone_capturado else []
    participantes.extend(f"- {speaker}" for speaker in speakers)
    if not participantes:
        participantes.append("- Não foi possível identificar os participantes pela transcrição.")
    return "## Participantes\n\n" + "\n".join(participantes)
```

Fazer `inserir_secao_participantes` localizar o título inicial, ignorar/inserir a seção `Participantes` sem tocar no texto restante. Em `main`, detectar captura pelo caminho `paths["evento"] / "audio" / "bruto" / f"{nome_base}_mic.pcm"` somente se o arquivo existir e tiver tamanho maior que zero; inserir a seção antes de `_write_notes_atomic`.

- [ ] **Step 4: Adicionar teste de integração de `main`**

No teste existente `test_main_model_override_only_changes_in_memory_config`, ampliar o `audio_paths` fake para fornecer `evento` apontando a `tmp_path`, criar um PCM não vazio, e verificar que a nota começa por título + seção Felipe + speaker diarizado. Acrescentar o teste correspondente sem arquivo PCM e confirmar que Felipe não aparece.

- [ ] **Step 5: Rodar testes de notas**

Run: `.venv/bin/python -m pytest scripts/test_notas.py -v`

Expected: PASS, sem regressões nos testes de map-reduce e gravação atômica.

### Task 2: Ajustar a skill de DOCX para identificação sob demanda

**Files:**
- Modify: `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`

- [ ] **Step 1: Atualizar as regras de participantes**

Editar pontualmente o fluxo existente para:
- Usar os nomes e pistas informados por Felipe na solicitação sem repetir perguntas respondidas.
- Em DOCX ou pedido explícito de identificação, apresentar participantes/mapeamentos provisórios e pedir confirmação apenas quando houver ambiguidade relevante.
- Permitir uma lista com nomes confirmados sem mapear todos os rótulos; manter rótulos sem correspondência no corpo e no plano de ação.
- Não usar sotaque como única evidência de atribuição; para este evento, Rodrigo é nome informado pelo usuário, não uma inferência pelo sotaque.
- Retirar a regra de nunca editar o Markdown, pois o novo padrão de participantes é requisito do pipeline; a geração DOCX continua preservando a fonte, salvo pedido explícito de atualização.

- [ ] **Step 2: Revisar as instruções existentes**

Conferir que não restaram regras contraditórias sobre perguntar sempre, nunca editar Markdown, associar automaticamente o speaker do microfone ou substituir responsáveis sem confirmação.

### Task 3: Aplicar o padrão à nota existente e gerar o DOCX

**Files:**
- Modify: `99_material/2026_11_17_20_10_ralfton_-_checkpoint/notas/2026_11_17_20_10_ralfton_-_checkpoint.md`
- Create: `99_material/2026_11_17_20_10_ralfton_-_checkpoint/notas/2026_11_17_20_10_ralfton_-_checkpoint_identificada.docx`

- [ ] **Step 1: Atualizar o Markdown de modo cirúrgico**

Inserir depois do título a seção `## Participantes`, com `Felipe Armel (microfone)` e os rótulos diarizados sem nomes confirmados. Preservar byte a byte o conteúdo existente após o ponto de inserção. Registrar hash antes/depois da parte que não foi inserida para verificar preservação.

- [ ] **Step 2: Criar o DOCX derivado**

Usar a skill `docx` e `python-docx`. Colocar no início título e `Participantes`, com `Felipe Armel` e `Rodrigo`; não incluir o sotaque como rótulo do participante. Manter rótulos `SPEAKER_XX` no conteúdo e na tabela onde não houve mapeamento confirmado. Preservar hierarquia, tópicos, decisões e tabela de ações da nota. Antes de salvar, verificar que o caminho `_identificada.docx` não existe; se existir, escolher um novo sufixo sem sobrescrever.

- [ ] **Step 3: Validar o Word e a fonte**

Reabrir o DOCX e extrair texto/tabelas com `python-docx`; confirmar a lista no início, quatro seções presentes, plano de ação em tabela, ausência de corrupção de acentos e existência da fonte Markdown. Confirmar que a seção padrão no `.md` lista Felipe apenas por captura do microfone e não atribui nomes aos rótulos.

### Task 4: Verificação final do projeto

**Files:**
- Verify: `scripts/notas.py`
- Verify: `scripts/test_notas.py`
- Verify: `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`
- Verify: artefatos `.md` e `.docx` deste evento

- [ ] **Step 1: Executar a suíte Python do projeto**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Expected: PASS; reportar literalmente qualquer falha do ambiente ou teste.

- [ ] **Step 2: Executar testes da extensão**

Run: `node --test extension/*.test.js`

Expected: PASS.

- [ ] **Step 3: Conferir diff e artefatos**

Run: `git status --short` e `git diff -- scripts/notas.py scripts/test_notas.py .opencode/skills/gerar-nota-docx-identificada/SKILL.md`

Expected: mudanças restritas ao comportamento aprovado; não incluir alterações preexistentes do usuário.
