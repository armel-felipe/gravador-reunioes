# Design — Timeout de 20 minutos para chamadas de notas

## Intenção

Permitir que qualquer provider usado para gerar notas aguarde até 20 minutos por resposta, evitando falhas prematuras em inferências lentas, especialmente nos modelos locais.

## Escopo

- Aplicar timeout de leitura de 1.200 segundos a todos os providers de notas: `llama-cpp`, `games-llama-cpp`, `ollama-local`, `llm-studio`, `games`, `ollama-cloud` e `openrouter`.
- Manter o timeout de conexão separado e curto (30 segundos), para falhas de conexão não aguardarem 20 minutos.
- Adicionar testes para confirmar o timeout de leitura para todos os perfis.
- Atualizar `README.md`, `mapa.md` e `ROADMAP.md`, conforme a governança do projeto.

## Abordagens consideradas

1. **Timeout uniforme de 20 minutos para todos os providers:** simples e coerente com a preferência por facilitar a configuração. Escolhido.
2. **Timeout por provider:** permite diferenciar modelos locais e externos, mas adiciona configuração sem necessidade agora.
3. **Aumentar somente `games-llama-cpp`:** menor alcance, mas não atende ao pedido de padronizar todos os perfis.

## Critérios de validação

- Testes unitários verificam 1.200 segundos de leitura e 30 segundos de conexão para todos os providers.
- Job atual de `english_classes` já está concluído; esta mudança afeta processamentos futuros.
- Suítes relevantes de Python passam.
