# Skill para identificar participantes e gerar DOCX — Design

## Objetivo

Criar uma skill acionada quando Felipe pedir uma versão Word/DOCX de uma nota de reunião. A skill identifica os speakers, abre a nota com a lista de participantes, substitui rótulos `SPEAKER_x` por nomes conhecidos e aplica as mesmas substituições aos responsáveis do plano de ação.

## Fluxo e evidências

1. Localizar a nota Markdown indicada (ou pedir qual nota usar) dentro de `99_material/<evento>/notas/` e localizar a transcrição correspondente.
2. Perguntar os participantes quando isso ajudar a identificação, sem exigir que Felipe forneça nomes se a evidência já for suficiente.
3. Quando os arquivos brutos estiverem disponíveis, usar `audio/bruto/*_mic.pcm` como evidência de que a voz capturada pelo microfone é Felipe Armel. Os canais são capturados separadamente, mas a diarização padrão usa o WAV mixado; portanto, só atribuir um `SPEAKER_x` a Felipe por esse método se a fala puder ser correlacionada com segurança. A permissão do microfone deve ser aceita pelo usuário durante a gravação; a skill não altera permissões do sistema.
4. Usar transcrição, nota e contexto para mapear os demais speakers. Se houver ambiguidade relevante, perguntar antes de finalizar; não inventar nomes nem responsabilidades.
5. Produzir DOCX novo na pasta `notas/`, preservar a nota `.md` e seu conteúdo/estrutura, inserir `Participantes` no início e substituir os rótulos identificados em todo o documento, inclusive no plano de ação.
6. Preservar layout de DOCX existente no evento quando houver; caso contrário, gerar documento legível com cabeçalhos e tabela de ações.

## Segurança e qualidade

- Não modificar nem excluir entradas ou artefatos existentes.
- Manter rótulos não identificados e assinalar a incerteza; não atribuir por palpite.
- Verificar o DOCX gerado abrindo-o e conferindo participantes, substituições e responsáveis.
- Informar o caminho de saída e quais identidades permaneceram incertas.

## Escopo

Uma skill em `.opencode/skills/gerar-nota-docx-identificada/SKILL.md`, mais exemplos de prompts de avaliação. A primeira versão orienta o agente a fazer a transformação sem adicionar dependência ou script permanente ao pipeline.
