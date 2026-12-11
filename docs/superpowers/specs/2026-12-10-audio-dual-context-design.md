# Captura de áudio com contextos independentes

## Intenção

Permitir que a gravação da aba e do microfone continue funcionando mesmo
quando a saída física selecionada pelo macOS (por exemplo, HDMI/DisplayPort)
falhar. A reunião continuará audível quando a saída física funcionar, mas a
reprodução não será capaz de derrubar o processamento PCM.

## Objetivos

- Processar e enviar PCM sem depender de alto-falantes, HDMI, DisplayPort ou
  interface USB de saída.
- Manter a reprodução audível do áudio da aba quando houver uma saída
  disponível.
- Tratar falha do contexto de reprodução como degradação de reprodução, não
  como falha da gravação.
- Preservar a captura do microfone, a temporização compartilhada e o protocolo
  WebSocket atual.
- Não adicionar dependências.

## Fora de escopo

- Capturar diretamente o sinal de um dispositivo físico do macOS.
- Corrigir drivers, CoreAudio ou dispositivos HDMI/DisplayPort.
- Alterar o modelo de mistura, diarização ou transcrição.
- Garantir reprodução quando o sistema não possui nenhuma saída funcional.

## Abordagens consideradas

1. **Um único contexto com `sinkId: { type: "none" }`:** elimina a dependência
   da saída física, mas também elimina a reprodução audível.
2. **Dois contextos independentes — escolhido:** um contexto silencioso para
   Worklet/PCM e um contexto separado para reproduzir somente o áudio da aba.
   A falha do segundo não interrompe o primeiro.
3. **Captura direta de dispositivo físico:** não corresponde ao fluxo
   `tabCapture`, adiciona acoplamento ao macOS e não corrige uma saída
   CoreAudio quebrada.

## Design

`extension/offscreen.js` terá dois recursos:

- `ctx`: contexto de processamento criado com
  `new AudioContext({ sinkId: { type: "none" } })`. Os streams continuam
  alimentando `AudioWorkletNode`s e o `ctx.destination` silencioso apenas
  mantém o grafo ativo.
- `playbackCtx`: contexto separado, criado somente para o stream da aba. A
  cadeia `MediaStreamSource -> GainNode -> playbackCtx.destination` mantém a
  reprodução audível. A criação, retomada ou erro desse contexto será
  best-effort; qualquer falha será registrada localmente e não chamará o
  encerramento fatal da gravação.

O contexto de processamento continuará sendo a única fonte de
`sample_rate` enviado ao servidor e continuará determinando a saúde da
gravação. A limpeza de parada, erro fatal e erro de inicialização fechará
ambos os contextos e interromperá todos os tracks.

## Critérios de aceitação

- O teste de inicialização comprova que o contexto de processamento recebe a
  opção de sink silencioso.
- O teste comprova que a reprodução usa um contexto distinto e somente o
  stream da aba.
- O teste comprova que uma falha ao criar, retomar ou executar o contexto de
  reprodução não envia `capture:fatal-error` nem impede o início da sessão.
- A suíte JavaScript existente continua passando.
- A suíte Python existente continua passando.
- Uma validação manual registra PCM não-zero da aba e do microfone, reprodução
  audível em uma saída funcional e encerramento limpo.

## Decisões pendentes do implementador

- Nomear os helpers conforme o estilo existente do arquivo.
- Escolher a forma mínima de observabilidade local para falha de reprodução,
  sem mudar o protocolo do servidor nem expor erros transitórios ao usuário
  como falha de gravação.
