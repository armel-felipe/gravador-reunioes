# Feedback e preparação para entrevista Poliedro Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Criar um documento Markdown com feedback objetivo da entrevista e respostas-modelo baseadas exclusivamente na transcrição diarizada.

**Architecture:** Um único documento de preparação será criado no diretório de notas do evento. Ele terá uma seção de diagnóstico e uma seção de respostas-modelo organizadas pelas perguntas feitas pela entrevistadora, sem alterar a nota automática nem a transcrição.

**Tech Stack:** Markdown; ferramentas de leitura e patch do OpenCode.

## Global Constraints

- Não modificar arquivos já alterados pelo usuário.
- Não editar `.env` nem expor tokens.
- Não alterar a transcrição ou a nota automática existentes.
- Usar apenas fatos presentes na transcrição diarizada.
- Salvar o resultado em `99_material/2026_11_12_09_01_entrevista_-_Poliedro/notas/`.

---

### Task 1: Criar o documento de feedback e respostas

**Files:**
- Create: `99_material/2026_11_12_09_01_entrevista_-_Poliedro/notas/feedback_entrevista_e_respostas.md`
- Read: `99_material/2026_11_12_09_01_entrevista_-_Poliedro/transcricoes/2026_11_12_09_01_entrevista_-_Poliedro.md`

**Interfaces:**
- Consumes: conteúdo da transcrição diarizada e o parecer já produzido na conversa.
- Produces: documento Markdown autônomo para revisão e preparação da próxima etapa.

- [ ] **Step 1: Redigir o diagnóstico**

  Incluir parecer geral, evidências positivas, riscos de comunicação e limitações da análise.

- [ ] **Step 2: Redigir as respostas-modelo**

  Organizar respostas para: apresentação, experiências de iFood e Viva Real, gestão de conflitos entre áreas, decisões desconfortáveis, período desde fevereiro, disponibilidade, motivação, remuneração e encerramento.

- [ ] **Step 3: Salvar o arquivo**

  Criar o arquivo no caminho definido, mantendo a nota automática existente intacta.

- [ ] **Step 4: Validar o conteúdo**

  Confirmar que o arquivo existe, está em Markdown válido, não contém marcadores incompletos e não apresenta resultados que não estejam na transcrição.
