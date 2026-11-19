# DOCX de notas com speakers identificados — Implementation Plan

> **For agentic workers:** Execução inline solicitada pelo usuário; trabalhar tarefa a tarefa e verificar os artefatos sem sobrescrever material existente.

**Goal:** Criar uma skill acionável que gere uma cópia DOCX de uma nota, com participantes identificados e responsáveis do plano de ação corrigidos.

**Architecture:** Skill procedural em `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`, sem mudanças no pipeline. Usa nota e transcrição; consulta arquivos brutos separados `mic`/`tab` como evidência opcional, pergunta quando há ambiguidade e cria arquivo DOCX novo preservando a fonte.

**Tech Stack:** Markdown de Agent Skills, arquivos existentes em `99_material/`, `python-docx` para gerar/validar DOCX quando necessário.

## Global Constraints

- Fonte canônica da skill: `.opencode/skills/{skill}/SKILL.md`.
- Nunca modificar ou remover material existente em `99_material/` sem solicitação explícita.
- Não ler nem alterar `.env`.
- Tratar `*_mic.pcm` como evidência da voz de Felipe Armel apenas se puder ser correlacionada com speakers diarizados; o áudio mixado não identifica a fonte por si só.
- Não inventar identidades; manter speaker não resolvido e pedir confirmação quando necessário.

---

### Task 1: Escrever a skill

**Files:**
- Create: `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`

- [ ] Definir nome e descrição com gatilhos explícitos: criar nota em Word/DOCX, identificar speakers, lista de participantes e responsáveis.
- [ ] Documentar seleção de nota/transcrição, pergunta opcional por participantes e mapeamento conservador de identidades.
- [ ] Documentar atribuição de Felipe a fala de microfone somente quando a origem puder ser correlacionada; esclarecer a necessidade de permissão do microfone na gravação.
- [ ] Definir criação de DOCX derivado, participantes no início, substituições em todas as seções incluindo tabela, preservação do Markdown e validação de saída.

### Task 2: Adicionar prompts de avaliação e validar

**Files:**
- Create: `.opencode/skills/gerar-nota-docx-identificada/evals/evals.json`
- Test: validação de frontmatter, existência dos gatilhos e revisão dos casos de avaliação.

- [ ] Incluir casos com nomes fornecidos, inferência por contexto e identidade ambígua/microfone indisponível.
- [ ] Validar JSON e frontmatter; revisar que nenhum caso incentiva adivinhação nem alteração do Markdown.
- [ ] Fazer uma checagem de aplicação baseada em uma nota existente sem gravar arquivos derivados em `99_material/` durante a validação.

### Task 3: Verificação final

**Files:**
- Verify: `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`
- Verify: `.opencode/skills/gerar-nota-docx-identificada/evals/evals.json`

- [ ] Conferir estrutura, ortografia, acionadores e cautelas de áudio.
- [ ] Reportar limitações de avaliação automatizada se não houver execução independente de cenários.
