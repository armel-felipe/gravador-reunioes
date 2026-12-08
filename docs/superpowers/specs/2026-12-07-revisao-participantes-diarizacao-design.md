# Revisão de participantes e diarização — desenho

## Contexto

Na gravação `2026_12_04_13_15_Checkpoint_Raltton`, o pyannote produziu 12
rótulos de falante. A fusão conservadora não encontrou nenhum par com
similaridade acima de `0.85`, então a saída manteve 12 rótulos e as notas
ficaram excessivamente fragmentadas para uma reunião com dois participantes.

O processamento atual roda como job local desacoplado e executa transcrição,
diarização, fusão, mapeamento, alinhamento e notas em sequência. Hoje não há
uma pausa para o usuário confirmar a identidade dos falantes antes de gerar as
notas.

O usuário normalmente não sabe a quantidade exata de vozes ao processar. Pode
haver vozes adicionais de vídeos ou áudio de fundo, que devem permanecer
separadas dos participantes reais.

## Objetivos

- Tornar obrigatória a lista de nomes dos participantes para cada novo job.
- Usar a lista como referência de identidade, sem obrigar a diarização a
produzir exatamente esse número de clusters.
- Reduzir fragmentação de rótulos usando evidência de múltiplos trechos de fala
e, quando disponíveis, pistas separadas de microfone e áudio da aba.
- Manter vozes incidentais, de vídeo ou de fundo separadas dos participantes,
sem atribuí-las a nomes por ordem ou por suposição.
- Pausar antes de gerar as notas para uma única revisão em lote dos candidatos.
- Gerar notas com nomes apenas depois da confirmação do usuário.
- Não persistir perfis ou amostras permanentes de voz entre eventos.

## Fora de escopo

- Exigir que o usuário grave ou forneça amostras de voz de cada participante.
- Impor um limite rígido de falantes igual ao tamanho da lista de participantes.
- Atribuir identidades com base apenas na ordem dos rótulos ou na lista de nomes.
- Manter perfis biométricos permanentes entre eventos.
- Garantir que a diarização automática reconheça nomes sem evidência ou
  confirmação do usuário.

## Desenho proposto

### Lista de participantes

Ao iniciar o processamento, o usuário informa os nomes dos participantes da
reunião. A lista fica vinculada ao job/evento. Ela orienta a resolução das
identidades, mas não será usada como contagem exata nem como máximo de falantes:
falas de vídeos e vozes incidentais podem gerar clusters adicionais.

Se a lista não for fornecida, o início do job deve solicitar os nomes antes de
executar o pipeline.

### Resolução automática de rótulos

O pipeline continua usando o pyannote para obter segmentos e rótulos iniciais.
A resolução posterior deve comparar evidências de vários trechos por rótulo,
evitando decisões com base em apenas um segmento ou em um limiar isolado.
Quando existirem canais separados de microfone e aba, eles podem contribuir
como pistas auxiliares.

Fusões automáticas só são aplicadas quando a evidência entre os clusters for
consistente. Rótulos incertos permanecem separados para revisão; não se força
uma saída com dois falantes apenas porque há dois nomes no roster.

### Pausa para revisão humana

Após transcrição, diarização, fusão e mapeamento de voz, o job entra no estado
`awaiting_speaker_review` e persiste um pacote local de revisão contendo:

- lista de rótulos/candidatos e duração total de fala;
- um ou mais trechos curtos e representativos de cada candidato;
- fusões candidatas e nível/motivo de confiança;
- sugestões de associação aos nomes do roster somente quando houver evidência;
- candidatos sem correspondência e possíveis vozes incidentais.

O assistente apresenta os candidatos em uma única rodada, antes de alinhar a
transcrição final e gerar as notas. O usuário pode confirmar/corrigir
associações, unir rótulos duplicados, ou marcar um candidato como voz incidental
ou desconhecida. O pipeline não pode tratar silêncio ou falta de resposta como
confirmação.

### Retomada e geração de notas

As confirmações ficam associadas ao job/evento. Ao retomar o job, o pipeline
aplica o mapa confirmado, refaz alinhamento e notas e conclui o evento. Se o
usuário não responder, o job permanece pausado em `awaiting_speaker_review`;
nenhuma nota é gerada com nomes inferidos sem confirmação.

Os trechos de revisão ficam apenas no diretório temporário local do evento e
seguem a política de retenção/limpeza de materiais existente. Não se criam
perfis de voz persistentes para eventos futuros.

## Fluxo de dados

1. O usuário informa os nomes dos participantes.
2. O job local inicia transcrição e diarização.
3. A resolução automática consolida rótulos com evidência consistente e
   mantém candidatos incertos separados; canais auxiliares são usados quando
   disponíveis.
4. O pipeline gera e persiste o pacote local com candidatos e trechos curtos.
5. O job muda para `awaiting_speaker_review` e aguarda confirmação.
6. O assistente apresenta a revisão em lote; o usuário confirma identidades,
   fusões, vozes incidentais e rótulos desconhecidos.
7. O job retoma, aplica as confirmações, alinha a transcrição e gera as notas.
8. O relatório final registra fusões automáticas, decisões do usuário e vozes
   que permaneceram incidentais/desconhecidas.

## Falhas e casos-limite

- **Nenhum nome informado:** não iniciar o pipeline; pedir a lista.
- **Mais clusters que participantes:** não fundir automaticamente apenas para
  igualar a contagem; apresentar clusters extras para revisão.
- **Rótulo sem áudio representativo:** apresentar o rótulo como não revisável e
  não atribuir um nome automaticamente.
- **Identidade ambígua:** apresentar como desconhecida/incerta.
- **Voz incidental de vídeo:** manter separada até o usuário classificá-la;
  nunca atribuí-la automaticamente a um participante.
- **Job retomado após pausa:** reutilizar transcrição, diarização e fusões
  válidas; refazer etapas derivadas somente quando as confirmações mudarem.
- **Job interrompido enquanto aguarda resposta:** preservar o estado e permitir
  retomada sem repetir as etapas pesadas.

## Testes e critérios de aceitação

- Job sem lista de participantes não avança para transcrição.
- Lista de dois nomes não limita rigidamente o número de clusters.
- Saída com dois participantes e vozes incidentais mantém os extras separados.
- Rótulos claramente duplicados podem ser unidos com evidência consistente de
  múltiplos trechos.
- Rótulos ambíguos permanecem separados e são apresentados para revisão.
- Uma identidade não confirmada nunca aparece como nome nas notas.
- O estado `awaiting_speaker_review`, o pacote de trechos e a retomada sobrevivem
  ao encerramento da sessão/chat.
- Uma confirmação altera alinhamento/notas sem repetir transcrição ou
  diarização válidas.
- Os trechos temporários permanecem locais e nenhum perfil de voz é persistido
  entre eventos.
- A suíte do projeto continua passando.

## Trade-offs

- A confirmação humana adiciona uma pausa ao fluxo, mas evita nomes inventados
  e separa falas incidentais dos participantes.
- Manter rótulos incertos separados pode deixar duplicatas visíveis, porém é
  preferível a atribuir uma fala à pessoa errada.
- O roster fornece nomes esperados, não biometria: associação automática só é
  confiável com evidência existente ou confirmação do usuário.
