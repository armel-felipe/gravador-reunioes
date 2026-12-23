# Copiar nome da pasta do evento — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Permitir copiar, com um clique, o nome literal da pasta de qualquer evento pelo painel.

**Architecture:** A ação será criada no navegador junto ao valor “Pasta do evento” já renderizado em cada cartão. A API de clipboard copia `eventName` sem alterações; o próprio cartão comunica sucesso ou falha de forma acessível. Nenhuma rota de servidor será necessária.

**Tech Stack:** JavaScript, HTML, CSS e testes Node.js (`node:test`).

**Spec:** `docs/superpowers/specs/2026-12-23-copy-event-folder-name-design.md`

## Global Constraints

- Copiar exatamente o nome literal da pasta; não formatar underscores nem incluir caminho, transcrição, notas ou ID do job.
- Exibir o botão ao lado do nome dentro de **Detalhes do job**, para eventos com job e pendentes sem job.
- Usar botão com rótulo acessível “Copiar nome da pasta do evento” e feedback acessível sem mover o foco.
- Comunicar falha de clipboard sem indicar sucesso; não alterar API ou fluxo de processamento.
- Atualizar README, mapa e ROADMAP conforme a governança do projeto.

## Review Focus

- Nome com underscores e caracteres de markup: testar cópia exata do valor, sem interpretar como HTML.
- Evento pendente sem job: testar que o botão também é renderizado.
- API de clipboard indisponível: testar feedback de falha, sem rejeição não tratada.
- Permissão de clipboard rejeitada: testar feedback de falha, sem falsa confirmação.
- Atualização por polling: testar que o controle permanece disponível após re-renderização.

---

### Task 1: Botão de cópia no cartão e documentação

**Files:**
- Modify: `server/dashboard/dashboard.js` — botão, chamada à área de transferência e feedback de estado.
- Modify: `server/dashboard/dashboard.css` — ícone quadrado de copiar e alinhamento responsivo do controle.
- Modify: `server/dashboard/index.html` — atualizar versões dos assets.
- Test: `server/dashboard/dashboard.test.js` — renderização e ação de cópia.
- Modify: `README.md` — documentar a ação do painel.
- Modify: `mapa.md` — atualizar inventário do painel e testes.
- Modify: `ROADMAP.md` — registrar nova evolução com ID único, data e validação.

**Interfaces:**
- Consome: `eventName` já recebido por `renderEventCard(job, eventName, status)`.
- Produz: botão real com nome acessível e manipulador assíncrono que copia `eventName` com `navigator.clipboard.writeText`; feedback `role="status"` informa sucesso ou falha.

- [x] **Step 1: Escrever testes que falham**

Adicionar testes em `dashboard.test.js` que confirmem:
1. O botão possui rótulo acessível e existe para cartões com job e eventos pendentes.
2. O clipboard recebe o nome literal, incluindo underscores e conteúdo que pareça markup.
3. A API indisponível e a promessa rejeitada exibem erro acessível sem lançar rejeição não tratada.
4. Após atualização do dashboard, o cartão recriado ainda contém o botão funcional.

- [x] **Step 2: Executar os testes novos e confirmar que falham**

Run: `node --test server/dashboard/dashboard.test.js`
Expected: FAIL nos casos da nova ação de cópia, mantendo os testes existentes sem alterações de comportamento.

- [x] **Step 3: Implementar a ação no cartão**

Adicionar a cada linha de metadados “Pasta do evento” um botão quadrado com ícone de dois quadrados sobrepostos, `type="button"`, `aria-label="Copiar nome da pasta do evento"` e título correspondente. Copiar o `eventName` original. Tratar ausência/rejeição da API e atualizar o estado acessível de sucesso/falha sem alterar foco. Estilizar o controle ao lado do valor sem quebrar nomes longos ou o layout mobile.

- [x] **Step 4: Executar testes do painel**

Run: `node --test server/dashboard/dashboard.test.js server/dashboard/dashboard_filters.test.js`
Expected: PASS em todos os testes.

- [x] **Step 5: Atualizar documentação e versão dos assets**

Atualizar `README.md` e `mapa.md` para explicar que o ícone junto ao nome literal copia o identificador para a área de transferência, inclusive em pendências sem job. Acrescentar ao início do histórico do `ROADMAP.md` o ID seguinte disponível, data `2026-12-23`, motivo, implementação e validação. Avançar o identificador de versão dos assets no HTML.

- [x] **Step 6: Rodar validação final documentada**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`
Run: `node --test extension/*.test.js server/dashboard/*.test.js`
Expected: o comando Node passa. O comando Python repete as três falhas já observadas no baseline, sem novas falhas; mantê-las registradas sem atribuí-las à feature.
