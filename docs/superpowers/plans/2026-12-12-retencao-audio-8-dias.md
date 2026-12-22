# Retenção de áudios em 8 dias Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Configurar retenção de áudio em 8 dias, sincronizar a documentação e executar uma limpeza segura agora.

**Architecture:** Preservar `scripts/limpar.py` como implementação configurável; atualizar o valor central e os textos operacionais para 8 dias. A limpeza existente exige nota final, compara o mtime do WAV mais recente e preserva transcrições/notas.

**Tech Stack:** Python, pytest, YAML, Markdown.

**Spec:** `docs/superpowers/specs/2026-12-12-retencao-audio-8-dias-design.md`

## Global Constraints

- Usar `limpeza.dias_retencao_audio` como fonte única do limite.
- Apagar somente arquivos dentro de `99_material/<evento>/audio/` de eventos com nota final e WAV mais antigo que 8 dias.
- Preservar transcrições, notas e as proteções existentes contra caminhos externos.
- Não mudar o agendamento diário nem limpar eventos sem nota final.
- Registrar a mudança no `ROADMAP.md` e manter coerência com `README.md`, `mapa.md` e skill.

## Review Focus

- Evento com exatamente 8 dias: confirmar que o comparador estrito `< limite` mantém o áudio no limite.
- Evento com mais de 8 dias e sem nota: confirmar que o áudio é preservado.
- Evento elegível: confirmar que só `audio/` é removido, mantendo transcrições e notas.
- Arquivos brutos aninhados dentro de `audio/`: confirmar que seguem a regra de retenção da pasta.
- Caminho simbólico para fora do evento: confirmar que a limpeza não apaga o destino externo.

---

### Task 1: Atualizar limite, testes e documentação

**Files:**
- Modify: `config.yaml`
- Modify: `scripts/test_limpar.py`
- Modify: `.opencode/skills/limpar-material/SKILL.md`
- Modify: `README.md`
- Modify: `mapa.md`
- Modify: `ROADMAP.md`
- Test: `scripts/test_limpar.py`

**Interfaces:**
- Consumes: `limpar_audios_antigos(material_dir: str, dias: int) -> list`
- Produces: configuração padrão de retenção igual a 8 dias e documentação operacional consistente.

- [x] **Step 1: Escrever testes de retenção e configuração padrão**

Adicionar um teste que confirme `load_config()["limpeza"]["dias_retencao_audio"] == 8` e casos usando 7.9 e 8.1 dias para confirmar retenção e remoção sem depender de timing de execução; manter as verificações de evento sem nota, preservação de notas/transcrições e isolamento de symlink.

- [x] **Step 2: Rodar os testes novos e confirmar falha antes da configuração**

Run: `.venv/bin/python -m pytest scripts/test_limpar.py -v`

Expected: o teste do valor padrão deve falhar, pois a configuração atual está em 5 dias.

- [x] **Step 3: Definir 8 dias e sincronizar os documentos**

Definir `config.yaml:limpeza.dias_retencao_audio` como `8`; atualizar a descrição da skill para 8 dias e alinhar README, mapa e histórico do roadmap, incluindo que a limpeza mantém transcrições/notas.

- [x] **Step 4: Rodar os testes da limpeza**

Run: `.venv/bin/python -m pytest scripts/test_limpar.py -v`

Expected: todos os testes passam.

- [x] **Step 5: Conferir a documentação e o diff**

Confirmar que nenhuma instrução operacional ainda declara 5 ou 30 dias como critério vigente e revisar apenas os arquivos desta tarefa.

### Task 2: Executar e reportar a limpeza autorizada

**Files:**
- Runtime data: `99_material/*/audio/` (somente arquivos elegíveis)

**Interfaces:**
- Consumes: `config.yaml` atualizado e `scripts/05_limpar.py`.
- Produces: arquivos de áudio antigos removidos; notas e transcrições preservadas.

- [x] **Step 1: Registrar o tamanho de `99_material` antes da limpeza**

Run: `du -sh 99_material`

- [x] **Step 2: Executar a limpeza configurada**

Run: `.venv/bin/python scripts/05_limpar.py`

Expected: lista dos arquivos removidos e total impresso pelo script.

- [x] **Step 3: Registrar tamanho depois e validar arquivos preservados**

Run: `du -sh 99_material`

Confirmar que notas e transcrições dos eventos processados permanecem e reportar os arquivos apagados e o espaço liberado.
