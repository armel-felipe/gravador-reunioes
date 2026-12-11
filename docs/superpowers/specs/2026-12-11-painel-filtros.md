# Especificação — Filtros do painel de processamento

## Objetivo

Melhorar `/painel` para localizar jobs por data e por etapa/status, removendo
da lista os eventos antigos que já têm notas concluídas e cujo áudio foi
apagado pela retenção.

## Comportamento aprovado

- A data do evento vem do prefixo `AAAA_MM_DD_HH_MM` do nome do projeto.
- O filtro de data é opcional e seleciona um dia; sem seleção, todas as datas
  são exibidas.
- O filtro de status é opcional e oferece:
  - Na fila
  - Transcrevendo áudio
  - Diarizando
  - Tratando falantes
  - Aguardando revisão de falantes
  - Criando nota
  - Concluído
  - Concluído parcialmente
  - Falhou
  - Interrompido
- `fundir`, `mapear`, `revisar_falantes` e `alinhar` são agrupados em
  **Tratando falantes**, exceto `revisar_falantes` quando o processamento está
  aguardando confirmação, que aparece como **Aguardando revisão de falantes**.
- `completed_with_errors` aparece como **Concluído parcialmente**.
- A API remove um evento somente quando o áudio não existe mais e o artefato
  de notas está concluído e válido. Jobs ativos não são removidos por essa
  regra.
- Em jobs com vários eventos, o filtro de data ou de etapa mostra somente os
  eventos correspondentes, sem duplicar o job.
- A API continua somente leitura, com polling de três segundos e os mesmos
  limites e validações de segurança existentes.

## Validação

- Testes Python cobrem a ocultação seletiva de eventos antigos e a preservação
  de jobs ativos.
- Testes Node cobrem a extração da data, a tradução dos estágios e o filtro
  seletivo de jobs/eventos.
- A suíte completa Python e Node permanece verde.
