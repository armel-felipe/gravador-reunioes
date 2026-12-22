# Mapear speaker do microfone Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Atribuir com segurança o canal de microfone a um speaker da diarização mixada, mostrar `Felipe Armel (SPEAKER_XX)` quando houver evidência suficiente e aplicar isso em novas gravações e em `2026_11_18_13_16_raflton_checkpoint`.

**Architecture:** Diarizar o PCM do microfone separadamente, reutilizar embeddings pyannote da diarização fundida do WAV e comparar vetores por similaridade com limiar e margem configuráveis. Persistir um mapa JSON auditável por evento; o alinhador aplica o nome mantendo o ID. O worker inclui a etapa antes do alinhamento e regenera transcrição/notas derivadas quando o mapa for criado ou atualizado. Casos ausentes ou ambíguos continuam com os rótulos genéricos.

**Tech Stack:** Python 3, pytest, pyannote.audio, PyTorch/torchaudio, NumPy, ffmpeg, YAML, worker local `launchctl`.

## Global Constraints

- Nunca ler, expor, editar ou versionar `.env`; o token HuggingFace continua sendo lido pela função já existente.
- Não alterar nem apagar PCM bruto ou WAV mixado.
- Reutilizar transcrição e diarização existentes ao processar o evento histórico; não executar Whisper de novo.
- Não atribuir Felipe apenas pela existência do arquivo `*_mic.pcm`.
- Em baixa confiança, empate ou múltiplas vozes no mic, manter `SPEAKER_XX`.
- Preservar o identificador original na apresentação `Felipe Armel (SPEAKER_XX)`.
- Rodar os testes Python a partir da raiz: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`.

---

## Arquivos e responsabilidades

- Modify `scripts/common.py`: incluir caminhos dos PCM, diarização do mic e mapa de atribuição em `audio_paths`.
- Modify `server/audio_store.py`: persistir a taxa de amostragem dos PCM nos metadados do evento; testar em `server/test_audio_store.py`.
- Modify `scripts/fundir.py`: extrair embeddings por speaker em uma função reutilizável, mantendo a fusão atual.
- Create `scripts/mapear_microfone.py`: converter PCM para WAV temporário, diarizar canal mic, calcular similaridades e persistir o mapa.
- Modify `config.yaml`: adicionar limites específicos da atribuição, sem alterar os limites de fusão existentes.
- Modify `scripts/03_alinhar.py` and `scripts/alinhar.py`: aplicar mapa confiável no rótulo exibido, preservando `SPEAKER_XX`.
- Modify `scripts/notas.py`: montar participantes sem listar Felipe em duplicidade quando a transcrição já associa seu nome a um ID.
- Modify `scripts/processamento.py`: adicionar a etapa de mapa ao worker, validação e invalidação das saídas derivadas.
- Modify tests: `scripts/test_fundir.py`, `scripts/test_alinhar.py`, `scripts/test_notas.py`, and `scripts/test_processamento.py`.

## Task 1: Extrair embeddings reutilizáveis sem mudar a fusão atual

**Files:**
- Modify: `scripts/fundir.py`
- Test: `scripts/test_fundir.py`

**Interfaces:**
- Add `extrair_embeddings_por_speaker(waveform, sample_rate, diarizacao, modelo) -> dict[str, np.ndarray]`.
- `waveform` is the tensor returned by `torchaudio.load`; `modelo` is an already loaded embedding model. The helper groups segments by speaker, uses at most 20 longest segments of at least 0.5 seconds, and returns normalized mean embeddings.
- `fundir_por_embedding(wav_path, diarizacao, token, limiar=0.85)` must retain its current return format and fusion behavior.

- [ ] **Step 1: Add tests for embedding extraction with a deterministic fake model**

In `scripts/test_fundir.py`, import `extrair_embeddings_por_speaker` and add a fake model whose call returns a fixed tensor based on input length. Test that the helper returns normalized vectors for eligible speakers, skips segments shorter than 0.5 seconds, and leaves a speaker with no eligible segment out of the embedding dictionary.

- [ ] **Step 2: Run the focused test and confirm it fails**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`
Expected: FAIL because `extrair_embeddings_por_speaker` is not defined.

- [ ] **Step 3: Extract the existing per-speaker embedding logic**

Move the grouping, longest-segment selection, 0.5-second minimum, model invocation, averaging, and normalization from `fundir_por_embedding` into `extrair_embeddings_por_speaker`. Keep model loading and WAV loading in `fundir_por_embedding`, then call the helper. Preserve exception handling for individual segments.

- [ ] **Step 4: Run focused fusion tests**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`
Expected: PASS, including existing tests that prove fusion labels and short speakers remain stable.

- [ ] **Step 5: Commit the isolated refactor**

Run:
```bash
git add scripts/fundir.py scripts/test_fundir.py
git commit -m "refactor: reutilizar embeddings por speaker"
```

## Task 2: Implement a pure, conservative speaker-matching function

**Files:**
- Create: `scripts/mapear_microfone.py`
- Test: `scripts/test_mapear_microfone.py`

**Interfaces:**
- Add `decidir_mapeamento(embeddings_mix, embeddings_mic, limiar, margem_minima) -> dict`.
- Return schema: `{"status": "matched"|"unknown", "reason": str|None, "mappings": [{"mix_speaker": str, "mic_speaker": str, "similarity": float, "margin": float}]}`.
- Only produce a `matched` mapping when there is exactly one usable mic speaker, the best cosine similarity is at least `limiar`, and the difference between the best and second-best mix candidates is at least `margem_minima`. Missing candidates or ambiguity return `unknown` with an explicit reason and no mapping.

- [ ] **Step 1: Add passing-shape tests before implementation**

Add unit tests using two-dimensional NumPy vectors for: unique high-confidence match; below-threshold match; top-two tie; no mix embeddings; no mic embeddings; and more than one mic speaker. Assert status, reason, chosen original mix label, cosine score, and margin.

- [ ] **Step 2: Run the new tests and confirm they fail**

Run: `.venv/bin/python -m pytest scripts/test_mapear_microfone.py -q`
Expected: FAIL because the module/function does not exist.

- [ ] **Step 3: Implement pure matching logic**

Implement cosine scoring from already normalized vectors, sort candidates deterministically by descending similarity then speaker label, and enforce both threshold and margin. Do not load models or read files in this function.

Use this decision contract (with `import numpy as np`):
```python
def decidir_mapeamento(
    embeddings_mix: dict[str, np.ndarray],
    embeddings_mic: dict[str, np.ndarray],
    limiar: float,
    margem_minima: float,
) -> dict:
    if len(embeddings_mic) != 1:
        return {"status": "unknown", "reason": "mic_speaker_count", "mappings": []}
    if not embeddings_mix:
        return {"status": "unknown", "reason": "no_mix_embeddings", "mappings": []}
    mic_speaker, mic_vector = next(iter(embeddings_mic.items()))
    scores = sorted(
        (
            (float(np.dot(mic_vector, vector)), speaker)
            for speaker, vector in embeddings_mix.items()
        ),
        key=lambda item: (-item[0], item[1]),
    )
    best_score, best_speaker = scores[0]
    margin = best_score - scores[1][0] if len(scores) > 1 else best_score
    if best_score < limiar:
        return {"status": "unknown", "reason": "below_threshold", "mappings": []}
    if margin < margem_minima:
        return {"status": "unknown", "reason": "ambiguous_margin", "mappings": []}
    return {
        "status": "matched",
        "reason": None,
        "mappings": [{
            "mix_speaker": best_speaker,
            "mic_speaker": mic_speaker,
            "similarity": best_score,
            "margin": margin,
        }],
    }
```

- [ ] **Step 4: Run the focused matching tests**

Run: `.venv/bin/python -m pytest scripts/test_mapear_microfone.py -q`
Expected: PASS for all six cases.

- [ ] **Step 5: Commit the deterministic matching unit**

Run:
```bash
git add scripts/mapear_microfone.py scripts/test_mapear_microfone.py
git commit -m "feat: decidir correspondencia do microfone"
```

## Task 3: Add the event-level mic diarization and mapping artifact

**Files:**
- Modify: `scripts/common.py`
- Modify: `server/audio_store.py`
- Modify: `config.yaml`
- Modify: `scripts/mapear_microfone.py`
- Test: `server/test_audio_store.py`
- Test: `scripts/test_mapear_microfone.py`
- Create: `scripts/test_common.py`

**Interfaces:**
- Extend `audio_paths(nome_base)` with:
  - `mic_pcm`: `audio/bruto/<nome_base>_mic.pcm`
  - `mic_diarizacao_json`: `transcricoes/_tmp/<nome_base>_mic_diarizacao.json`
  - `speaker_map_json`: `transcricoes/_tmp/<nome_base>_mapa_microfone.json`
- `AudioStore.start_session` writes `audio/bruto/<nome_base>_metadata.json` containing the exact PCM `sample_rate` and encoding `s16le`; `audio_paths` exposes it as `audio_metadata_json`.
- Add `main(nome_base)` in `scripts/mapear_microfone.py`, callable as `.venv/bin/python scripts/mapear_microfone.py <nome_base>`.
- Add `diarizacao.limiar_atribuicao_microfone: 0.85` and `diarizacao.margem_atribuicao_microfone: 0.05` as conservative initial values, separate from `limiar_fusao`.
- The map JSON is an object with `schema_version`, `status`, `reason`, and `mappings`; even unavailable/ambiguous cases write a valid object.

The persisted shape is:
```json
{
  "schema_version": 1,
  "status": "matched",
  "reason": null,
  "mappings": [
    {
      "mix_speaker": "SPEAKER_00",
      "mic_speaker": "MIC_00",
      "similarity": 0.91,
      "margin": 0.12
    }
  ]
}
```
For no mic or an ambiguous result, keep the same keys, set `"status": "unknown"`, set a non-empty `"reason"`, and use `"mappings": []`.

- [ ] **Step 1: Test the new paths and configuration defaults**

Add tests that `audio_paths` returns exact event-relative paths; `AudioStore` persists the actual `sample_rate` passed by the capture server; and mapping configuration reads the new keys without changing `limiar_fusao`.

- [ ] **Step 2: Run focused path/config tests and confirm they fail**

Run: `.venv/bin/python -m pytest scripts/test_common.py server/test_audio_store.py scripts/test_mapear_microfone.py -q`
Expected: FAIL on missing path keys and sample-rate metadata.

- [ ] **Step 3: Add path fields and mapping configuration**

Update `scripts/common.py`, `server/audio_store.py`, and `config.yaml` with only the new paths, metadata, and two config keys specified above. Do not modify the active LLM model or any secret/environment file.

The additional YAML keys are:
```yaml
diarizacao:
  limiar_atribuicao_microfone: 0.85
  margem_atribuicao_microfone: 0.05
```
Preserve all existing keys and values in that section.

- [ ] **Step 4: Implement the event-level mapper**

In `main(nome_base)`, load config and paths; if mic PCM is absent or empty, write an `unknown` map and exit successfully. Read sample rate from event metadata. For a legacy event without metadata, infer it only when exactly one supported rate in `{44100, 48000}` makes tab PCM duration agree with the existing mixed WAV duration within 0.1 seconds; otherwise write `unknown` with reason `sample_rate_unknown`. Convert the raw `s16le` mono PCM at the resolved sample rate to a temporary WAV using ffmpeg, diarize that WAV with the configured pyannote pipeline, persist the mic diarization JSON, load the existing mixed diarization (prefer the fused JSON when available), load the mix and mic waveforms, load the existing `wespeaker-voxceleb-resnet34-LM` embedding model once, call `extrair_embeddings_por_speaker` for both channel diarization and mix diarization, call `decidir_mapeamento`, and atomically write the map JSON. Always remove the temporary WAV. Any model/ffmpeg/embedding failure writes an `unknown` result with a reason, logs the failure, and exits successfully so this optional stage does not block notes.

- [ ] **Step 5: Test missing mic, invalid/empty PCM, and atomic map output**

Mock ffmpeg, pyannote, audio loading, and embedding extraction. Assert no model load occurs for a missing mic; failures result in a valid `unknown` artifact; successful matching writes the exact schema; and no raw PCM is changed.

- [ ] **Step 6: Run focused tests and commit**

Run: `.venv/bin/python -m pytest scripts/test_common.py server/test_audio_store.py scripts/test_mapear_microfone.py -q`
Expected: PASS.

Run:
```bash
git add scripts/common.py config.yaml scripts/mapear_microfone.py scripts/test_common.py scripts/test_mapear_microfone.py server/audio_store.py server/test_audio_store.py
git commit -m "feat: mapear diarizacao ao canal de microfone"
```

## Task 4: Apply the speaker map in the transcript and participant list

**Files:**
- Modify: `scripts/03_alinhar.py`
- Modify: `scripts/alinhar.py`
- Modify: `scripts/notas.py`
- Test: `scripts/test_alinhar.py`
- Test: `scripts/test_notas.py`

**Interfaces:**
- Add `aplicar_mapa_speakers(falas, mapa) -> list` in `scripts/alinhar.py`.
- Only a `matched` map changes display labels; the canonical speaker ID is retained as `Felipe Armel (SPEAKER_XX)`.
- If map file is missing, invalid, or `unknown`, alignment output remains byte-compatible in label format (`SPEAKER_XX`).
- `montar_secao_participantes(transcricao, microfone_capturado, mapa=None)` lists Felipe with the matched ID once, and does not also list that mapped ID as a separate participant.

- [ ] **Step 1: Add red tests for label rendering and participant de-duplication**

Test a reliable mapping renders `Felipe Armel (SPEAKER_00)`; unknown and absent maps keep generic IDs; a matched ID appears only once in the participant section; and unmapped speakers remain listed.

- [ ] **Step 2: Run focused tests and confirm they fail**

Run: `.venv/bin/python -m pytest scripts/test_alinhar.py scripts/test_notas.py -q`
Expected: FAIL because mapping application and map-aware participant formatting are not implemented.

- [ ] **Step 3: Implement map application in the alignment helper**

Add `aplicar_mapa_speakers` as a pure transformation that changes only display labels for map entries with `status == "matched"`, retaining each speaker identifier in the string. Update `03_alinhar.py` to load `speaker_map_json` if present and apply it before writing Markdown.

For each mapped ID, the output label is exactly `Felipe Armel (<mix_speaker>)`; all other labels are unchanged.

- [ ] **Step 4: Update participant extraction**

Update `montar_secao_participantes` to accept the mapping, list `Felipe Armel (SPEAKER_XX)` once for the matched ID, list other `SPEAKER_XX` labels normally, and retain the current `Felipe Armel (microfone)` fallback only when mic was captured but no mapping succeeded.

- [ ] **Step 5: Run alignment and notes tests**

Run: `.venv/bin/python -m pytest scripts/test_alinhar.py scripts/test_notas.py -q`
Expected: PASS, including the old behavior for events without mic mapping.

- [ ] **Step 6: Commit transcript and notes presentation**

Run:
```bash
git add scripts/03_alinhar.py scripts/alinhar.py scripts/notas.py scripts/test_alinhar.py scripts/test_notas.py
git commit -m "feat: identificar speaker do microfone nas notas"
```

## Task 5: Integrate mapping into the durable worker and stale-output handling

**Files:**
- Modify: `scripts/processamento.py`
- Test: `scripts/test_processamento.py`

**Interfaces:**
- Set `STAGES` order to `("transcrever", "diarizar", "fundir", "mapear_microfone", "alinhar", "notas")`.
- `stage_output_path(project_root, event, "mapear_microfone")` returns the event’s `speaker_map_json`.
- `_stage_scripts(project_root)["mapear_microfone"]` resolves to `scripts/mapear_microfone.py`.
- `validate_stage_output("mapear_microfone", path)` validates the JSON object schema and accepts valid `unknown` artifacts as completed outputs.
- Add `_stage_output_is_current(project_root, event, stage) -> bool`: an alignment output is stale when the map JSON has a newer `st_mtime_ns`; notes are stale when the aligned transcript has a newer `st_mtime_ns`.

- [ ] **Step 1: Add worker tests for order, skip/resume, and output schema**

Update the pipeline-order test to assert six stages. Add cases where a valid map is reused on resume but an older alignment is regenerated, and where an alignment newer than the map but older than the notes causes notes to be regenerated. Add cases rejecting malformed map JSON and accepting a valid `unknown` map.

- [ ] **Step 2: Run focused worker tests and confirm they fail**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -q`
Expected: FAIL because the worker does not know the new stage.

- [ ] **Step 3: Register the new stage and validate map artifacts**

Add the map output path and script to `processamento.py`. Validate `schema_version == 1`, `status` in `{"matched", "unknown"}`, and `mappings` as a list. Preserve existing validation for all other stages.

- [ ] **Step 4: Rebuild downstream outputs when a map is new**

Before skipping any valid output, call `_stage_output_is_current`. Compare `st_mtime_ns` against the direct upstream artifact: alignment against the map JSON, notes against the aligned transcript. A stale output is rerun even after a worker restart; valid transcription, diarization, fusion, and map outputs are reused. Ensure stage failure is recorded in the existing event manifest/log and the job remains resumable.

Implement the freshness check with these rules:
```python
def _stage_output_is_current(project_root, event, stage):
    output = stage_output_path(project_root, event, stage)
    if not output.is_file():
        return False
    if stage == "alinhar":
        upstream = stage_output_path(project_root, event, "mapear_microfone")
    elif stage == "notas":
        upstream = stage_output_path(project_root, event, "alinhar")
    else:
        return True
    return upstream.is_file() and output.stat().st_mtime_ns >= upstream.stat().st_mtime_ns
```
Keep `validate_stage_output` as a separate content check; a stage is skippable only when both validation and freshness checks pass.

- [ ] **Step 5: Run worker tests and commit**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -q`
Expected: PASS; recorded stage order is exactly transcrever → diarizar → fundir → mapear_microfone → alinhar → notas.

Run:
```bash
git add scripts/processamento.py scripts/test_processamento.py
git commit -m "feat: integrar mapa do microfone ao worker"
```

## Task 6: Process the approved historical event and verify end-to-end output

**Files:**
- Test/verify: `99_material/2026_11_18_13_16_raflton_checkpoint/`
- No source files beyond the earlier tasks.

- [ ] **Step 1: Verify required artifacts exist without modifying raw audio**

Confirm both `audio/bruto/2026_11_18_13_16_raflton_checkpoint_mic.pcm` and `_tab.pcm`, the existing transcribed JSON, and fused diarization JSON exist. Record file sizes and hashes for both raw PCM files before processing.

- [ ] **Step 2: Run the mapper against existing artifacts**

Run: `.venv/bin/python scripts/mapear_microfone.py 2026_11_18_13_16_raflton_checkpoint`
Expected: a valid map JSON with either a high-confidence matched speaker or explicit `unknown`; no Whisper invocation.

- [ ] **Step 3: Apply the map and regenerate derived text outputs**

Run:
```bash
.venv/bin/python scripts/03_alinhar.py 2026_11_18_13_16_raflton_checkpoint
.venv/bin/python scripts/04_notas.py 2026_11_18_13_16_raflton_checkpoint
```
Expected: transcript and notes show `Felipe Armel (SPEAKER_XX)` only for a successful match; otherwise generic labels remain. No second Felipe entry is added to the participant list.

- [ ] **Step 4: Verify raw audio preservation and run the complete test suites**

Recompute the two PCM hashes and confirm they match their pre-run values.

Run:
```bash
.venv/bin/python -m pytest scripts/ server/ native_host/ -v
node --test extension/*.test.js
```
Expected: both commands exit 0; inspect the final transcript, map, and notes for the event.

- [ ] **Step 5: Commit any test-only adjustments**

Only if source/test adjustments were needed:
```bash
git add scripts/test_fundir.py scripts/test_mapear_microfone.py scripts/test_common.py scripts/test_alinhar.py scripts/test_notas.py scripts/test_processamento.py server/test_audio_store.py
git commit -m "test: validar atribuicao do speaker do microfone"
```

## Self-review against the approved design

- Mic diarization, embedding comparison, confidence threshold, margin, map artifact, and fail-safe `unknown` are covered by Tasks 1–3.
- Preservation of original speaker IDs and participant de-duplication are covered by Task 4.
- Durable worker ordering, validation, resume, and downstream regeneration are covered by Task 5.
- Historical-event reprocessing without Whisper and raw-file preservation are covered by Task 6.
- No model names are inferred from transcript semantics, and no raw audio or `.env` changes are planned.
