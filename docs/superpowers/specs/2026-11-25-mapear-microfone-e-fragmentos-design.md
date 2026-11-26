# Mapear canal do microfone e absorver fragmentos — Design

**Data:** 2026-11-25
**Status:** Aprovado pelo usuário
**Substitui parcialmente:** `2026-11-19-lista-participantes-notas-design.md` (regra da linha fixa) e `2026-11-22-mapear-speaker-microfone-design.md` (formato de apresentação)

## Objetivo

Fazer a transcrição e as notas refletirem quem realmente falou, sem empilhar participantes fictícios:

1. Identificar qual rótulo `SPEAKER_XX` da diarização do áudio mixado corresponde à voz capturada pelo canal do microfone e exibi-lo como `Felipe Armel (SPEAKER_XX)`.
2. Não acrescentar linha extra de participante: o nome substitui o rótulo na mesma pessoa, e `(microfone)` deixa de existir.
3. Absorver clusters com menos de um minuto de fala no speaker de maior similaridade de voz, em vez de tratá-los como pessoas novas.
4. Nunca presumir que o dono do microfone é o `SPEAKER_00`: a identificação vem da diarização do canal do microfone, não da posição na lista.

## Contexto atual

- A extensão transmite `tab` e `mic` separadamente; `AudioStore` grava `audio/bruto/<base>_mic.pcm` e `..._tab.pcm` e mistura tudo em um WAV mono usado por transcrição e diarização.
- `02_diarizar.py` diariza o WAV misturado; a voz do microfone fica **dentro** dos rótulos `SPEAKER_xx`.
- `fundir.py` só funde clusters com similaridade de voz acima de `diarizacao.limiar_fusao`, então clusters curtos (ruído, cross-talk, respiração) sobrevivem como speakers independentes.
- `notas.montar_secao_participantes` adiciona `Felipe Armel (microfone)` sempre que o PCM do microfone é válido, **além** de listar todos os `SPEAKER_xx`. Resultado: uma linha a mais que o número real de pessoas.
- `STAGES = ("transcrever", "diarizar", "fundir", "alinhar", "notas")` — não existe etapa ligando o canal do microfone à diarização. É o ponto em que o fluxo está quebrado.
- Já existe design aprovado em 22/11 sobre mapear o speaker do microfone, nunca implementado; este documento o atualiza e o estende com a absorção de fragmentos.

## Evidência no evento `2026_11_24_20_11_Ralfton_-_checkpoint`

- Diarização bruta: 6 clusters. Após `fundir.py`: 5 (`SPEAKER_00`…`SPEAKER_04`).
- `SPEAKER_03` fala 25 s e `SPEAKER_04`, 6 s — fragmentos, não pessoas.
- Correlação entre a energia do `mic.pcm` e os turnos da diarização: 81,3% do tempo com microfone ativo cai em `SPEAKER_00`; os demais ficam entre 0,0% e 2,3%.
- A reunião teve três pessoas. A nota atual lista seis linhas.

## Decisões

- Formato de apresentação: `Felipe Armel (SPEAKER_00)` na transcrição e nas notas; o ID original nunca é descartado.
- Fragmentos: cluster com tempo de fala abaixo do limite é absorvido pelo speaker de maior similaridade cosine, **sem limiar absoluto**. Cada decisão fica registrada em arquivo auditável.
- Identificação do microfone: diarização do canal `mic` + embeddings de voz + limiar e margem conservadores. Evidência insuficiente resulta em `unknown`.
- `unknown` significa listar apenas os rótulos diarizados; a presença do PCM, por si só, não prova que Felipe participou.
- Alcance: novas gravações (via worker) e o evento `2026_11_24_20_11_Ralfton_-_checkpoint`. Eventos antigos permanecem como estão até serem reprocessados.
- Notas deste evento serão regeradas com o LLM (`04_notas.py`), não remendadas.

## Arquitetura

```
transcrever → diarizar → fundir (funde + absorve fragmentos) → mapear → alinhar → notas
```

Cada unidade tem uma responsabilidade única e interface própria:

- `scripts/fundir.py`
  - `extrair_embeddings_por_speaker(waveform, sample_rate, diarizacao, modelo) -> dict[str, np.ndarray]` — extrai o embedding médio normalizado por speaker (até 20 segmentos mais longos com pelo menos 0,5 s). Reaproveitado pela fusão e pelo mapa.
  - `absorver_fragmentos(embeddings, por_speaker, limite_segundos) -> tuple[dict, list]` — devolve o mapa de fusão atualizado e a lista de decisões `{fragmento, absorvido_em, similaridade, duracao_s}`.
  - `fundir_por_embedding(wav_path, diarizacao, token, limiar, limite_fragmento_s) -> tuple[list, list]` — devolve os segmentos fundidos e a lista de decisões de absorção; é o único ponto que carrega o modelo e o WAV.
- `scripts/mapear_microfone.py`
  - `decidir_mapeamento(embeddings_mix, embeddings_mic, limiar, margem) -> dict` — função pura, sem I/O.
  - `mapear_evento(nome_base, cfg) -> dict` — converte o PCM em WAV temporário, diariza o canal do microfone, extrai embeddings dos dois lados, decide e grava o mapa.
- `scripts/alinhar.py` / `scripts/03_alinhar.py`
  - `rotulo_exibicao(speaker, mapa) -> str` — devolve `Felipe Armel (SPEAKER_00)` ou o rótulo original.
- `scripts/notas.py`
  - `montar_secao_participantes(transcricao, mapa_voz=None)` — coleta os rótulos na ordem de primeira fala e renderiza cada um com `rotulo_exibicao`, de modo que a lista use o mesmo nome da transcrição mesmo quando a nota é regerada a partir de uma transcrição antiga. Sem linha fixa, sem duplicatas.
- `scripts/processamento.py`
  - registra a etapa `mapear` em `STAGES`, com validação de saída e invalidação de etapas derivadas.
- `scripts/common.py`
  - `audio_paths` ganha `mic_pcm`, `tab_pcm`, `mapa_voz_json` e `fragmentos_json`.

## Regras de absorção de fragmentos

1. Aplicar depois da fusão por similaridade e antes de renumerar os rótulos.
2. Tempo de fala de um cluster = soma de `end - start` dos seus segmentos.
3. Cluster com tempo `< diarizacao.absorver_fragmentos_segundos` (padrão 60) e com embedding é reatribuído ao cluster de maior similaridade cosine entre os demais.
4. Sem limiar absoluto e sem margem: o mais similar vence, conforme decisão do usuário.
5. Processar do fragmento mais curto para o mais longo, uma única passada, para manter o resultado determinístico.
6. Fragmento sem embedding elegível (todos os segmentos < 0,5 s) permanece com o próprio rótulo.
7. Cada absorção é registrada no sidecar `transcricoes/_tmp/<base>_fragmentos.json` com `fragmento`, `absorvido_em`, `similaridade` e `duracao_s`.

## Regras de mapeamento do microfone

1. A etapa roda apenas se `audio/bruto/<base>_mic.pcm` existir e não estiver vazio; caso contrário, `unknown` com motivo `sem_microfone`.
2. Taxa de amostragem do PCM: o arquivo não tem cabeçalho. Derivar de `bytes / 2 / duração_do_wav_mixado` e arredondar para a taxa comum mais próxima (16 000, 44 100 ou 48 000 Hz) se estiver a 2% ou menos; fora disso, `unknown` com motivo `taxa_indeterminada`.
3. Diarizar o canal do microfone com o mesmo modelo de `config.yaml`.
4. Cluster dominante do microfone = maior tempo de fala. Exigir dominância `>= mapeamento_mic.dominancia_minima` (padrão 0,7) sobre o tempo total de fala do canal; senão `unknown` com motivo `vozes_multiplas_no_microfone`.
5. Comparar o embedding do cluster dominante com o embedding de cada speaker da diarização fundida.
6. `matched` exige simultaneamente: similaridade com o melhor candidato `>= mapeamento_mic.limiar` e margem sobre o segundo colocado `>= mapeamento_mic.margem`. Caso contrário, `unknown` com motivo `baixa_confianca` ou `empate`.
7. Se o speaker do mix escolhido não tiver embedding elegível, `unknown` com motivo `speaker_sem_embedding`.
8. O mapa é gravado de forma atômica em `transcricoes/_tmp/<base>_mapa_voz.json`. `mic_cluster` é o rótulo interno da diarização do canal do microfone; `mix_speaker` é o rótulo da diarização do WAV mixado. Esquema (valores ilustrativos):

```json
{
  "status": "matched",
  "reason": null,
  "mix_speaker": "SPEAKER_00",
  "mic_cluster": "SPEAKER_00",
  "similarity": 0.0,
  "margin": 0.0,
  "dominance": 0.0,
  "candidates": [{"mix_speaker": "SPEAKER_00", "similarity": 0.0}],
  "created_at": "2026-11-25T00:00:00-03:00"
}
```

9. Falha do pyannote, PCM corrompido ou qualquer exceção resultam em `unknown`, sem interromper o processamento.

## Apresentação

- Transcrição: `**[HH:MM:SS] Felipe Armel (SPEAKER_00):** …` para o rótulo mapeado; demais rótulos inalterados.
- Notas: `## Participantes` lista os rótulos na ordem de primeira fala, uma linha por pessoa, sem `(microfone)` e sem linha extra.
- Mapa `unknown`: participantes apenas com os rótulos `SPEAKER_xx`, sem inferir identidade.
- O mapa é opcional em toda a cadeia: ausência do arquivo equivale a `unknown`.

## Integração no worker

- `STAGES` passa a ser `("transcrever", "diarizar", "fundir", "mapear", "alinhar", "notas")`.
- `stage_output_path` inclui `mapear` → `mapa_voz_json`; `validate_stage_output` exige JSON com `status` em `{"matched", "unknown"}`.
- Invalidação: `alinhar` e `notas` só contam como concluídas se a saída for mais recente que o mapa. Quando o mapa é criado ou atualizado, o worker refaz essas etapas mesmo em `resume`.
- Reprocessar a partir de `mapear` não reexecuta Whisper.

## Configuração

```yaml
diarizacao:
  absorver_fragmentos_segundos: 60

mapeamento_mic:
  limiar: 0.60        # calibrado com o evento de 24/11 na implementação
  margem: 0.10
  dominancia_minima: 0.70
```

Os valores de `limiar` e `margem` são calibrados medindo as similaridades reais do evento de 24/11; os testes unitários usam embeddings sintéticos e não dependem do valor exato.

## Falhas e compatibilidade

- PCM e WAV brutos nunca são alterados nem apagados; o WAV temporário do microfone é removido ao final.
- Nenhuma chamada nova ao Whisper.
- Eventos já processados continuam válidos; nada é reescrito sem reprocessamento explícito.
- O token do HuggingFace continua sendo lido apenas pela função existente; `.env` não é exposto nem versionado.
- Erros da etapa de mapa degradam para rótulos genéricos e ficam no log do evento.

## Validação

Testes unitários com embeddings falsos determinísticos:

- absorção de fragmento <60 s no mais similar e sidecar correto;
- fragmento sem embedding permanece;
- `matched` claro;
- `unknown` por baixa confiança, empate, mic sem fala útil, múltiplas vozes sem dominância e speaker sem embedding;
- PCM ausente, vazio, corrompido e taxa indeterminada;
- participantes sem duplicata e sem `(microfone)`;
- rótulo renderizado com ID preservado;
- ordem das etapas, validação e invalidação de `alinhar`/`notas` no worker.

Aceite no evento `2026_11_24_20_11_Ralfton_-_checkpoint`:

- `mapear` sobre os artefatos existentes; resultado coerente com a correlação de energia medida (81,3% em `SPEAKER_00`);
- transcrição e participantes com 3 linhas, sem `(microfone)`;
- suítes completas verdes: `pytest scripts/ server/ native_host/` e `node --test extension/*.test.js`;
- notas regeradas com `04_notas.py` e conferidas no final.

## Fora de escopo

- Identificar todos os participantes por nome (R-002 continua planejada).
- Regravar áudio, alterar captura ou permissões do microfone.
- Reprocessar automaticamente os eventos antigos.
- Trocar o modelo de diarização ou de embeddings.
- Reescrever o conteúdo das notas antigas sem regeneração por LLM.
