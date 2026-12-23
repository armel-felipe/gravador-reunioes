# Design — Abrir artefatos e retenção manual de áudio no painel

## Intenção

Abrir transcrições e notas no aplicativo padrão do macOS e permitir uma limpeza manual, controlada por idade, que preserve os áudios até haver transcrição diarizada e notas válidas. O estado da retenção deve continuar visível no painel para acompanhamento.

## Escopo

- Trocar a navegação que mostra Markdown no navegador por uma ação local que abre o artefato validado com o aplicativo padrão do macOS.
- Colocar no cabeçalho do painel, junto a **Atualizar**, um campo de dias preenchido com `limpeza.dias_retencao_audio` e uma ação para verificar e remover áudios elegíveis. O valor editado vale somente para aquela execução.
- Reusar a lógica de `scripts/limpar.py`. Manter como referência de idade a modificação do WAV mais recente, que é o critério atual.
- Só remover `audio/` quando o WAV exceder o limite e os artefatos finais de transcrição diarizada e notas passarem pela validação existente. Preservar transcrições, notas e demais arquivos fora de `audio/`.
- Persistir a remoção como metadado de retenção do evento (estado `removed`, instante e limite usado), sem substituir o status de processamento `completed`. Mostrar no cartão concluído o estado **Áudio removido** e manter as notas acessíveis.
- Informar o resultado da execução, incluindo eventos/arquivos removidos e itens ignorados por não atenderem aos critérios. Confirmar a ação destrutiva antes de executá-la.

## Fora de escopo

- Alterar o limite salvo no `config.yaml` durante uma execução manual.
- Iniciar ou retomar processamento, transcrever eventos pendentes ou remover transcrições/notas.
- Abrir arquivos por um `file://` do navegador ou baixar o Markdown como substituto da abertura no app padrão.
- Alterar o status principal do job ou apagar áudio de evento com processamento ativo.

## Abordagens

1. **Rotas locais seguras e lógica de limpeza compartilhada (escolhida):** validar os caminhos no servidor, acionar `/usr/bin/open` sem shell para os artefatos e chamar a mesma rotina de retenção pela API e pelo fluxo automático. Centraliza regras e deixa um estado durável para o painel.
2. **Limpeza independente do painel:** implementar uma segunda rotina de exclusão dentro do servidor. Foi descartada porque as regras manual e automática poderiam divergir.
3. **Servir/baixar os artefatos pelo navegador:** não garante que sejam abertos no aplicativo padrão, portanto não atende ao pedido.

## Restrições e decisões

- O servidor é local e o projeto é operado no macOS. A rota de abertura deve aceitar somente os dois tipos conhecidos de artefato e caminhos contidos no evento/material.
- A idade é calculada como hoje: `datetime.now()` comparado ao `mtime` do WAV mais recente, com remoção somente quando ele é mais antigo que o limite.
- A retenção exige arquivos finais não vazios e válidos conforme `validate_stage_output` para `alinhar` e `notas`; jobs/eventos em andamento são preservados.
- O metadado de retenção é separado do status do pipeline para não interferir em reconciliação ou retomada de jobs.
- O campo deve aceitar dias inteiros positivos dentro de um limite seguro; erro de validação não pode iniciar exclusão.
- A interface deve continuar acessível e responsiva, funcionar com polling e não encerrar/duplicar uma execução manual em andamento.

## Validação

Adicionar testes Python para elegibilidade, atualização persistente do estado, proteção de caminhos e rotas de abrir/limpar; adicionar testes Node para controles, confirmação, resultado, estado visível e manutenção dos links. Executar as suítes documentadas em `AGENTS.md`, além dos testes focados. Atualizar `README.md`, `mapa.md` e o histórico do `ROADMAP.md`.
