# Mapear speaker do microfone — Design

**Data:** 2026-11-22
**Status:** Rascunho para revisão do usuário

## Objetivo

Identificar qual rótulo `SPEAKER_XX` da diarização do áudio mixado corresponde à fala capturada pelo microfone local. Quando a correspondência for segura, exibir `Felipe Armel (SPEAKER_XX)` na transcrição e nas notas, preservando o identificador original. O escopo inclui novas gravações e a gravação `2026_11_18_13_16_raflton_checkpoint`.

## Contexto atual

A extensão transmite os canais `tab` e `mic` separadamente. `AudioStore` salva os PCM brutos em `audio/bruto/` e também os mistura em um WAV mono. O pipeline de diarização recebe apenas esse WAV misturado. As etapas de alinhamento e notas recebem rótulos genéricos; a presença do arquivo de microfone pode adicionar Felipe à lista de participantes, mas não identifica um rótulo diarizado.

Os brutos da gravação no escopo ainda existem, assim como a transcrição, diarização original e diarização fundida. O reprocessamento deve reutilizar esses artefatos e não refazer Whisper.

## Solução proposta

Adicionar uma etapa isolada de atribuição pós-diarização:

1. Diarizar o PCM do canal `mic` separadamente quando ele existir.
2. Comparar embeddings de voz dos segmentos/speakers do canal mic com os embeddings dos speakers da diarização fundida do WAV mixado.
3. Produzir um mapa por evento com correspondência, pontuação e decisão (`matched` ou `unknown`).
4. Aplicar a atribuição ao renderizar a transcrição e disponibilizar a identidade às notas.

A etapa será executada após diarização/fusão e antes de alinhamento/notas no processamento futuro. Um comando ou modo de reprocessamento deverá aplicar a etapa à reunião especificada, reutilizando os artefatos existentes. O mapeamento será mantido em arquivo intermediário auditável; os PCM e o WAV não serão modificados.

## Regras de atribuição

- Só mapear para Felipe quando a fala do microfone corresponder a um speaker do mix acima de um limiar conservador.
- O limiar deve ser configurável e calibrado por testes; a pontuação e o resultado devem ficar registrados no mapa.
- Ausência de canal, duração insuficiente, embeddings inválidos, empate, múltiplos candidatos próximos ou múltiplos falantes no microfone resultam em `unknown`, sem interromper o processamento.
- A presença do microfone, por si só, não prova que uma voz é de Felipe.
- Preservar sempre o ID original. A apresentação preferencial é `Felipe Armel (SPEAKER_XX)`.
- Se houver evidência insuficiente, manter o rótulo `SPEAKER_XX` nas saídas e não inferir identidade.

## Falhas e compatibilidade

A etapa é opcional quando os arquivos brutos não estiverem disponíveis. Erros do modelo de atribuição devem ser reportados no log do evento e degradar para rótulos genéricos, sem bloquear transcrição ou notas. Eventos já processados continuam válidos; reprocessar uma reunião deve ser explícito e não substituir os arquivos brutos.

## Validação

Testes unitários cobrirão:

- correspondência clara entre speaker do microfone e speaker do mix;
- baixa confiança, empate e candidatos ambíguos;
- speaker sem embedding e mic sem fala útil;
- ausência dos arquivos PCM;
- múltiplas vozes detectadas no canal mic;
- preservação do rótulo original e fallback sem identidade.

Para a gravação `2026_11_18_13_16_raflton_checkpoint`, validar o mapa contra segmentos reais, confirmar que a transcrição só mostra Felipe junto ao rótulo quando a evidência passar o limiar e verificar que as notas preservam essa associação sem atribuir falas ambíguas.

## Fora de escopo

- Identificar automaticamente todos os participantes por nome.
- Alterar captura, permissões do microfone ou o formato dos arquivos de áudio.
- Refazer a transcrição Whisper da reunião já processada.
- Atribuir nomes a speakers com base apenas no conteúdo semântico das falas.
