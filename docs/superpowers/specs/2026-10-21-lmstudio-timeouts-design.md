# Design: timeout de notas específico do LM Studio

**Status:** proposta para revisão
**Data:** 2026-10-21

## Objetivo

Permitir que o provider `llm-studio` aguarde até 900 segundos pela resposta do modelo de notas, evitando que uma geração longa seja interrompida pelo timeout atual de 600 segundos. A alteração deve afetar somente esse provider.

## Estado atual

- `config.yaml` já contém o perfil `llm-studio`, com base URL `http://100.87.71.48:1234/v1` e modelo `qwen3.8-27b-splash`.
- O provider ativo continua sendo `llama-cpp`; esta mudança não altera `llm.active` nem inicia uma nova geração.
- `scripts/notas.py` envia requisições OpenAI-compatible com `stream: false` e chama `requests.post(..., timeout=600)` para todos os providers.
- Portanto, o código não consome SSE. `headerTimeout` e `chunkTimeout` do exemplo do OpenCode não têm parâmetros separados equivalentes em `requests`; para esta chamada, o timeout de leitura controla a espera pela resposta HTTP.

## Comportamento proposto

1. Acrescentar ao perfil `llm-studio` `connect_timeout_seconds: 30` e `read_timeout_seconds: 900`.
2. Em `chamar_ollama`, quando o provider ativo for `llm-studio`, passar `timeout=(30, 900)` para `requests.post`: 30 segundos para estabelecer conexão e até 900 segundos sem dados enquanto aguarda cabeçalhos/corpo da resposta.
3. Para todos os demais providers, manter exatamente o timeout atual `600`.
4. Manter `stream: false`, retries, payloads, modelo e provider ativo sem alteração.
5. Cobrir com testes que o perfil `llm-studio` recebe o tuple configurado e que os outros perfis continuam recebendo `600`.

## Limites e interpretação

- 900 segundos corresponde aos 900.000 ms do exemplo do OpenCode para a espera da resposta. Não é um limite total de duração da chamada; em `requests`, o timeout de leitura mede inatividade entre dados recebidos.
- Não haverá implementação de SSE nem de timeouts independentes para cabeçalho e chunk, pois a integração atual usa resposta JSON não-streaming.
- Se o usuário quiser o LM Studio como provider ativo, isso será uma decisão separada; este trabalho só configura os limites do perfil.

## Critérios de aceite

1. O perfil `llm-studio` contém 30 s de connect e 900 s de read timeout.
2. Testes provam que somente `llm-studio` recebe o timeout ampliado.
3. `llm.active` permanece `llama-cpp`, e o fluxo continua não-streaming.
4. Testes existentes de geração de notas continuam passando.
