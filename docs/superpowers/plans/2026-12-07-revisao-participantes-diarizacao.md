# Revisão de participantes e diarização Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Coletar os participantes por evento, resolver rótulos de falantes com evidência e uma confirmação em lote antes de gerar transcrição final e notas.

**Architecture:** Persistir o roster e as decisões no job local durável. Depois de diarizar e preparar trechos curtos de revisão, pausar em `awaiting_speaker_review`; ao receber um mapa confirmado, retomar alinhamento e notas. Não forçar a quantidade de clusters a ser igual à lista de participantes, e manter vozes incidentais/ambíguas sem nomes.

**Tech Stack:** Python 3.9, pytest, PyTorch/torchaudio, JSON local, LaunchAgent/launchctl.

## Global Constraints

- Tornar obrigatória a lista de nomes dos participantes para cada novo job.
- Usar a lista como referência de identidade, sem obrigar a diarização a produzir exatamente esse número de clusters.
- Manter vozes incidentais, de vídeo ou de fundo separadas dos participantes, sem atribuí-las a nomes por ordem ou por suposição.
- Gerar notas com nomes apenas depois da confirmação do usuário.
- Não persistir perfis ou amostras permanentes de voz entre eventos.
- Se o usuário não responder, o job permanece pausado em `awaiting_speaker_review`; nenhuma nota é gerada com nomes inferidos sem confirmação.
- Os trechos de revisão ficam apenas no diretório temporário local do evento e seguem a política de retenção/limpeza de materiais existente.
- Preservar as configurações de LLM e todas as alterações não relacionadas do usuário em `config.yaml`.

---

## File Structure

- `scripts/processamento.py` — roster por evento, estágio de revisão, estado pausado, persistência e retomada do job.
- `scripts/07_processar.py` — argumentos para roster, status de revisão e confirmação antes de retomar.
- `scripts/common.py` — caminhos do manifesto e dos trechos locais de revisão.
- `scripts/revisao_falantes.py` — montagem do pacote de candidatos, trechos de áudio e validação das decisões do usuário.
- `scripts/05_revisar_falantes.py` — entry point do estágio que gera o pacote de revisão.
- `scripts/alinhar.py` e `scripts/03_alinhar.py` — aplicar somente identidades confirmadas, sem alterar os rótulos crus de diarização.
- `scripts/notas.py` — assegurar que participantes confirmados apareçam como pessoas e vozes incidentais não sejam listadas como participantes reais.
- `scripts/test_processamento.py`, `scripts/test_revisao_falantes.py`, `scripts/test_alinhar.py`, `scripts/test_notas.py` — testes unitários e de integração do fluxo.
- `.opencode/skills/processar-gravacao/SKILL.md` — instruções canônicas para coletar nomes, apresentar revisão, aguardar confirmação e retomar o job.

## Interfaces Persistidas

### Roster por evento

O job passa a receber um mapa explícito:

```python
participants_by_event: dict[str, list[str]]
```

O JSON do job persiste o mesmo campo. Para evento único, a CLI aceita `--participante NOME` repetido. Para `--pendentes`, `--participantes-json` recebe um objeto JSON que mapeia cada evento selecionado à sua lista de nomes.

### Manifesto de revisão

`audio_paths(event)["speaker_review_json"]` aponta para `transcricoes/_tmp/<event>_revisao_falantes.json`. O manifesto tem:

```json
{
  "status": "awaiting_confirmation",
  "participants": ["Nome A", "Nome B"],
  "speakers": [
    {
      "speaker": "SPEAKER_00",
      "duration_s": 42.1,
      "clip": "transcricoes/_tmp/revisao_falantes/SPEAKER_00.wav",
      "suggested_name": null,
      "suggested_merges": [],
      "reason": "identidade_nao_confirmada"
    }
  ],
  "confirmed_map": null
}
```

`confirmed_map` contém todos os rótulos vistos no JSON de diarização final, com uma destas classificações:

```json
{
  "SPEAKER_00": {"kind": "participant", "name": "Nome A"},
  "SPEAKER_01": {"kind": "incidental", "name": null},
  "SPEAKER_02": {"kind": "unknown", "name": null}
}
```

Nomes devem pertencer ao roster. Rótulos diferentes podem apontar para a mesma pessoa, mas identidades não confirmadas não recebem nomes automaticamente.

## Task 1: Validar e persistir roster por evento

**Files:**
- Modify: `scripts/processamento.py`
- Modify: `scripts/07_processar.py`
- Modify: `.opencode/skills/processar-gravacao/SKILL.md`
- Test: `scripts/test_processamento.py`

**Interfaces:**
- Add `validate_participants(participants: list[str]) -> list[str]`.
- Change `create_job` to receive `participants_by_event: dict[str, list[str]]` and reject events missing a non-empty roster.
- The job JSON stores `participants_by_event` and each `events_state[event]` retains that event's roster.
- `start --evento EVENTO --participante NOME [--participante NOME...]` handles one event.
- `start --pendentes --participantes-json JSON` requires a JSON object covering every pending event exactly.
- `resume --evento EVENTO` without a resumable job follows the same roster requirement as `start --evento`.

- [x] **Step 1: Add failing tests for roster validation**

Add tests in `scripts/test_processamento.py`:

```python
def test_create_job_persists_participants_per_event(tmp_path):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)

    job = create_job(
        tmp_path,
        [event],
        participants_by_event={event: ["Ana", "Bruno"]},
    )

    assert job["participants_by_event"] == {event: ["Ana", "Bruno"]}
    assert job["events_state"][event]["participants"] == ["Ana", "Bruno"]


@pytest.mark.parametrize(
    "participants",
    [[], [""], [" Ana", "Ana"], ["Ana", 3]],
)
def test_create_job_rejeita_roster_vazio_ou_invalido(tmp_path, participants):
    event = "2026_12_07_reuniao"
    project_with_event(tmp_path, event)

    with pytest.raises(ValueError):
        create_job(
            tmp_path,
            [event],
            participants_by_event={event: participants},
        )
```

Update existing `create_job(...)` calls in `scripts/test_processamento.py` to pass fixture rosters so the test suite represents the new required contract.

- [x] **Step 2: Run the targeted tests and verify RED**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py::test_create_job_persists_participants_per_event scripts/test_processamento.py::test_create_job_rejeita_roster_vazio_ou_invalido -q`

Expected: FAIL because the current job schema has no participant roster.

- [x] **Step 3: Implement roster validation and job snapshot**

Implement:

```python
def validate_participants(participants: list[str]) -> list[str]:
    if not isinstance(participants, list) or not participants:
        raise ValueError("informe pelo menos um participante")
    normalized = []
    for participant in participants:
        if not isinstance(participant, str) or not participant.strip():
            raise ValueError("nome de participante inválido")
        name = participant.strip()
        if name in normalized:
            raise ValueError("a lista de participantes contém duplicatas")
        normalized.append(name)
    return normalized
```

Change `create_job` to require `participants_by_event`, verify its keys exactly match the selected event names, validate each roster, and persist a copy both at job level and in each event state. Do not infer participants from existing notes or recordings.

- [x] **Step 4: Add CLI roster tests**

Add tests proving that single-event `start` accepts repeated `--participante` arguments, rejects no roster before creating a job, and pending-batch start rejects a missing or incomplete `--participantes-json` mapping.

- [x] **Step 5: Implement CLI and operational instructions**

Add `--participante` (`action="append"`) and `--participantes-json` to the start parser. Parse batch JSON with `json.loads`, validate that every selected event has exactly one roster, and pass `participants_by_event` into `_submit`/`create_job`. Apply the same roster arguments when `resume --evento` must create a new job. Update the canonical processing skill with the exact required prompts and invocation patterns. Keep model override behavior unchanged.

- [x] **Step 6: Run focused tests**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -q`

Expected: PASS.

- [x] **Step 7: Commit**

```bash
git add scripts/processamento.py scripts/07_processar.py scripts/test_processamento.py .opencode/skills/processar-gravacao/SKILL.md
git commit -m "feat: exigir roster de participantes por evento"
```

## Task 2: Build a local speaker-review package

**Files:**
- Modify: `scripts/common.py`
- Modify: `scripts/fundir.py`
- Create: `scripts/revisao_falantes.py`
- Create: `scripts/05_revisar_falantes.py`
- Create: `scripts/test_revisao_falantes.py`

**Interfaces:**
- `montar_revisao_falantes(event: str, participants: list[str], diarizacao: list, fusao: dict, wav_path: Path, output_dir: Path) -> dict` writes one local WAV excerpt per final speaker and returns a manifest with `status="awaiting_confirmation"`.
- `validar_mapa_confirmado(confirmed_map: dict, speaker_ids: set[str], participants: list[str]) -> dict` rejects unknown speaker IDs, names outside roster, invalid classifications, or missing speaker IDs.
- `audio_paths(event)` adds `speaker_review_json` and `speaker_review_dir`.
- Candidate duplicate labels are ranked using evidence from multiple usable segments; uncertain candidates are shown for confirmation, never silently merged.

- [x] **Step 1: Add failing tests for manifest and speaker clip extraction**

Create `scripts/test_revisao_falantes.py` with a synthetic short WAV and diarization fixture. Assert that the generated manifest includes one entry for each final speaker, clip files are non-empty and local under the event's `_tmp/revisao_falantes/` directory, the roster is preserved, and candidate pairs are ranked with their evidence count. Add a test that an invalid confirmed map is rejected.

- [x] **Step 2: Run the tests and verify RED**

Run: `.venv/bin/python -m pytest scripts/test_revisao_falantes.py -q`

Expected: FAIL because the review module and paths do not exist.

- [x] **Step 3: Implement package generation and safe map validation**

Add `speaker_review_json` and `speaker_review_dir` in `scripts/common.py`. In `scripts/fundir.py`, retain per-segment embeddings long enough to calculate a robust pair score from multiple usable segment comparisons; include the score and evidence count with each candidate in the audit. In `scripts/revisao_falantes.py`, select a representative segment per speaker by duration/usable audio, extract a short excerpt with the existing `torchaudio` dependency, and persist speaker IDs, duration, clip path, candidate merge evidence from `fusao_json`, and a suggested name only where existing evidence supports it. If no usable audio exists, emit `reason="sem_trecho_representativo"` and do not assign a name.

Require every final speaker ID in a confirmation map. Accept only `kind="participant"` with a name in the roster, `kind="incidental"` with null name, or `kind="unknown"` with null name. A single participant name may be assigned to multiple speaker IDs. Do not save embeddings or clips outside this event's temporary directory.

- [x] **Step 4: Add the review-stage entry point**

Create `scripts/05_revisar_falantes.py` to load the event roster from the job snapshot, read the fused diarization and fusion audit, call `montar_revisao_falantes`, and write `speaker_review_json`. The entry point accepts one event name and a participants JSON argument passed by the worker.

- [x] **Step 5: Run focused review-package tests**

Run: `.venv/bin/python -m pytest scripts/test_revisao_falantes.py -q`

Expected: PASS.

- [x] **Step 6: Commit**

```bash
git add scripts/common.py scripts/fundir.py scripts/test_fundir.py scripts/revisao_falantes.py scripts/05_revisar_falantes.py scripts/test_revisao_falantes.py
git commit -m "feat: gerar pacote local de revisao de falantes"
```

## Task 3: Pause and resume durable jobs for speaker confirmation

**Files:**
- Modify: `scripts/processamento.py`
- Modify: `scripts/07_processar.py`
- Modify: `scripts/test_processamento.py`

**Interfaces:**
- Add stage `"revisar_falantes"` between `"mapear"` and `"alinhar"`.
- The job/event status `awaiting_speaker_review` means review package exists, but no identity map is confirmed and alignment/notes have not run.
- Add `resume --job-id ID --speaker-map-json JSON` to persist and validate a confirmation map before relaunch.
- A resume without a confirmation map while awaiting review returns a clear error and keeps the job paused.
- Add `confirm_speaker_review(project_root: Path, job_id: str, event: str, speaker_map: dict) -> dict` to validate and atomically persist the confirmed mapping before worker relaunch.

- [x] **Step 1: Add failing tests for pausing before alignment/notes**

Create a job with fixture stage outputs and a roster. Use a fake runner that creates a review manifest with `status="awaiting_confirmation"`. Assert that `run_job` returns `awaiting_speaker_review`, persists the review path/status, and never calls `03_alinhar.py` or `04_notas.py`.

- [x] **Step 2: Run the tests and verify RED**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py::test_run_job_pauses_for_speaker_review -q`

Expected: FAIL because the current runner continues directly from `mapear` to `alinhar`.

- [x] **Step 3: Add the review stage and waiting state**

Add `"revisar_falantes"` to `STAGES`, `stage_output_path`, `_stage_scripts`, and `validate_stage_output`. When the review manifest is awaiting confirmation, persist `state["status"]="awaiting_speaker_review"` and `state["current_stage"]="revisar_falantes"`, set the job status to `awaiting_speaker_review`, release the event lock, and return before alignment or notes. Treat this status as an active event reservation in `_launch_job_locked` so a second job cannot process the same event while the first awaits confirmation.

- [x] **Step 4: Add failing tests for confirmation and resume**

Add a test that constructs a paused job with valid outputs through `revisar_falantes`, calls `confirm_speaker_review`, and asserts the manifest becomes confirmed, the map is persisted, and only `alinhar` and `notas` execute after resume. Add another test proving a missing map does not start the worker or advance the job. Use this exact fixture mapping:

```json
{
  "SPEAKER_00": {"kind": "participant", "name": "Ana"},
  "SPEAKER_01": {"kind": "incidental", "name": null}
}
```

- [x] **Step 5: Implement resume confirmation**

Add `--speaker-map-json` and `--evento` to the resume parser. Parse JSON, select the event awaiting review, validate the map against its roster and all speaker IDs in the review manifest, persist it atomically with `status="confirmed"`, set the job/event back to queued, and launch the same job. Keep the `model_override` and participant snapshot unchanged. Re-running an already confirmed job must not recreate clips or rerun valid transcription/diarization stages. Treat `awaiting_speaker_review` as a normal nonterminal result in `scripts/07_processar.py run`, so launchd does not report it as a failed worker. Remove only this event's temporary preview clips after successful confirmation and notes generation.

- [x] **Step 6: Test interruption and status reporting**

Add tests for a worker restart while awaiting review, status output showing the review artifact path, and a resumed job continuing after confirmation without repeating valid earlier stage scripts.

- [x] **Step 7: Run focused orchestration tests**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -q`

Expected: PASS.

- [x] **Step 8: Commit**

```bash
git add scripts/processamento.py scripts/07_processar.py scripts/test_processamento.py
git commit -m "feat: pausar job para confirmar falantes"
```

## Task 4: Apply confirmed identities and update the chat workflow

**Files:**
- Modify: `scripts/alinhar.py`
- Modify: `scripts/03_alinhar.py`
- Modify: `scripts/notas.py`
- Modify: `scripts/test_alinhar.py`
- Modify: `scripts/test_notas.py`
- Modify: `.opencode/skills/processar-gravacao/SKILL.md`
- Test: `scripts/test_processamento.py`

**Interfaces:**
- Extend `rotulo_exibicao` to accept a confirmed speaker map while preserving the existing microphone-map behavior.
- Confirmed participant labels render as `Name (SPEAKER_XX)`.
- Incidental/unknown labels remain explicit and never appear as participant names.
- The canonical skill handles roster collection, the `awaiting_speaker_review` state, batch presentation of clip paths/candidates, confirmation JSON, and job resume.

- [x] **Step 1: Add failing tests for identity rendering**

Add tests proving a confirmed participant maps to the chosen name, two IDs assigned to the same participant render the same name, incidental voices remain visibly incidental, and an unconfirmed ID remains `SPEAKER_XX` rather than receiving a roster name. Also prove a microphone match may appear as a suggestion but cannot bypass user confirmation.

- [x] **Step 2: Run the tests and verify RED**

Run: `.venv/bin/python -m pytest scripts/test_alinhar.py scripts/test_notas.py -q`

Expected: new identity-map tests fail while existing transcript behavior remains unchanged.

- [x] **Step 3: Implement confirmed identity labels**

Update `rotulo_exibicao` and `scripts/03_alinhar.py` to read `confirmed_map` from the review manifest and apply only confirmed entries. Preserve `ler_mapa_voz` behavior, but do not use it to bypass user confirmation. Update participant-section generation so only `kind="participant"` names appear as participants; `incidental` speakers may remain labeled in the transcript but are excluded from the participant roster in notes.

- [x] **Step 4: Ensure note generation is gated on confirmation**

Add an integration assertion that the notes stage cannot run while the manifest status is `awaiting_confirmation`, and that after confirmation notes include only confirmed participant names, not incidental/unknown labels. Participants absent from the diarization are not invented as transcript speakers.

- [x] **Step 5: Update the canonical operational skill**

Update `.opencode/skills/processar-gravacao/SKILL.md` to:

1. Ask for participant names before starting an event job.
2. For `awaiting_speaker_review`, inspect the review manifest and present candidate speaker IDs, local clip links/paths, evidence-ranked duplicate suggestions, and possible names in one batch.
3. Ask the user to map each candidate to a roster name, merge duplicate IDs under one name, or mark it incidental/unknown.
4. Resume with `--speaker-map-json` and do not report notes as complete before the job reaches `completed`.
5. If the microphone map matches a voice, present it as a suggestion only; wait for confirmation.
6. Never infer names solely from roster order; never expose or use audio outside the local event workspace.

- [x] **Step 6: Verify the complete job flow**

Run: `.venv/bin/python -m pytest scripts/test_revisao_falantes.py scripts/test_processamento.py scripts/test_alinhar.py scripts/test_notas.py -q`

Expected: PASS, including no-notes-before-confirmation and incidental-voice exclusion.

- [ ] **Step 7: Run the full documented project checks**

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Expected: all tests PASS, with only explicitly skipped tests skipped.

**Execution result:** 168 passed, 1 skipped, 1 pre-existing failure:
`scripts/test_mapear_microfone.py::test_mapear_evento_erro_do_ffmpeg_degrada_sem_levantar`
(expects `erro:CalledProcessError`, receives `erro:RuntimeError`). The same
failure was reproduced in the baseline before feature changes; left unchanged
as outside this feature's scope, with user approval to proceed.

Additional final checks: focused speaker-review/processing/notes/cleanup suite
→ 138 passed, 1 skipped; Node extension suite → 14 passed; explicit launchd
one-shot integration → 1 passed.

Run: `node --test extension/*.test.js`

Expected: all extension tests PASS.

- [x] **Step 8: Commit**

```bash
git add scripts/alinhar.py scripts/03_alinhar.py scripts/notas.py scripts/test_alinhar.py scripts/test_notas.py .opencode/skills/processar-gravacao/SKILL.md
git commit -m "feat: revisar falantes antes das notas"
```
