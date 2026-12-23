# Design — Exclusão de pastas de evento pelo painel

## Intenção

Permitir que a pessoa remova uma pasta de evento diretamente do card do painel, em qualquer coluna, e que o evento deixe de aparecer nos controles correntes do projeto. A ação é permanente; a confirmação exige digitar `EXCLUIR` para reduzir enganos.

## Abordagens

1. **Exclusão permanente por evento com tombstone e locks compartilhados (escolhida):** apagar somente uma pasta que corresponda a um evento atualmente elegível para card, sob a raiz configurada; registrar o evento como `deleted` nos manifestos relacionados e ocultá-lo das listagens correntes do painel e da CLI. Preservar o histórico dos jobs e os eventos irmãos de lotes. Coordenar submissão, worker, retenção e captura por locks para bloquear exclusões durante processamento ou gravação e evitar que a retenção recrie o estado apagado.
2. **Apagar também todo o histórico dos manifestos:** remover as referências do evento dos registros dos jobs. Foi descartada porque altera o histórico e pode corromper a representação de jobs com vários eventos.
3. **Ocultar sem apagar os arquivos:** foi descartada porque não exclui a pasta pedida.

## Escopo

- Cada card mostra um botão pequeno de lixeira alinhado ao tema, no canto inferior direito. Ele aparece em todas as colunas; fica desabilitado quando o estado do evento **ou do job** está na fila, em execução ou aguardando revisão, com explicação acessível.
- Ao acionar o botão, abrir um diálogo acessível que informa e anuncia o nome literal da pasta, além de informar que áudio, transcrição, notas e estado local serão apagados. Habilitar a confirmação somente quando o campo corresponder exatamente a `EXCLUIR`.
- Uma rota local valida a palavra, confirma que o alvo é um evento/card elegível (nunca diretórios de controle ou diretórios genéricos), verifica a contenção na raiz configurada e rejeita links simbólicos. Só então remove a pasta completa.
- O servidor de captura mantém o lock do evento durante toda a sessão WebSocket. O início de uma sessão e a exclusão usam a mesma coordenação de submissão; o endpoint recusa a exclusão sem esperar quando a captura ou worker mantém o lock.
- A aquisição dos locks de submissão e evento percorre diretórios por descritores (`dir_fd`) com `O_NOFOLLOW`; os arquivos de lock também são abertos sem seguir symlinks. Os consumidores revalidam os guards nos limites de mutação e persistem jobs/estado/logs relativamente aos descritores verificados quando possível. A exclusão confere a identidade (`st_dev`/`st_ino`) do evento contra o descritor bloqueado, move a entrada para quarentena temporária e remove o conteúdo por esse descritor, sem resolver novamente o nome original para apagar uma pasta substituta.
- A limpeza por retenção compartilha a coordenação de submissão e o lock do evento, revalida o evento sob lock e não persiste estado se a pasta tiver sido excluída.
- Após a remoção, persistir `status: deleted` para aquele evento nos manifestos pertinentes, sem apagar histórico dos jobs ou referências dos eventos irmãos. As listagens correntes do painel e da CLI omitem eventos tombstoned; consulta direta de um job por ID pode continuar mostrando o tombstone para auditoria.
- Atualizar a interface após sucesso e anunciar o resultado; erro não pode ser mostrado como exclusão concluída.

## Fora de escopo

- Apagar diretórios arbitrários fora da raiz de material ou pastas que não correspondem a um evento/card.
- Cancelar jobs, apagar manifestos/logs inteiros ou remover eventos irmãos de jobs em lote.
- Permitir exclusão enquanto houver gravação, job na fila, execução ou revisão de falantes.
- Recuperar uma pasta depois da exclusão.

## Restrições e validação

- A exclusão deve coordenar-se com submissões, workers, gravações e limpeza de retenção para não apagar um evento em uso nem permitir que uma operação concorrente ressuscite seus arquivos ou estado.
- A validação de caminho deve acontecer no servidor; a confirmação da interface não substitui a validação do endpoint.
- Locks abertos durante uma troca temporária de symlink não podem apontar para fora da raiz nem ser tratados como se protegessem a entrada legítima depois que o symlink for restaurado.
- Testar confirmação incorreta/ausente sem alteração no disco; diretório de controle e diretórios não-evento preservados; eventos em gravação/job e caminhos simbólicos preservados; estado misto em job de lote bloqueado no painel; exclusão de evento pendente sem job; exclusão de um evento de job em lote mantendo os irmãos e o histórico; corrida determinística entre retenção e exclusão; ausência dos eventos removidos nas listas correntes do painel/CLI; anúncio acessível do nome literal da pasta.
- Atualizar README, mapa do projeto e histórico do ROADMAP.

## Problema observado no browser

O browser mostrou erro ao executar a limpeza de áudio: `POST /api/audio/retention` retornou `404`, e `GET /api/jobs` não incluía `audio_retention_days`. A causa é o processo do servidor ainda estar na versão anterior às rotas novas; a tela já carregava os assets novos. Nenhuma pasta ou áudio foi removido. Uma reinicialização segura do servidor é necessária para ativar as rotas, sem interromper gravação em andamento.
