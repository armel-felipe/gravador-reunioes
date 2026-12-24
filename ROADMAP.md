# 🗺️ Roadmap — Gravador de Reuniões

Registro de mudanças planejadas, em andamento e concluídas do projeto.
Cada task tem um **ID único**, **prioridade** e **status** rastreável.

## Legenda

- **Prioridade:** 🔴 Alta | 🟡 Média | 🟢 Baixa
- **Status:** 📋 Planejada | 🔨 Em andamento | ✅ Concluída | ❌ Cancelada

---

## Tasks

### R-033 — Excluir pastas de eventos com confirmação pelo painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-23
- **Concluída em:** 2026-12-23
- **Motivo:** Remover do material eventos que não devem mais permanecer no projeto, sem apagar o histórico dos jobs nem eventos irmãos de lotes.
- **Implementação:** Cada cartão recebeu lixeira e diálogo acessível com confirmação exata `EXCLUIR`; fila, execução ou revisão no estado do evento ou do job bloqueiam a ação, e o nome literal da pasta está ligado à descrição acessível. A API aceita somente eventos atuais do painel, rejeita diretórios de controle/arbitrários e caminhos simbólicos antes de criar locks dentro do alvo inválido, coordena locks de criação/submissão/worker/gravação/retenção e registra tombstones por evento. A limpeza revalida sob lock e não recria estado após exclusão. Retomar lotes pula eventos tombstoned e itens concluídos com áudio removido por retenção, sem afetar irmãos ainda pendentes; nenhum worker é submetido quando não há trabalho executável. Listas correntes do painel/CLI omitem eventos removidos; consulta direta por ID preserva histórico. README e mapa atualizados.
- **Validação:** suíte Python completa: 276 passaram, 1 foi ignorado e 2 falharam nos testes preexistentes de perfis LLM ausentes em `config.yaml` já alterado antes da tarefa (`test_config_define_llama_cpp_profile` e `test_config_llm_studio_read_timeout_is_20_minutes`); 1 aviso de depreciação Starlette. Suíte Node completa: 106 passaram. Suíte Python afetada após a revisão: 156 passaram, 1 foi ignorado. Conferência visual desktop/mobile e diálogo mobile; a confirmação destrutiva não foi enviada.

### R-034 — Ancorar locks de evento/submissão contra troca de symlink
- **Prioridade:** 🔴 Alta
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-23
- **Motivo:** Evitar que uma troca temporária por symlink faça a captura, worker, retenção ou exclusão bloquear um inode externo e prosseguir sem coordenar com o lock legítimo.
- **Implementação:** Locks de submissão/evento usam abertura relativa a descritores (`dir_fd`, `O_NOFOLLOW`), e os consumidores revalidam guards em limites de mutação. Jobs, estado e logs usam descritores verificados quando há guard; captura, worker e retenção recusam mutação após troca de lock. A exclusão confere o inode do evento, renomeia a entrada para quarentena temporária e remove pelo descritor do diretório bloqueado, preservando uma pasta irmã que ocupe o nome original.
- **Validação:** regressões de troca de symlink, substituição após `yield`, escrita ancorada e troca de pasta real: suíte Python afetada com 132 passados e 1 ignorado. Python completo: 290 passaram, 1 ignorado, 2 falhas preexistentes de perfis ausentes no `config.yaml` (`test_config_define_llama_cpp_profile` e `test_config_llm_studio_read_timeout_is_20_minutes`) e 1 aviso de depreciação Starlette. Node completo: 106 passaram. `git diff --check` limpo.

### R-035 — Abrir artefatos do painel no leitor do Orca
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-24
- **Concluída em:** 2026-12-24
- **Motivo:** Os botões do painel abriam notas e transcrições no aplicativo padrão do macOS (VS Code), embora Felipe prefira o leitor de arquivos integrado ao Orca.
- **Implementação:** Os botões atuais e a rota segura foram mantidos. O servidor abre o caminho já validado via `orca file open`, sem shell, com `cwd` na raiz do projeto; encontra o CLI pelo `PATH` ou pelo bundle padrão `/Applications/Orca.app/Contents/Resources/bin/orca`. CLI ausente ou com falha gera erro acessível no painel, sem fallback para o app padrão. README e mapa atualizados.
- **Validação:** No painel real no Orca, **Abrir transcrição** e **Abrir notas** concluíram com sucesso. Suíte Python completa: 294 passaram, 1 ignorado e 2 falhas preexistentes por perfis ausentes no `config.yaml` (`test_config_define_llama_cpp_profile` e `test_config_llm_studio_read_timeout_is_20_minutes`); Node completa: 108 passaram. `git diff --check` limpo.

### R-032 — Abrir artefatos e limpar áudio elegível pelo painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-23
- **Concluída em:** 2026-12-23
- **Motivo:** Abrir transcrições/notas no aplicativo padrão do macOS e permitir uma verificação manual de retenção sem apagar áudio antes de haver saídas finais válidas.
- **Implementação:** Adicionadas rotas locais seguras para abrir artefatos com `/usr/bin/open` e para executar a limpeza compartilhada com a rotina automática. O painel permite ajustar o limite somente para a execução, pede confirmação, informa o resultado e mantém **Áudio removido** visível sem alterar o status concluído. A remoção exige WAV mais recente além do limite, transcrição diarizada e notas válidas e nenhum job ativo; somente `audio/` é apagada. README, mapa e skill `limpar-material` atualizados; `config.yaml` permanece como fonte do padrão (5 dias na configuração atual).
- **Validação:** 235 testes Python passaram, 1 foi ignorado e houve 1 aviso de depreciação Starlette; 2 falhas preexistentes em `scripts/test_notas.py::test_config_define_llama_cpp_profile` e `scripts/test_notas.py::test_config_llm_studio_read_timeout_is_20_minutes` correspondem a perfis ausentes no `config.yaml` já modificado antes da tarefa. 97 testes Node passaram. Conferência visual do painel em 1440×900 e 390×844.

### R-031 — Copiar nome literal da pasta no painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-23
- **Concluída em:** 2026-12-23
- **Motivo:** Facilitar a cópia exata do identificador da pasta para colar em comandos e outros lugares, sem seleção manual.
- **Implementação:** Adicionado ao lado do nome literal, em **Detalhes do job**, um botão quadrado com ícone de copiar. Ele copia a pasta exata e comunica sucesso ou falha de forma acessível, inclusive em eventos pendentes sem job. README e mapa atualizados.
- **Validação:** 91 testes Node passaram. No baseline Python, 211 passaram, 1 foi ignorado e 3 falharam antes desta alteração: `scripts/test_limpar.py::test_main_aplica_retencao_configurada_de_oito_dias`, `scripts/test_notas.py::test_config_define_llama_cpp_profile` e `scripts/test_notas.py::test_config_llm_studio_read_timeout_is_20_minutes`; as falhas foram mantidas fora do escopo e `config.yaml` já estava modificado antes do trabalho.

### R-030 — Remover evento órfão sem áudio
- **Prioridade:** 🟢 Baixa
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-22
- **Concluída em:** 2026-12-22
- **Motivo:** O job `fb5bc3fafe5940b981891a6d4d4fbb4a` não pôde ser retomado porque o WAV esperado não existe; a etapa `transcrever` falhou com `FileNotFoundError`.
- **Implementação:** Removida somente a pasta `99_material/2026_12_09_14_13_checkpoint_ralfton`, que continha apenas estado e log do processamento, sem áudio, transcrições ou notas.
- **Validação:** Confirmada a ausência do WAV e do diretório `audio/` antes da remoção; confirmada a remoção da pasta do evento. Nenhum outro evento foi alterado.

### R-029 — Exibir o nome literal da pasta nos detalhes do painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-22
- **Concluída em:** 2026-12-22
- **Motivo:** O nome formatado no cartão não serve para copiar o identificador exato da pasta em comandos, especialmente para um evento pendente sem job.
- **Implementação:** Adicionar **Pasta do evento** aos detalhes de todo cartão, usando o nome literal recebido, inclusive quando os metadados de job não existem.
- **Validação:** 214 testes Python passaram, 1 foi ignorado e houve 1 aviso preexistente de depreciação do Starlette; 86 testes Node passaram. No Orca, a pendência sem job mostrou `2026_12_14_19_07_aula_de_ingles` e o evento com job mostrou `2026_12_04_13_15_Checkpoint_Raltton`; ID, atualização, etapas e links do job continuaram presentes.

### R-028 — Manter um cartão atual por evento no Kanban
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-22
- **Concluída em:** 2026-12-22
- **Motivo:** Jobs históricos da mesma pasta apareciam como cartões duplicados, estados terminais podiam ser substituídos por uma etapa antiga e o polling fechava **Detalhes do job**.
- **Implementação:** Selecionar por pasta o job com `events_state[event].updated_at` mais recente (com timestamps do job como fallback e desempate por `created_at`) antes de aplicar filtros; preservar status terminal sobre `current_stage` obsoleto; manter a abertura dos detalhes por nome de evento entre polls.
- **Validação:** 214 testes Python passaram, 1 foi ignorado e houve 1 aviso preexistente de depreciação do Starlette; 85 testes Node passaram. No Orca, a pasta `2026_12_04_13_15_Checkpoint_Raltton` apareceu uma vez em **Concluído** com o job atualizado às 13:47 de 08/12; o filtro **Falhou** não trouxe de volta o retry histórico, os links de artefatos permaneceram disponíveis e os detalhes mantiveram seu estado entre atualizações.

### R-027 — Organizar o painel de processamento em Kanban
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-22
- **Concluída em:** 2026-12-22
- **Motivo:** A listagem separada de jobs e pendências dificultava acompanhar o fluxo e comparar eventos por etapa; os metadados extensos também competiam com o estado principal dos cartões.
- **Implementação:** `/painel` passou a exibir cinco colunas responsivas — **Aguardando**, **Em andamento**, **Revisão**, **Concluído** e **Com atenção** — sem ações para iniciar, retomar ou mover jobs. Os filtros e o polling existentes foram preservados; pendências sem job continuam fora dos filtros e aparecem uma única vez quando seu job visível já representa o evento. ID, atualização e etapas concluídas foram recolhidos em detalhes nativos acessíveis, com estilo alinhado ao tema; as URLs dos assets foram versionadas. README, mapa e testes foram atualizados.
- **Validação:** 214 testes Python passaram, 1 foi ignorado e houve 1 aviso preexistente de depreciação do Starlette; 81 testes Node passaram. Conferência visual em 1440×900 (cinco colunas) e 390×844 (colunas empilhadas); medição `impeccable measure align` sem achados (0 em 97 elementos, 59 pares relacionados).

### R-026 — Exibir eventos pendentes no painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-21
- **Concluída em:** 2026-12-22
- **Motivo:** Era necessário consultar separadamente quais gravações ainda não chegaram à etapa de notas.
- **Implementação:** `GET /api/jobs` passou a incluir `pending_events`, reutilizando a regra de `scripts.pendentes`. A seção **Pendentes** mostra contagem, eventos e estado vazio, fica fora dos filtros de jobs e exclui eventos em jobs ativos; falhas e interrupções sem notas continuam pendentes. O início do processamento permanece no chat.
- **Validação:** 214 testes Python passaram e 1 foi ignorado; 75 testes Node passaram. Houve 1 aviso preexistente de depreciação do Starlette. Conferência visual desktop (1440×900) e mobile (390×844) sem achados.

### R-025 — Seletor único de período no painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-13
- **Concluída em:** 2026-12-13
- **Motivo:** Os filtros De/Até ocupavam a barra permanentemente e não ofereciam atalhos para períodos recentes.
- **Implementação:** Os limites de data foram reunidos num popover **Período**, com aplicação de Últimos X dias/semanas/meses e intervalo personalizado no mesmo painel. A escolha permanece local e o seletor de status continua independente.
- **Validação:** 18 testes do filtro passaram; 209 testes Python passaram e 1 foi ignorado; 73 testes Node passaram. O navegador aplicou os últimos 7 dias e um intervalo personalizado com resultados esperados, restaurou o foco no seletor, e não apresentou overflow em mobile. Desktop e mobile foram conferidos. Houve somente o aviso preexistente de depreciação do `BlockingPortal`.

### R-024 — Evitar assets obsoletos no painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-13
- **Concluída em:** 2026-12-13
- **Motivo:** O navegador podia misturar o HTML novo com CSS/JavaScript antigos em URLs sem versão: o JS antigo falhava ao procurar o controle de data removido, deixando “Conectando…”, e o CSS antigo desformatava as caixas do seletor.
- **Implementação:** URLs do CSS e dos dois scripts do painel receberam um identificador de versão no HTML, forçando o navegador a buscar os assets compatíveis com a marcação atual.
- **Validação:** O teste de contrato do HTML verifica as URLs versionadas; a API local respondeu normalmente. Com cache limpo, o navegador exibiu **Online**, carregou os jobs e mostrou as caixas de seleção com 16 px, alinhadas no menu compacto.

### R-023 — Filtros múltiplos e intervalo de datas no painel
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-13
- **Concluída em:** 2026-12-13
- **Motivo:** O painel permitia filtrar somente um status e um único dia, dificultando localizar eventos em períodos e estados combinados.
- **Implementação:** Adicionados campos inclusivos De/Até e seletor compacto acessível por teclado com caixas de seleção. Status marcados combinam com OR; status e intervalo combinam com AND; limites abertos são aceitos e intervalo invertido não retorna eventos. Filtros permanecem locais à sessão.
- **Validação:** 12 testes do filtro e 67 testes Node no total passaram; 209 testes Python passaram e 1 foi ignorado. Ocorreu 1 aviso de depreciação preexistente do `BlockingPortal`. A tela também foi conferida nos recortes desktop (1440×900) e mobile (390×844).

### R-022 — Reconciliar manifestos de eventos removidos
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-13
- **Concluída em:** 2026-12-13
- **Motivo:** Jobs concluídos continuavam no painel depois que suas pastas de evento eram removidas, com status histórico `completed`.
- **Implementação:** Ao listar jobs, eventos terminais cuja pasta não existe passam a `deleted` no manifesto. Jobs com todos os eventos removidos também passam a `deleted`; em lotes parciais, eventos existentes continuam visíveis. O painel omite eventos deletados.
- **Validação:** Testes cobrem persistência, jobs ativos, retenção somente do áudio, lotes parciais, manifestos malformados e resposta do painel; 209 testes Python passaram, 1 foi ignorado e houve 1 aviso de depreciação preexistente; 62 testes Node passaram. A reconciliação marcou 30 manifestos removidos, incluindo `274d92aa9f604d8898aac143caa3c742`; o servidor reiniciado respondeu `{"status":"ok"}` e a API já não retorna `teste_reinaldo`.

### R-021 — Retenção de áudio em 8 dias
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-12
- **Concluída em:** 2026-12-12
- **Motivo:** O limite documentado de 30 dias divergia da configuração; foi solicitado reduzir a retenção e limpar os áudios que ultrapassarem 8 dias.
- **Implementação:** `limpeza.dias_retencao_audio` ajustado de 5 para 8 dias; skill, README e mapa sincronizados. A limpeza removeu somente áudios de eventos processados, mantendo transcrições e notas.
- **Validação:** 201 testes Python passaram, 1 foi ignorado, com 1 aviso de depreciação preexistente; 62 testes Node passaram. Limpeza removeu 81 arquivos de áudio em 27 eventos; `99_material` passou de 18G para 2,0G, e os arquivos principais de transcrição/notas dos eventos sem áudio foram conferidos.

### R-020 — Timeout de 20 minutos por chamada de notas
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-12
- **Concluída em:** 2026-12-12
- **Motivo:** Chamadas de modelos lentos, especialmente locais, podiam exceder o limite de 600 segundos; a consolidação de notas da aula de inglês expirou.
- **Implementação:** Timeout de resposta uniforme de 1.200 segundos para todos os providers, com conexão limitada a 30 segundos. Valores continuam configuráveis por perfil.
- **Validação:** Teste de contrato cobre todos os providers; 200 testes Python passaram, 1 foi ignorado, com 1 aviso preexistente de depreciação; 62 testes Node passaram. Coerência entre `README.md`, `mapa.md`, spec e roadmap conferida.

### R-019 — Usar Ollama Cloud para concluir notas demoradas
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Concluída em:** 2026-12-12
- **Criada em:** 2026-12-11
- **Motivo:** O modelo local `games-llama-cpp` excedeu o timeout de 600 segundos ao consolidar as notas da aula.
- **Implementação:** Perfil ativo alterado para `ollama-cloud` (`glm-5.3-flash:cloud`) e documentação sincronizada; o job existente será retomado para gerar checkpoints com esse provider.
- **Validação:** Job `c0219e61af4c497a95de88852c0b9464` concluído usando Ollama Cloud; nota final validada em `99_material/2026_12_04_19_06_english_classes/notas/`.

### R-018 — Filtros e retenção visual no painel de jobs
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-11
- **Concluída em:** 2026-12-11
- **Motivo:** O painel precisava localizar processamentos por data e etapa, além de não exibir gravações antigas cujo áudio já foi removido, mas cujas notas permanecem concluídas.
- **Implementação:** `/painel` passou a filtrar por `AAAA_MM_DD` extraído do nome do evento e por status/etapa (`Transcrevendo áudio`, `Diarizando`, `Tratando falantes`, revisão de falantes e `Criando nota`). `completed_with_errors` passou a aparecer como **Concluído parcialmente**. A API remove do payload apenas eventos sem WAV e com notas válidas, preservando jobs ativos. O módulo `dashboard_filters.js` mantém o filtro seletivo de eventos dentro de jobs com múltiplas gravações.
- **Validação:** testes do painel e contrato Node cobrindo ocultação seletiva, datas/horários inválidos, agrupamento de etapas, revisão pendente, status parcial e filtros por data/status.
### R-017 — Alinhar ID do modelo do perfil games-llama-cpp
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Concluída em:** 2026-12-12
- **Criada em:** 2026-12-11
- **Motivo:** A retomada das notas falhou com HTTP 400 porque o ID configurado usava underscores, enquanto o servidor llama.cpp anunciava o modelo com hífens.
- **Implementação:** Corrigido `llm.providers.games-llama-cpp.model` para `qwen4-35b-a3b-q4-k-m`; README e mapa atualizados para documentar o provider e exigir correspondência exata com `/v1/models`.
- **Validação:** Endpoint acessível e ID confirmado na lista de modelos; os oito resumos de bloco foram gerados com `games-llama-cpp`. A chamada final excedeu 600 segundos, então as notas foram concluídas posteriormente com `ollama-cloud`.

### R-016 — Painel local live de jobs de processamento
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-11
- **Concluída em:** 2026-12-11
- **Motivo:** Consultar `status` repetidamente no chat dificultava acompanhar transcrições e notas longas em execução.
- **Implementação:** O FastAPI passou a servir `/painel`, `/api/jobs` e artefatos locais de leitura. `scripts/job_status.py` compartilha a reconciliação com `launchd`, prioriza jobs ativos, limita a 20 e isola manifestos inválidos. O HTML/CSS/JS nativo atualiza a cada 3 segundos, diferencia revisão de falantes, falhas e `completed_with_errors`, e preserva o último conteúdo durante falhas transitórias.
- **Validação:** 194 testes Python passaram, 1 foi ignorado e 55 testes Node passaram; a API, segurança de caminhos, estados e contrato dos assets foram cobertos, com captura visual desktop e mobile.

### R-015 — Processamento PCM independente da saída física
- **Prioridade:** 🔴 Alta
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-10
- **Concluída em:** 2026-12-10
- **Motivo:** A extensão usava o mesmo `AudioContext` para processar PCM e reproduzir a aba. Quando a saída HDMI/DisplayPort falhava no CoreAudio, a gravação também era interrompida.
- **Implementação:** `extension/offscreen.js` passou a usar `AudioContext({ sinkId: { type: "none" } })` para o processamento e um contexto separado, best-effort, para a reprodução da aba. Falhas de criação, retomada ou execução da reprodução não enviam `capture:fatal-error`; a limpeza fecha os dois contextos.
- **Validação:** 55 testes Node e 182 testes Python passaram, com 1 teste Python ignorado; testes de regressão cobrem sink silencioso, reprodução separada, falha da saída sem encerramento da sessão e limpeza dos contextos. Em captura real pelo popup no Chrome, durante aproximadamente 20 segundos, os arquivos `tab.pcm` e `mic.pcm` foram gravados com 2.392.320 bytes cada; ambos tiveram amostras não-zero (`tab`: 1.192.088 de 1.196.160; `mic`: 1.135.692 de 1.196.160). O servidor aceitou e encerrou normalmente a conexão WebSocket. A evidência operacional também foi registrada no `README.md` e no `mapa.md`.

### R-014 — Governança documental para evolução do produto
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-12-10
- **Concluída em:** 2026-12-10
- **Motivo:** Mudanças de código, correções e trocas de ferramentas precisavam de uma regra explícita para manter `AGENTS.md`, `mapa.md`, `README.md` e `ROADMAP.md` consistentes.
- **Implementação:** `AGENTS.md` passou a exigir a atualização documental antes da conclusão de mudanças funcionais; `mapa.md` e `README.md` passaram a explicar as responsabilidades de cada documento; o roadmap passou a declarar explicitamente seu papel como histórico permanente.
- **Validação:** referências cruzadas conferidas nos quatro documentos; alterações de código e material gerado não foram necessárias.

### R-013 — Speaker do microfone e absorção de fragmentos
- **Prioridade:** 🔴 Alta
- **Status:** 🔨 Em andamento (código concluído; notas do evento de 24/11 pendentes)
- **Criada em:** 2026-11-25
- **Concluída em:** —
- **Motivo:** A nota listava 6 participantes para 3 pessoas: a diarização rodava só no WAV misturado e clusters curtos viravam speakers novos.
- **Implementação:** etapa `mapear` (diarização do PCM do microfone em 16 kHz + embeddings + limiar/margem), absorção de fragmentos <60 s no speaker mais similar, participantes derivados da transcrição mapeada sem `(microfone)` e invalidação de `alinhar`/`notas` quando o mapa muda.
- **Validação:** suítes Python e Node verdes; evento de 24/11 com 3 rótulos e mapa `matched` (similaridade 0,992, margem 0,685, dominância 0,965); notas a regerar quando o endpoint do LLM voltar.

### R-012 — Tabelas do plano de ação sempre renderizáveis
- **Prioridade:** 🔴 Alta
- **Status:** ✅ Concluída
- **Criada em:** 2026-11-25
- **Concluída em:** 2026-11-25
- **Motivo:** Em 18 das 26 notas geradas, a tabela do plano de ação não renderizava: o modelo escrevia a tabela colada na linha `4. **Plano de ação**`, e o Markdown resultante exibia os pipes como texto dentro do item de lista.
- **Causa raiz:** (1) o prompt pedia a tabela dentro do item numerado, sem exigir linha em branco nem estrutura; (2) o pipeline gravava a saída do LLM sem qualquer normalização, então a validade da tabela dependia do modelo.
- **Implementação:** `notas.normalizar_tabelas_markdown()` aplicada ao documento final em `main()`: separa a tabela do texto anterior com linha em branco, insere separador ausente, corrige separador com contagem de colunas errada, alinha linhas com colunas divergentes (preenche com `—`, funde excedente na última célula) e ignora blocos de código. `PLANO_DE_ACAO` nos três prompts (simples, map e reduce) passa a trazer o exemplo da tabela e as regras de formatação.
- **Validação:** 7 testes novos de normalização/prompt; 75 testes Python e 12 Node passando; ao aplicar a normalização em memória às 26 notas existentes, todas passam a renderizar tabela no parser CommonMark+GFM e o resultado é idempotente (as notas antigas só mudam se forem reprocessadas).

### R-011 — Processamento desacoplado sob demanda
- **Prioridade:** 🔴 Alta
- **Status:** ✅ Concluída
- **Criada em:** 2026-10-21
- **Concluída em:** 2026-10-21
- **Motivo:** Execuções longas do pipeline ultrapassam o limite da chamada do chat, interrompendo transcrição e notas.
- **Implementação:** job local one-shot via `launchd`, iniciado apenas por pedido explícito; processamento sequencial de eventos, estado e logs por job, retomada idempotente, consulta de status e gravação atômica das notas.
- **Escopo excluído:** cron, processamento recorrente, daemon permanente e prevenção do repouso do Mac.
- **Validação:** 63 testes Python passaram (inclui o teste real de ciclo desacoplado no `launchd`), 12 testes Node passaram; não ficou job launchd ativo.

### R-009 — Prompt comum com preservação de fatos nas notas
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-09-21
- **Concluída em:** 2026-09-21
- **Motivo:** O modelo local entregou notas mais concisas; era necessário assegurar que a concisão não removesse fatos relevantes.
- **Implementação:** regras comuns aos prompts de resumo, map e reduce para preservar nomes, empresas, números, datas, decisões, responsáveis e prazos, sem inventar informações.
- **Compatibilidade:** o mesmo prompt é usado pelos providers local e cloud.
- **Validação:** 15 testes passando.

### R-008 — Solução híbrida de processamento noturno (launchd + OpenWork sob demanda)
- **Prioridade:** 🟡 Média
- **Status:** 📋 Planejada (não implementar até validar a aplicação em uso real)
- **Criada em:** 2026-09-10
- **Motivo:** A automação do OpenWork tem timeout fixo de 15 min (não comporta transcrição de áudios longos) e depende do app aberto. O launchd (nativo do macOS) roda sem timeout e com o app fechado — mas perde a camada agêntica.
- **Decisão de design (híbrido):**
  - **launchd às 02:00** → roda o pipeline puro (01 → 02 → fundir → 03 → 04) nos pendentes, sem timeout, sem app aberto
  - **OpenWork sob demanda** → revisão, ajustes, re-processamento com outro modelo (camada agêntica preservada quando o usuário quiser)
- **Pré-requisito (bloqueador):** testar a aplicação em uso real até confiar no pipeline sem supervisão — o usuário decidiu **não implementar agora**.
- **Escopo (quando implementar):**
  - Script `07_processar_pendentes.py` — pipeline puro em lote (reusa 01-04 + fundir)
  - Arquivo `launchd` `.plist` (com.armel.gravador-processar.plist) com log em `/tmp/`
  - `launchctl load` + verificação de execução
  - Manter `06_pendentes.py` como fonte de verdade dos pendentes
- **Critérios de aceite (futuros):**
  - Lote noturno processa pendentes sem intervenção
  - Logs permitem diagnóstico de falhas
  - Notas geradas idênticas às do processamento manual (mesmo pipeline)
- **Notas:** a camada agêntica foi essencial na fase de desenvolvimento (diagnóstico de token, safe_globals, calibração de limiar de fusão) — mas o fluxo normal é determinístico e não precisa dela. A automação do OpenWork (R-006) permanece desativada.

---

### R-007 — Map-reduce na geração de notas (acelerar LLM em reuniões longas)
- **Prioridade:** 🔴 Alta
- **Status:** ✅ Concluída
- **Criada em:** 2026-09-10
- **Concluída em:** 2026-09-10
- **Motivo:** Processar 1h de reunião (704 falas) com a transcrição inteira num único prompt levou **26 min** no glm-5.3 cloud (87% do tempo total). Contexto gigante degrada a qualidade ("lost in the middle") e é lento.
- **Escopo:**
  - Dividir a transcrição em **blocos de ~10 min com 2 min de overlap** (evita fala cortada e perde conexões entre blocos) ✅
  - **Map:** cada bloco gera resumo + tópicos + decisões + ações (estrutura igual à atual) ✅
  - **Reduce:** consolida os resumos parciais num documento final, com instrução de cruzar referências entre blocos ✅
  - **Provider configurável** (local ou cloud via `config.yaml`) ✅
  - Teste comparativo na mesma gravação (map-reduce vs. atual) para validar qualidade ✅
- **Resultado do teste comparativo (39 min de reunião, glm-5.3 cloud):**
  - Tempo de notas: **26 min 17 s → 3 min 33 s (-87%)**
  - Qualidade: **igual ou melhor** — tópicos com subseções, mais contexto preservado (o "lost in the middle" sumiu)
  - Reuniões curtas (≤ 1 bloco) usam o prompt único original (sem overhead)
- **Critérios de aceite:** ✅ tempo < 10 min; ✅ qualidade igual ou melhor; ✅ 14/14 testes passando

---

### R-006 — Processamento automático pós-gravação (lote diário)
- **Prioridade:** 🟡 Média
- **Status:** ❌ Cancelada (automação desativada em 2026-09-10)
- **Criada em:** 2026-09-10
- **Motivo:** Hoje o processamento é manual ("processa a gravação" no chat). Automatizar em lote diário, preservando a camada agêntica.
- **Escopo:**
  - Script `06_pendentes.py` — lista eventos com áudio mas sem notas (marcador de processado = `notas/<evento>.md`) ✅
  - Skill `processar-gravacao` atualizada para processar pendentes em lote ✅
  - Automação diária (horário a definir) que roda a skill com "processa as pendentes" ✅ (criada e testada)
- **Motivo do cancelamento:**
  - O limite de **15 min por execução** do OpenWork (fixo, não configurável) não comporta a transcrição local: Whisper `medium` roda a ~0,5x tempo real em CPU (27 min de áudio ≈ 13 min só de transcrição; com diarização + notas, ~16 min no total) — a automação estourava o timeout.
  - Com `large-v3` (0,88x tempo real) qualquer áudio de 27+ min estourava com folga.
  - O faster-whisper (CTranslate2) **não suporta MPS** — a transcrição roda em CPU; o MPS só acelera a diarização (pyannote).
- **Decisão:** processamento **manual sob demanda** no chat (skill `processar-gravacao` + `06_pendentes.py`). A automação foi desativada (estado `inactive`), preservando o histórico de execuções.
- **Limitações conhecidas:**
  - Automação Desktop roda apenas com o OpenWork aberto e conectado
  - Processamento é local (Whisper/pyannote) — não há runner cloud
  - Reprocessamento: eventos sem notas são retentados automaticamente; eventos com notas são pulados
- **Critérios de aceite (não atingidos):** automação diária processa só os pendentes; eventos já processados são pulados.

---

### R-001 — Migrar captura de áudio para AudioWorkletNode
- **Prioridade:** 🟡 Média
- **Status:** ✅ Concluída
- **Criada em:** 2026-09-09
- **Concluída em:** 2026-09-09
- **Motivo:** O `ScriptProcessorNode` (usado em `extension/offscreen.js`) está **deprecado** no Chrome. Funciona hoje, mas será removido no futuro — a extensão quebraria silenciosamente. A API moderna (`AudioWorkletNode`) roda em thread própria de áudio, com latência menor e sem glitches.
- **Escopo:**
  - Criar `extension/worklet.js` — processador de áudio (PCM16) em módulo separado
  - Atualizar `extension/offscreen.js` — carregar o worklet via `audioWorklet.addModule()` e usar `AudioWorkletNode` no lugar de `createScriptProcessor()`
  - Manter o protocolo com o servidor **inalterado** (PCM16 + canais `tab`/`mic`)
  - Manter o monitoramento: aba com volume 1.0, mic com volume 0
- **Critérios de aceite:**
  - Sem aviso de deprecação no `chrome://extensions`
  - Gravação continua funcionando (aba + mic, ou só aba)
  - Testes do projeto continuam passando
- **Notas:** o worklet não tem acesso ao `ws` (escopo do módulo) — a comunicação do áudio processado para o `offscreen.js` é via `port.postMessage()`. Implementado e validado (sintaxe OK, 7/7 testes passando). Falta confirmação manual no Chrome (gravação real).

---

### R-002 — Mapa de vozes (voz → nome real)
- **Prioridade:** 🟢 Baixa
- **Status:** 📋 Planejada
- **Criada em:** 2026-09-09 (design aprovado, evolução C)
- **Motivo:** A diarização rotula "Falante 1, Falante 2..." — sem nomes reais. A evolução C do design: gravar ~10s de cada pessoa uma vez e mapear voz → nome.
- **Escopo (alto nível):**
  - Captura de amostras de voz (10s por pessoa)
  - Extração de embeddings de voz (ex.: pyannote embedding)
  - Mapeamento voz → nome aplicado na diarização
- **Status:** aguardando R-001 e uso real do sistema.

---

### R-003 — Detecção automática de início de reunião
- **Prioridade:** 🟢 Baixa
- **Status:** 📋 Planejada
- **Criada em:** 2026-09-09 (design aprovado, fora do escopo inicial)
- **Motivo:** Nunca esquecer de apertar Gravar — a extensão detecta entrada em reunião (Meet/Teams/Zoom web) e pergunta se quer gravar.
- **Escopo (alto nível):** observação de URL/aba + notificação no popup.

---

### R-004 — Interface web para revisar/editar transcrições
- **Prioridade:** 🟢 Baixa
- **Status:** 📋 Planejada
- **Criada em:** 2026-09-09 (design aprovado, fora do escopo inicial)
- **Motivo:** Corrigir nomes e erros de transcrição antes de gerar notas.
- **Escopo (alto nível):** página local (FastAPI) listando gravações + editor de transcrição.

---

### R-005 — Suporte a apps desktop (Teams/Zoom instalados)
- **Prioridade:** 🟢 Baixa
- **Status:** 📋 Planejada
- **Criada em:** 2026-09-09 (design aprovado, fora do escopo inicial)
- **Motivo:** Extensões não capturam áudio de apps desktop. Exigiria dispositivo virtual (BlackHole) + recorder local.
- **Escopo (alto nível):** recorder local + integração com o servidor.

---

## Histórico de mudanças

| Data | Task | Ação |
|---|---|---|
| 2026-12-23 | R-032 | ✅ Concluída (abertura de transcrição/notas no app padrão e limpeza manual segura de áudio no painel) |
| 2026-12-23 | R-031 | ✅ Concluída (botão copia o nome literal da pasta do evento; baseline Python mantém 3 falhas preexistentes registradas) |
| 2026-12-22 | R-030 | ✅ Concluída (remoção da pasta de evento sem WAV após falha de transcrição por arquivo ausente) |
| 2026-12-13 | R-025 | ✅ Concluída (seletor único de período com períodos relativos e intervalo personalizado) |
| 2026-12-13 | R-024 | ✅ Concluída (URLs versionadas evitam CSS/JS antigos e corrigem o estado preso em “Conectando…”) |
| 2026-12-13 | R-023 | ✅ Concluída (filtros múltiplos de status e intervalo inclusivo de datas no painel) |
| 2026-12-13 | R-022 | ✅ Concluída (manifestos de eventos removidos passam a `deleted` e deixam de aparecer no painel) |
| 2026-12-12 | R-021 | ✅ Concluída (retenção configurada em 8 dias; 81 arquivos de áudio removidos, transcrições e notas preservadas) |
| 2026-12-11 | R-018 | ✅ Concluída (filtros por data/status e ocultação de eventos processados sem áudio) |
| 2026-12-10 | R-015 | ✅ Concluída (captura real no Chrome confirmou PCM não-zero em `tab` e `mic`, com saída física desacoplada) |
| 2026-12-10 | R-014 | ✅ Concluída (governança documental obrigatória e roadmap como histórico permanente) |
| 2026-10-21 | R-011 | ✅ Concluída (job local desacoplado por solicitação, status/retomada e sem agendamento) |
| 2026-09-10 | R-008 | Criada (solução híbrida launchd + OpenWork — planejada, aguardando validação em uso real) |
| 2026-09-10 | R-007 | ✅ Concluída (map-reduce: 26min → 3.5min, -87%) |
| 2026-09-10 | R-007 | Criada e iniciada (map-reduce nas notas) |
| 2026-09-10 | R-006 | Criada (processamento automático em lote diário) |
| 2026-09-09 | R-001 | Criada e iniciada (migração AudioWorklet) |
| 2026-09-09 | R-001 | ✅ Concluída (implementada, validada; aguarda confirmação manual no Chrome) |
| 2026-09-09 | R-002 | Criada (evolução C do design) |
| 2026-09-09 | R-003 | Criada (fora do escopo inicial) |
| 2026-09-09 | R-004 | Criada (fora do escopo inicial) |
| 2026-09-09 | R-005 | Criada (fora do escopo inicial) |
