# Captura de áudio fail-closed

## Problema

O DevTools do documento offscreen registra `The AudioContext encountered an error from the audio device or the WebAudio renderer.` Esse erro pode interromper o processamento do AudioWorklet enquanto a extensão ainda considera a gravação ativa, deixando canais PCM vazios ou incompletos sem aviso.

## Comportamento desejado

- Qualquer falha crítica do `AudioContext` durante a inicialização ou gravação é fatal.
- Ao detectar a falha, interromper imediatamente as tracks, encerrar a sessão WebSocket e limpar o estado local.
- Comunicar o erro ao background e à interface; a gravação não pode permanecer marcada como ativa.
- Não retomar, trocar de caminho silenciosamente nem continuar gravando após o erro.
- Preservar apenas o áudio já recebido pelo servidor; nunca apresentar a sessão como bem-sucedida.

## Escopo técnico

- `extension/offscreen.js`: observar erro/estado do contexto e centralizar a parada por falha.
- `extension/background.js` e controles de gravação: refletir a falha no estado e encaminhar aviso visível.
- `extension/toaster-content.js`/UI aplicável: apresentar o aviso sem depender de o popup permanecer aberto.
- Testes JS: simular erro do contexto e confirmar limpeza, fim da sessão e estado/UI de erro.

## Critérios de aceite

1. O evento de erro do `AudioContext` encerra a gravação sem aguardar o usuário.
2. Nenhum caminho de recuperação continua a sessão após esse evento.
3. A extensão deixa de reportar “gravando” e mostra uma mensagem de falha.
4. Testes de regressão passam.
5. Uma validação real no Chrome confirma captura PCM nos canais solicitados quando não há erro e parada/aviso quando o erro ocorre.
