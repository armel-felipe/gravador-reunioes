# Governança da documentação do produto Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tornar obrigatório o registro consistente de mudanças funcionais em `AGENTS.md`, `mapa.md`, `README.md` e `ROADMAP.md`, tratando o roadmap como histórico permanente da evolução do produto.

**Architecture:** A regra operacional ficará centralizada em `AGENTS.md`, que é a porta de entrada dos agentes. `README.md` e `mapa.md` explicarão as responsabilidades dos documentos para descoberta e consulta. `ROADMAP.md` receberá um novo registro concluído para esta mudança e manterá seus registros históricos existentes.

**Tech Stack:** Markdown, Git, validação textual por `grep`/`git diff`.

## Global Constraints

- Não editar, ler, versionar ou expor `.env`.
- Não apagar, mover ou reorganizar `99_material/`.
- Preservar alterações existentes que não pertençam a esta tarefa.
- Usar `README.md` como nome correto do arquivo de visão geral.
- Manter o `ROADMAP.md` como histórico da evolução do produto, além de suas tarefas planejadas.
- Não alterar código de runtime, configuração ou material gerado.

---

### Task 1: Atualizar a regra operacional em AGENTS.md

**Files:**
- Modify: `AGENTS.md`

**Interfaces:**
- Consumes: As responsabilidades atuais de `README.md`, `mapa.md` e `ROADMAP.md` descritas em `AGENTS.md`.
- Produces: Uma seção explícita de governança documental que futuros agentes possam seguir antes de concluir mudanças.

- [ ] **Step 1: Inserir a seção de governança após “Onde encontrar contexto”**

Adicionar uma seção `## Governança da documentação` com o seguinte conteúdo, ajustando apenas a formatação se necessário:

```markdown
## Governança da documentação

Toda melhoria, correção de bug ou troca de ferramenta/dependência que altere o produto deve atualizar a documentação antes de ser considerada concluída:

1. `mapa.md`: atualize scripts, skills, arquivos, ferramentas ou fluxos técnicos afetados.
2. `README.md`: atualize instalação, configuração, uso ou comportamento visível afetado.
3. `ROADMAP.md`: registre a mudança no histórico de evolução com ID único, data, status, motivo, implementação e validação.
4. Confira a coerência entre os quatro documentos antes da validação final.

Alterações puramente internas, sem efeito no produto ou na forma de operá-lo, podem ser registradas somente no histórico do `ROADMAP.md` quando houver valor de rastreabilidade.

O `ROADMAP.md` é um histórico permanente da evolução do produto: mudanças concluídas devem permanecer registradas mesmo quando novas tarefas forem adicionadas.
```

- [ ] **Step 2: Conferir que a regra não contradiz as regras críticas**

Run:

```bash
grep -n -A16 -B2 "Governança da documentação" AGENTS.md
```

Expected: a seção aparece depois de “Onde encontrar contexto”, menciona os três documentos e afirma que o roadmap é histórico permanente.

- [ ] **Step 3: Commitar a alteração isolada**

```bash
git add AGENTS.md
git commit -m "docs: definir governanca da documentacao"
```

Expected: somente `AGENTS.md` entra nesse commit.

### Task 2: Documentar as responsabilidades cruzadas em mapa.md e README.md

**Files:**
- Modify: `mapa.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: A regra operacional definida na Task 1.
- Produces: Referências descobríveis que expliquem onde cada tipo de informação deve ser mantido.

- [ ] **Step 1: Adicionar uma seção de governança em mapa.md**

Inserir depois da introdução e antes de `## 🧩 Skills do OpenWork`:

```markdown
## 📚 Governança da documentação

As mudanças funcionais do produto devem manter estes documentos sincronizados:

| Documento | Responsabilidade |
|---|---|
| `AGENTS.md` | Regras operacionais para agentes e critérios de conclusão |
| `README.md` | Visão geral, instalação, configuração e uso |
| `mapa.md` | Inventário técnico de scripts, skills, arquivos, ferramentas e fluxos |
| `ROADMAP.md` | Histórico permanente da evolução, além das tarefas planejadas |

Ao alterar o programa, atualize o inventário técnico e o comportamento documentado e registre a mudança no histórico do `ROADMAP.md`.
```

- [ ] **Step 2: Adicionar uma seção curta de manutenção em README.md**

Inserir após `## 📁 Estrutura do projeto` e seu bloco de árvore, antes de `## 🚀 Instalação`:

```markdown
## 📚 Documentação e evolução

- `AGENTS.md` — regras que orientam agentes e validação das mudanças.
- `mapa.md` — inventário detalhado de scripts, skills, ferramentas e fluxos.
- `ROADMAP.md` — histórico permanente da evolução do produto e tarefas futuras.

Ao fazer uma melhoria, corrigir um bug ou trocar uma ferramenta, mantenha os três documentos atualizados conforme a governança descrita em `AGENTS.md`.
```

- [ ] **Step 3: Conferir as referências cruzadas**

Run:

```bash
grep -n -E "Governança da documentação|Documentação e evolução|ROADMAP.md|mapa.md|AGENTS.md" mapa.md README.md
```

Expected: ambos os arquivos explicam suas responsabilidades e apontam para `AGENTS.md` e `ROADMAP.md`.

- [ ] **Step 4: Commitar as referências documentais**

```bash
git add mapa.md README.md
git commit -m "docs: explicar governanca nos documentos do projeto"
```

Expected: somente `mapa.md` e `README.md` entram nesse commit.

### Task 3: Registrar a governança como evolução no ROADMAP.md

**Files:**
- Modify: `ROADMAP.md`

**Interfaces:**
- Consumes: A nova política documental implementada nas Tasks 1 e 2.
- Produces: Um registro histórico permanente e rastreável desta mudança.

- [ ] **Step 1: Criar a próxima tarefa histórica**

Inserir antes de `### R-013 — Speaker do microfone e absorção de fragmentos`:

```markdown
### R-014 — Governança documental para evolução do produto
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-10
- **Concluída em:** 2026-12-10
- **Motivo:** Mudanças de código, correções e trocas de ferramentas precisavam de uma regra explícita para manter `AGENTS.md`, `mapa.md`, `README.md` e `ROADMAP.md` consistentes.
- **Implementação:** `AGENTS.md` passou a exigir a atualização documental antes da conclusão de mudanças funcionais; `mapa.md` e `README.md` passaram a explicar as responsabilidades de cada documento; o roadmap passou a declarar explicitamente seu papel como histórico permanente.
- **Validação:** referências cruzadas conferidas nos quatro documentos; alterações de código e material gerado não foram necessárias.

```

- [ ] **Step 2: Adicionar a conclusão ao histórico de mudanças**

Inserir no topo da tabela `## Histórico de mudanças`:

```markdown
| 2026-12-10 | R-014 | ✅ Concluída (governança documental obrigatória e roadmap como histórico permanente) |
```

- [ ] **Step 3: Conferir a ordem e a consistência**

Run:

```bash
grep -n -A10 "R-014" ROADMAP.md
grep -n -A8 "Histórico de mudanças" ROADMAP.md
```

Expected: `R-014` aparece como concluída, com a mesma data, e a tabela de histórico lista `R-014` antes dos registros anteriores.

- [ ] **Step 4: Commitar o registro histórico**

```bash
git add ROADMAP.md
git commit -m "docs: registrar governanca no roadmap"
```

Expected: somente `ROADMAP.md` entra nesse commit.

### Task 4: Fazer a validação final do conjunto documental

**Files:**
- Verify: `AGENTS.md`
- Verify: `mapa.md`
- Verify: `README.md`
- Verify: `ROADMAP.md`

**Interfaces:**
- Consumes: Os quatro documentos modificados nas Tasks 1–3.
- Produces: Evidência de que a regra está presente, as referências são coerentes e nenhuma alteração alheia foi incluída.

- [ ] **Step 1: Confirmar os requisitos essenciais**

Run:

```bash
grep -n -E "Toda melhoria|troca de ferramenta|mapa.md|README.md|ROADMAP.md|histórico permanente" AGENTS.md mapa.md README.md ROADMAP.md
```

Expected: há correspondências para a regra de atualização, os três documentos e o papel histórico do roadmap.

- [ ] **Step 2: Conferir o diff acumulado**

Run:

```bash
git diff HEAD~3..HEAD --stat
git diff HEAD~3..HEAD --check
git status --short
```

Expected: o diff contém apenas documentação desta tarefa; `git diff --check` não imprime erros. Alterações preexistentes fora dos commits da tarefa permanecem intactas.

- [ ] **Step 3: Confirmar que não houve alteração de runtime**

Run:

```bash
git diff HEAD~3..HEAD --name-only
```

Expected:

```text
AGENTS.md
README.md
ROADMAP.md
mapa.md
```

- [ ] **Step 4: Registrar a validação final**

Se todas as verificações passarem, a resposta final deve citar os quatro documentos atualizados, o ID `R-014` e o fato de que nenhuma suíte de código foi necessária porque a mudança é exclusivamente documental.
