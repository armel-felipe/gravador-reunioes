# Retenção de áudios em 8 dias

## Intenção

Reduzir a retenção dos áudios brutos para 8 dias e executar agora a limpeza correspondente, mantendo transcrições e notas.

## Abordagens consideradas

- **Configuração central (escolhida):** definir `limpeza.dias_retencao_audio: 8` e sincronizar a documentação operacional. Mantém o limite ajustável sem duplicar lógica.
- **Limite fixo no código:** substituir o valor no script de limpeza. Rejeitada porque ignora a configuração central do projeto.

## Escopo e restrições

- A limpeza existente compara a data de modificação do WAV mais recente do evento com o limite e exige que a nota final exista.
- Remover somente arquivos sob `audio/` dos eventos elegíveis; manter transcrições e notas.
- Preservar a proteção atual para eventos sem nota e para caminhos fora da raiz do evento.
- Atualizar `config.yaml`, a skill `limpar-material`, `README.md`, `mapa.md` e `ROADMAP.md`.
- Não mudar agendamento nem outros critérios da limpeza.

## Validação

Adicionar/ajustar testes para o limite de 8 dias, executar os testes da limpeza e as suítes documentadas. Antes da limpeza real, registrar tamanho de `99_material`; depois, reportar arquivos removidos e espaço liberado.
