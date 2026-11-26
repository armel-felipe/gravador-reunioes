# Mapear microfone e absorver fragmentos — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fazer transcrição e notas mostrarem `Felipe Armel (SPEAKER_XX)` para a voz do canal do microfone e absorver clusters curtos no speaker mais parecido, sem empilhar participantes.

**Architecture:** A diarização passa a ser seguida de uma etapa `mapear`, que diariza o PCM do microfone, extrai embeddings de voz com pyannote e compara por cosine com a diarização mixada, gravando um mapa JSON auditável. A fusão passa a absorver fragmentos abaixo de 60 s antes de renumerar; o alinhador e as notas consomem o mapa, preservando o ID original.

**Tech Stack:** Python 3.9, pytest, pyannote.audio, PyTorch/torchaudio, NumPy, ffmpeg/ffprobe, YAML, worker `launchctl`.

## Global Constraints

- Nunca ler, expor, editar ou versionar `.env`; o token segue lido por `carregar_token()`.
- Não alterar nem apagar `audio/*.wav` e `audio/bruto/*.pcm`.
- Não executar Whisper de novo neste trabalho; reutilizar transcrição e diarização existentes.
- Não atribuir Felipe apenas pela existência de `*_mic.pcm`; evidência insuficiente = `unknown`.
- Em `unknown`, manter `SPEAKER_XX` e não inferir identidade.
- Preservar o ID original na apresentação `Felipe Armel (SPEAKER_XX)`.
- Rodar testes da raiz: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v` e `node --test extension/*.test.js`.
- Config central em `config.yaml`; nunca fixar limiares no código.

---

## Estrutura de arquivos

- `scripts/fundir.py` — embeddings reutilizáveis, absorção de fragmentos, sidecar de decisões.
- `scripts/mapear_microfone.py` (novo) — decisão pura + etapa de evento (PCM→WAV, diarização do mic, mapa JSON).
- `scripts/alinhar.py` — `rotulo_exibicao`.
- `scripts/03_alinhar.py` — aplica o mapa ao texto.
- `scripts/notas.py` — participantes derivados da transcrição mapeada, sem linha fixa.
- `scripts/common.py` — caminhos novos e leitura do mapa.
- `scripts/processamento.py` — etapa `mapear`, validação e invalidação.
- `scripts/test_fundir.py`, `scripts/test_mapear_microfone.py` (novo), `scripts/test_alinhar.py`, `scripts/test_notas.py`, `scripts/test_processamento.py` — testes.
- `config.yaml` — `diarizacao.absorver_fragmentos_segundos`, bloco `mapeamento_mic`.

---

### Task 1: Extrair embeddings de voz reutilizáveis

**Files:**
- Modify: `scripts/fundir.py:96-140`
- Test: `scripts/test_fundir.py`

**Interfaces:**
- Consumes: `torch`, `numpy`, `XVectorSincNet` já importados em `fundir.py`.
- Produces:
  - `carregar_modelo_embedding(token: str) -> modelo` (modelo pyannote em `eval()`).
  - `extrair_embeddings_por_speaker(waveform, sample_rate, diarizacao, modelo) -> dict[str, np.ndarray]`.

- [ ] **Step 1: Escrever o teste que falha**

Adicionar ao fim de `scripts/test_fundir.py`:

```python
def test_extrair_embeddings_por_speaker_normaliza_e_ignora_segmentos_curtos():
    import torch

    from fundir import extrair_embeddings_por_speaker

    diarizacao = [
        {"start": 0.0, "end": 1.0, "speaker": "SPEAKER_00"},
        {"start": 2.0, "end": 3.0, "speaker": "SPEAKER_00"},
        {"start": 4.0, "end": 4.2, "speaker": "SPEAKER_01"},
        {"start": 5.0, "end": 6.5, "speaker": "SPEAKER_02"},
    ]

    class ModeloFalso:
        def __call__(self, trecho):
            return torch.tensor([[1.0, float(trecho.shape[-1])]])

    waveform = torch.zeros(1, 16000 * 8)
    embeddings = extrair_embeddings_por_speaker(waveform, 16000, diarizacao, ModeloFalso())

    assert set(embeddings) == {"SPEAKER_00", "SPEAKER_02"}
    for vetor in embeddings.values():
        assert abs(float(np.linalg.norm(vetor)) - 1.0) < 1e-6
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`
Expected: FAIL com `ImportError: cannot import name 'extrair_embeddings_por_speaker'`.

- [ ] **Step 3: Extrair o helper sem mudar comportamento**

Em `scripts/fundir.py`, antes de `fundir_por_embedding`, adicionar:

```python
MODELO_EMBEDDING = "pyannote/wespeaker-voxceleb-resnet34-LM"


def carregar_modelo_embedding(token: str):
    """Carrega o modelo de embeddings de voz usado na fusão e no mapa do microfone."""
    modelo = XVectorSincNet.from_pretrained(MODELO_EMBEDDING, use_auth_token=token)
    modelo.eval()
    return modelo


def extrair_embeddings_por_speaker(waveform, sample_rate: int, diarizacao: list, modelo) -> dict:
    """Embedding médio normalizado por speaker (até 20 segmentos mais longos, >= 0.5s)."""
    por_speaker = {}
    for s in diarizacao:
        por_speaker.setdefault(s["speaker"], []).append(s)

    embeddings = {}
    with torch.no_grad():
        for speaker, segs in por_speaker.items():
            segs_ordenados = sorted(segs, key=lambda s: s["end"] - s["start"], reverse=True)[:20]
            embs = []
            for s in segs_ordenados:
                if s["end"] - s["start"] < 0.5:
                    continue
                try:
                    inicio = int(s["start"] * sample_rate)
                    fim = int(s["end"] * sample_rate)
                    trecho = waveform[:, inicio:fim].unsqueeze(0)
                    if trecho.shape[-1] < sample_rate // 2:
                        continue
                    emb = modelo(trecho)
                    embs.append(emb.squeeze(0).cpu().numpy())
                except Exception:
                    continue
            if embs:
                vetor = np.mean(embs, axis=0)
                embeddings[speaker] = vetor / np.linalg.norm(vetor)
    return embeddings
```

Substituir o corpo de `fundir_por_embedding` para usar os helpers:

```python
def fundir_por_embedding(wav_path: str, diarizacao: list, token: str, limiar: float = 0.85) -> list:
    """Funde speakers com similaridade de voz >= limiar. Retorna a diarização fundida."""
    if len({s["speaker"] for s in diarizacao}) <= 1:
        return diarizacao

    waveform, sample_rate = torchaudio.load(wav_path)
    modelo = carregar_modelo_embedding(token)
    por_speaker = {}
    for s in diarizacao:
        por_speaker.setdefault(s["speaker"], []).append(s)
    embeddings = extrair_embeddings_por_speaker(waveform, sample_rate, diarizacao, modelo)

    if len(embeddings) <= 1:
        return diarizacao

    fundidos = fundir_por_similaridade(embeddings, por_speaker, limiar)
    return re_rotular(diarizacao, fundidos)
```

- [ ] **Step 4: Rodar e ver passar**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`
Expected: PASS (novo teste + os 2 existentes).

- [ ] **Step 5: Commit**

```bash
git add scripts/fundir.py scripts/test_fundir.py
git commit -m "refactor: extrair embeddings de voz por speaker"
```

---

### Task 2: Absorver fragmentos e registrar decisões

**Files:**
- Modify: `scripts/fundir.py` (nova função + `fundir_por_embedding` + `main`)
- Modify: `scripts/common.py` (`fragmentos_json` em `audio_paths`)
- Modify: `config.yaml` (`diarizacao.absorver_fragmentos_segundos`)
- Test: `scripts/test_fundir.py`

**Interfaces:**
- Consumes: `embeddings` de `extrair_embeddings_por_speaker`.
- Produces:
  - `absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0) -> tuple[dict, list]` — `(fundidos, decisoes)`.
  - `fundir_por_embedding(wav_path, diarizacao, token, limiar=0.85, limite_fragmento_s=60.0) -> tuple[list, list]`.
  - Chave `fragmentos_json` em `audio_paths`.

- [ ] **Step 1: Escrever os testes que falham**

Adicionar a `scripts/test_fundir.py`:

```python
def test_absorver_fragmentos_junta_no_speaker_mais_similar():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 30.0, "speaker": "SPEAKER_00"},
        {"start": 30.0, "end": 55.0, "speaker": "SPEAKER_01"},
        {"start": 60.0, "end": 65.0, "speaker": "SPEAKER_02"},
    ]
    embeddings = {
        "SPEAKER_00": _vetor("x"),
        "SPEAKER_01": _vetor("y"),
        "SPEAKER_02": np.array([0.9, 0.4358898943540674]) / np.linalg.norm([0.9, 0.4358898943540674]),
    }
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}

    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0)

    assert fundidos["SPEAKER_02"] == "SPEAKER_00"
    assert decisoes == [
        {
            "fragmento": "SPEAKER_02",
            "absorvido_em": "SPEAKER_00",
            "similaridade": 0.9,
            "duracao_s": 5.0,
        }
    ]


def test_absorver_fragmentos_nao_mexe_em_speaker_longo():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 90.0, "speaker": "SPEAKER_00"},
        {"start": 90.0, "end": 300.0, "speaker": "SPEAKER_01"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x"), "SPEAKER_01": _vetor("y")}
    por_speaker = {sp: [s for s in diarizacao if s["speaker"] == sp] for sp in embeddings}

    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0)

    assert fundidos == {"SPEAKER_00": "SPEAKER_00", "SPEAKER_01": "SPEAKER_01"}
    assert decisoes == []


def test_absorver_fragmentos_mantem_fragmento_sem_embedding():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 120.0, "speaker": "SPEAKER_00"},
        {"start": 120.0, "end": 122.0, "speaker": "SPEAKER_03"},
    ]
    embeddings = {"SPEAKER_00": _vetor("x")}
    por_speaker = {
        "SPEAKER_00": [diarizacao[0]],
        "SPEAKER_03": [diarizacao[1]],
    }

    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_segundos=60.0)

    assert fundidos["SPEAKER_03"] == "SPEAKER_03"
    assert decisoes == []
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`
Expected: FAIL com `ImportError: cannot import name 'absorver_fragmentos'`.

- [ ] **Step 3: Implementar a absorção**

Em `scripts/fundir.py`, depois de `re_rotular`:

```python
def absorver_fragmentos(embeddings: dict, por_speaker: dict, limite_segundos: float = 60.0) -> tuple:
    """Absorve clusters curtos no speaker de maior similaridade de voz.

    Decisão do projeto: sem limiar absoluto — o mais parecido vence. O objetivo é
    não tratar ruído, cross-talk ou respiração como participante novo.
    """
    fundidos = {sp: sp for sp in por_speaker}
    duracao = {
        sp: sum(s["end"] - s["start"] for s in segs)
        for sp, segs in por_speaker.items()
    }

    def rotulo_de(sp):
        return fundidos[sp]

    decisoes = []
    fragmentos = sorted(
        (sp for sp in embeddings if duracao.get(sp, 0.0) < limite_segundos),
        key=lambda sp: (duracao.get(sp, 0.0), sp),
    )
    for fragmento in fragmentos:
        rotulo_fragmento = rotulo_de(fragmento)
        vivos = {}
        for sp, rotulo in fundidos.items():
            vivos.setdefault(rotulo, 0.0)
            vivos[rotulo] += duracao.get(sp, 0.0)
        destinos = [rotulo for rotulo in vivos if rotulo != rotulo_fragmento]
        pontuacoes = {
            rotulo: float(np.dot(embeddings[fragmento], embeddings[rotulo]))
            for rotulo in destinos
            if rotulo in embeddings
        }
        if not pontuacoes:
            continue
        alvo = max(pontuacoes, key=lambda rotulo: pontuacoes[rotulo])
        for sp, rotulo in fundidos.items():
            if rotulo == rotulo_fragmento:
                fundidos[sp] = alvo
        decisoes.append({
            "fragmento": fragmento,
            "absorvido_em": alvo,
            "similaridade": round(pontuacoes[alvo], 4),
            "duracao_s": round(duracao.get(fragmento, 0.0), 2),
        })
    return fundidos, decisoes
```

Alterar `fundir_por_embedding` para absorver e devolver as decisões:

```python
def fundir_por_embedding(
    wav_path: str,
    diarizacao: list,
    token: str,
    limiar: float = 0.85,
    limite_fragmento_s: float = 60.0,
) -> tuple:
    """Funde por similaridade e absorve fragmentos. Retorna (diarização, decisões)."""
    if len({s["speaker"] for s in diarizacao}) <= 1:
        return diarizacao, []

    waveform, sample_rate = torchaudio.load(wav_path)
    modelo = carregar_modelo_embedding(token)
    por_speaker = {}
    for s in diarizacao:
        por_speaker.setdefault(s["speaker"], []).append(s)
    embeddings = extrair_embeddings_por_speaker(waveform, sample_rate, diarizacao, modelo)

    if len(embeddings) <= 1:
        return diarizacao, []

    fundidos = fundir_por_similaridade(embeddings, por_speaker, limiar)
    fundidos, decisoes = absorver_fragmentos(embeddings, por_speaker, limite_fragmento_s)
    return re_rotular(diarizacao, fundidos), decisoes
```

Em `main()`:

```python
def main(nome_base: str):
    cfg = load_config()
    paths = audio_paths(nome_base)
    token = carregar_token()
    with open(paths["diarizacao_json"], encoding="utf-8") as f:
        diarizacao = json.load(f)
    limiar = cfg.get("diarizacao", {}).get("limiar_fusao", 0.85)
    limite = cfg.get("diarizacao", {}).get("absorver_fragmentos_segundos", 60)
    antes = len({s["speaker"] for s in diarizacao})
    fundida, decisoes = fundir_por_embedding(
        str(paths["wav"]), diarizacao, token, limiar=limiar, limite_fragmento_s=limite
    )
    depois = len({s["speaker"] for s in fundida})
    with open(paths["diarizacao_fundida_json"], "w", encoding="utf-8") as f:
        json.dump(fundida, f, ensure_ascii=False, indent=2)
    with open(paths["fragmentos_json"], "w", encoding="utf-8") as f:
        json.dump(decisoes, f, ensure_ascii=False, indent=2)
    print(
        f"Fusão: {antes} → {depois} speakers (limiar {limiar}, "
        f"fragmentos {len(decisoes)}) → {paths['diarizacao_fundida_json']}"
    )
```

- [ ] **Step 4: Adicionar caminho e configuração**

Em `scripts/common.py`, no dicionário de `audio_paths`, adicionar:

```python
        "mic_pcm": audio / "bruto" / f"{nome_base}_mic.pcm",
        "tab_pcm": audio / "bruto" / f"{nome_base}_tab.pcm",
        "mapa_voz_json": tmp / f"{nome_base}_mapa_voz.json",
        "fragmentos_json": tmp / f"{nome_base}_fragmentos.json",
```

Em `config.yaml`, no bloco `diarizacao`, depois de `limiar_fusao`:

```yaml
  absorver_fragmentos_segundos: 60   # clusters de fala abaixo disso são absorvidos
```

- [ ] **Step 5: Rodar e ver passar**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py scripts/test_processamento.py -q`
Expected: PASS (3 testes novos; worker ainda sem `mapear`).

- [ ] **Step 6: Commit**

```bash
git add scripts/fundir.py scripts/common.py config.yaml scripts/test_fundir.py
git commit -m "feat: absorver fragmentos de fala no speaker mais similar"
```

---

### Task 3: Etapa de mapa do microfone

**Files:**
- Create: `scripts/mapear_microfone.py`
- Modify: `scripts/common.py` (`ler_mapa_voz`)
- Modify: `config.yaml` (bloco `mapeamento_mic`)
- Test: `scripts/test_mapear_microfone.py`

**Interfaces:**
- Consumes: `carregar_token`, `carregar_modelo_embedding`, `extrair_embeddings_por_speaker` de `fundir.py`; `audio_paths`, `load_config` de `common.py`.
- Produces:
  - `decidir_mapeamento(embeddings_mix, embeddings_mic, duracao_mic, limiar=0.6, margem=0.1, dominancia_minima=0.7) -> dict`
  - `taxa_do_pcm(tamanho_bytes, duracao_s) -> int | None`
  - `mapear_evento(nome_base, cfg=None) -> dict`
  - `main(nome_base)` (CLI `python scripts/mapear_microfone.py <nome_base>`)
  - `common.ler_mapa_voz(caminho) -> dict | None`

- [ ] **Step 1: Escrever os testes que falham**

Criar `scripts/test_mapear_microfone.py`:

```python
"""Testes da decisão de mapeamento do microfone (função pura) e da taxa do PCM."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))

from mapear_microfone import decidir_mapeamento, taxa_do_pcm


def _v(angulo_graus):
    rad = np.deg2rad(angulo_graus)
    return np.array([np.cos(rad), np.sin(rad)])


def test_decidir_mapeamento_matched_com_evidencia_clara():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0), "SPEAKER_01": _v(90)},
        embeddings_mic={"SPEAKER_00": _v(3)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "matched"
    assert resultado["mix_speaker"] == "SPEAKER_00"
    assert resultado["mic_cluster"] == "SPEAKER_00"
    assert resultado["reason"] is None
    assert resultado["dominance"] == 1.0


def test_decidir_mapeamento_unknown_por_baixa_confianca():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(80), "SPEAKER_01": _v(90)},
        embeddings_mic={"SPEAKER_00": _v(0)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "baixa_confianca"


def test_decidir_mapeamento_unknown_por_empate():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0), "SPEAKER_01": _v(4)},
        embeddings_mic={"SPEAKER_00": _v(2)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.05,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "empate"


def test_decidir_mapeamento_unknown_quando_mic_tem_varias_vozes():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0)},
        embeddings_mic={"SPEAKER_00": _v(0), "SPEAKER_01": _v(90)},
        duracao_mic={"SPEAKER_00": 40.0, "SPEAKER_01": 60.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "vozes_multiplas_no_microfone"
    assert resultado["dominance"] == 0.6


def test_decidir_mapeamento_unknown_sem_fala_no_microfone():
    resultado = decidir_mapeamento({}, {}, {}, limiar=0.6, margem=0.1, dominancia_minima=0.7)

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "sem_fala_no_microfone"


def test_decidir_mapeamento_unknown_quando_speaker_dominante_do_mic_nao_tem_embedding():
    resultado = decidir_mapeamento(
        embeddings_mix={"SPEAKER_00": _v(0)},
        embeddings_mic={"SPEAKER_01": _v(0)},
        duracao_mic={"SPEAKER_00": 100.0},
        limiar=0.6,
        margem=0.1,
        dominancia_minima=0.7,
    )

    assert resultado["status"] == "unknown"
    assert resultado["reason"] == "speaker_sem_embedding"


def test_taxa_do_pcm_reconhece_taxas_comuns():
    duracao = 5288.948375
    assert taxa_do_pcm(int(duracao * 44100) * 2, duracao) == 44100
    assert taxa_do_pcm(int(duracao * 48000) * 2, duracao) == 48000
    assert taxa_do_pcm(12345, 0) is None
    assert taxa_do_pcm(int(duracao * 22050) * 2, duracao) is None


def test_ler_mapa_voz_aceita_somente_status_conhecido(tmp_path):
    from common import ler_mapa_voz

    valido = tmp_path / "mapa.json"
    valido.write_text('{"status": "matched"}', encoding="utf-8")
    invalido = tmp_path / "ruim.json"
    invalido.write_text('{"status": "talvez"}', encoding="utf-8")
    corrompido = tmp_path / "ruim.txt"
    corrompido.write_text("nao e json", encoding="utf-8")

    assert ler_mapa_voz(valido) == {"status": "matched"}
    assert ler_mapa_voz(invalido) is None
    assert ler_mapa_voz(corrompido) is None
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/bin/python -m pytest scripts/test_mapear_microfone.py -q`
Expected: FAIL com `ModuleNotFoundError: No module named 'mapear_microfone'`.

- [ ] **Step 3: Implementar a etapa**

Criar `scripts/mapear_microfone.py`:

```python
"""Atribui o canal do microfone a um speaker da diarização mixada.

Uso: python scripts/mapear_microfone.py <nome_base>
"""
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import numpy as np
import torch
import torchaudio

sys.path.insert(0, str(Path(__file__).parent))

from common import audio_paths, load_config
from fundir import carregar_modelo_embedding, carregar_token, extrair_embeddings_por_speaker

TAXAS_COMUNS = (16000, 44100, 48000)
TOLERANCIA_TAXA = 0.02


def _desconhecido(motivo: str) -> dict:
    return {
        "status": "unknown",
        "reason": motivo,
        "mix_speaker": None,
        "mic_cluster": None,
        "similarity": None,
        "margin": None,
        "dominance": None,
        "candidates": [],
        "created_at": None,
    }


def taxa_do_pcm(tamanho_bytes: int, duracao_s: float):
    """Deduz a taxa do PCM s16le mono a partir dos bytes e da duração do WAV."""
    if tamanho_bytes <= 0 or duracao_s <= 0:
        return None
    estimada = tamanho_bytes / 2 / duracao_s
    for taxa in TAXAS_COMUNS:
        if abs(estimada - taxa) / taxa <= TOLERANCIA_TAXA:
            return taxa
    return None


def decidir_mapeamento(
    embeddings_mix: dict,
    embeddings_mic: dict,
    duracao_mic: dict,
    limiar: float = 0.6,
    margem: float = 0.1,
    dominancia_minima: float = 0.7,
) -> dict:
    """Decide se o canal do microfone corresponde a um speaker do mix.

    Conservador por construção: qualquer dúvida resulta em `unknown`, e nesse
    caso nenhuma identidade é inferida.
    """
    resultado = _desconhecido("sem_fala_no_microfone")
    total = sum(duracao_mic.values()) if duracao_mic else 0.0
    if total <= 0 or not embeddings_mic:
        return resultado

    dominante = max(duracao_mic, key=lambda sp: duracao_mic[sp])
    dominio = duracao_mic[dominante] / total
    resultado["mic_cluster"] = dominante
    resultado["dominance"] = round(dominio, 4)

    if dominio < dominancia_minima:
        return {**resultado, "reason": "vozes_multiplas_no_microfone"}
    if dominante not in embeddings_mic:
        return {**resultado, "reason": "speaker_sem_embedding"}
    if not embeddings_mix:
        return {**resultado, "reason": "sem_embeddings_no_mix"}

    pontuacoes = sorted(
        (
            (speaker, float(np.dot(embeddings_mic[dominante], vetor)))
            for speaker, vetor in embeddings_mix.items()
        ),
        key=lambda item: -item[1],
    )
    melhor_speaker, melhor = pontuacoes[0]
    segundo = pontuacoes[1][1] if len(pontuacoes) > 1 else 0.0
    diferenca = melhor - segundo

    resultado["candidates"] = [
        {"mix_speaker": speaker, "similarity": round(valor, 4)}
        for speaker, valor in pontuacoes
    ]
    resultado["similarity"] = round(melhor, 4)
    resultado["margin"] = round(diferenca, 4)

    if melhor < limiar:
        return {**resultado, "reason": "baixa_confianca"}
    if diferenca < margem:
        return {**resultado, "reason": "empate"}
    return {**resultado, "status": "matched", "reason": None, "mix_speaker": melhor_speaker}


def _duracao_wav(caminho: Path) -> float:
    saida = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(caminho),
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return float(saida)


def _converter_pcm(pcm: Path, destino: Path, taxa: int) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "s16le", "-ar", str(taxa), "-ac", "1",
            "-i", str(pcm),
            "-c:a", "pcm_s16le",
            str(destino),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def _diarizar(caminho: Path, cfg: dict, token: str) -> list:
    from pyannote.audio import Pipeline

    pipeline = Pipeline.from_pretrained(cfg["diarizacao"]["model"], use_auth_token=token)
    dispositivo = cfg["diarizacao"].get("device", "auto")
    if dispositivo == "auto":
        device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")
    else:
        device = torch.device(dispositivo)
    pipeline.to(device)

    ajustes = {}
    if cfg["diarizacao"]["min_speakers"]:
        ajustes["min_speakers"] = cfg["diarizacao"]["min_speakers"]
    if cfg["diarizacao"]["max_speakers"]:
        ajustes["max_speakers"] = cfg["diarizacao"]["max_speakers"]

    return [
        {"start": round(turno.start, 2), "end": round(turno.end, 2), "speaker": rotulo}
        for turno, _, rotulo in pipeline(str(caminho), **ajustes).itertracks(yield_label=True)
    ]


def mapear_evento(nome_base: str, cfg: dict = None) -> dict:
    """Diariza o canal do microfone e decide a qual speaker do mix ele corresponde."""
    cfg = cfg or load_config()
    paths = audio_paths(nome_base)
    pcm = paths["mic_pcm"]
    if not pcm.is_file() or pcm.stat().st_size == 0:
        return _desconhecido("sem_microfone")

    try:
        duracao = _duracao_wav(paths["wav"])
        taxa = taxa_do_pcm(pcm.stat().st_size, duracao)
        if taxa is None:
            return _desconhecido("taxa_indeterminada")

        token = carregar_token()
        ajustes = cfg.get("mapeamento_mic", {})
        with tempfile.TemporaryDirectory() as pasta:
            mic_wav = Path(pasta) / "mic.wav"
            _converter_pcm(pcm, mic_wav, taxa)
            diarizacao_mic = _diarizar(mic_wav, cfg, token)
            if not diarizacao_mic:
                return _desconhecido("sem_fala_no_microfone")

            modelo = carregar_modelo_embedding(token)
            waveform_mic, sr_mic = torchaudio.load(str(mic_wav))
            embeddings_mic = extrair_embeddings_por_speaker(
                waveform_mic, sr_mic, diarizacao_mic, modelo
            )

            with open(paths["diarizacao_fundida_json"], encoding="utf-8") as stream:
                diarizacao_mix = json.load(stream)
            waveform_mix, sr_mix = torchaudio.load(str(paths["wav"]))
            embeddings_mix = extrair_embeddings_por_speaker(
                waveform_mix, sr_mix, diarizacao_mix, modelo
            )

        duracao_mic = {}
        for segmento in diarizacao_mic:
            duracao_mic[segmento["speaker"]] = (
                duracao_mic.get(segmento["speaker"], 0.0)
                + (segmento["end"] - segmento["start"])
            )

        return decidir_mapeamento(
            embeddings_mix,
            embeddings_mic,
            duracao_mic,
            limiar=float(ajustes.get("limiar", 0.6)),
            margem=float(ajustes.get("margem", 0.1)),
            dominancia_minima=float(ajustes.get("dominancia_minima", 0.7)),
        )
    except Exception as erro:
        return _desconhecido(f"erro:{type(erro).__name__}")


def main(nome_base: str):
    cfg = load_config()
    mapa = mapear_evento(nome_base, cfg)
    mapa["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    destino = audio_paths(nome_base)["mapa_voz_json"]
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(
        json.dumps(mapa, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporario.replace(destino)
    detalhe = mapa.get("mix_speaker") or mapa.get("reason")
    print(f"Mapa do microfone: {mapa['status']} ({detalhe}) → {destino}")


if __name__ == "__main__":
    main(sys.argv[1])
```

- [ ] **Step 4: Adicionar leitura do mapa e configuração**

Em `scripts/common.py`, no topo, adicionar `import json` e a função:

```python
def ler_mapa_voz(caminho) -> dict:
    """Lê o mapa do microfone; devolve None se ausente, corrompido ou inválido."""
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(dados, dict) and dados.get("status") in {"matched", "unknown"}:
        return dados
    return None
```

Em `config.yaml`, depois do bloco `diarizacao`:

```yaml
mapeamento_mic:
  limiar: 0.60             # similaridade mínima com o melhor speaker do mix
  margem: 0.10             # vantagem mínima sobre o segundo colocado
  dominancia_minima: 0.70  # fração mínima de fala do cluster dominante do mic
```

- [ ] **Step 5: Rodar e ver passar**

Run: `.venv/bin/python -m pytest scripts/test_mapear_microfone.py -q`
Expected: PASS (8 testes).

- [ ] **Step 6: Commit**

```bash
git add scripts/mapear_microfone.py scripts/common.py config.yaml scripts/test_mapear_microfone.py
git commit -m "feat: mapear speaker do canal do microfone"
```

---

### Task 4: Aplicar o mapa na transcrição e nas notas

**Files:**
- Modify: `scripts/alinhar.py`
- Modify: `scripts/03_alinhar.py`
- Modify: `scripts/notas.py:406-455`
- Test: `scripts/test_alinhar.py`, `scripts/test_notas.py`

**Interfaces:**
- Consumes: `common.ler_mapa_voz`, mapa com `status`/`mix_speaker`.
- Produces:
  - `alinhar.rotulo_exibicao(speaker, mapa=None) -> str`
  - `notas.montar_secao_participantes(transcricao, mapa_voz=None) -> str`

- [ ] **Step 1: Escrever os testes que falham**

Adicionar a `scripts/test_alinhar.py`:

```python
def test_rotulo_exibicao_usa_nome_apenas_quando_mapa_confirma():
    from alinhar import rotulo_exibicao

    mapa = {"status": "matched", "mix_speaker": "SPEAKER_00"}

    assert rotulo_exibicao("SPEAKER_00", mapa) == "Felipe Armel (SPEAKER_00)"
    assert rotulo_exibicao("SPEAKER_01", mapa) == "SPEAKER_01"
    assert rotulo_exibicao("SPEAKER_00", {"status": "unknown"}) == "SPEAKER_00"
    assert rotulo_exibicao("SPEAKER_00", None) == "SPEAKER_00"
```

Substituir em `scripts/test_notas.py` os dois testes de participantes por:

```python
def test_montar_secao_participantes_usa_transcricao_mapeada_sem_duplicar():
    transcricao = (
        "**[00:00:00] Felipe Armel (SPEAKER_00):** fala\n"
        "**[00:00:01] SPEAKER_01:** fala\n"
        "**[00:00:02] Felipe Armel (SPEAKER_00):** fala repetida"
    )

    secao = notas.montar_secao_participantes(transcricao)

    assert secao == (
        "## Participantes\n\n"
        "- Felipe Armel (SPEAKER_00)\n"
        "- SPEAKER_01"
    )
    assert "(microfone)" not in secao


def test_montar_secao_participantes_aplica_mapa_em_transcricao_antiga():
    transcricao = (
        "**[00:00:00] SPEAKER_00:** fala\n"
        "**[00:00:01] SPEAKER_01:** fala"
    )
    mapa = {"status": "matched", "mix_speaker": "SPEAKER_00"}

    secao = notas.montar_secao_participantes(transcricao, mapa)

    assert "- Felipe Armel (SPEAKER_00)" in secao
    assert secao.count("Felipe Armel") == 1


def test_montar_secao_participantes_sem_speakers_nao_inventa_pessoa():
    secao = notas.montar_secao_participantes("texto sem rótulos")

    assert secao == (
        "## Participantes\n\n"
        "- Não foi possível identificar os participantes pela transcrição."
    )
```

Substituir os testes `test_main_inclui_felipe_quando_microfone_capturado` e `test_main_nao_inclui_felipe_quando_microfone_ausente` por um único teste:

```python
def test_main_monta_participantes_a_partir_da_transcricao(tmp_path, monkeypatch):
    evento = tmp_path / "evento"
    transcricao_path = tmp_path / "transcricao.md"
    notas_path = tmp_path / "notas.md"
    mapa_path = tmp_path / "mapa.json"
    transcricao_path.write_text(
        "**[00:00:00] Felipe Armel (SPEAKER_00):** fala\n"
        "**[00:00:05] SPEAKER_01:** fala\n",
        encoding="utf-8",
    )
    mapa_path.write_text('{"status": "matched", "mix_speaker": "SPEAKER_00"}', encoding="utf-8")

    monkeypatch.setattr("notas.load_config", lambda: {})
    monkeypatch.setattr(
        "notas.audio_paths",
        lambda _: {
            "evento": evento,
            "transcricao_md": transcricao_path,
            "notas_md": notas_path,
            "mapa_voz_json": mapa_path,
        },
    )
    monkeypatch.setattr("notas.gerar_notas_map_reduce", lambda *a, **k: "## Resumo executivo\n\nResumo.")

    main("evento")

    conteudo = notas_path.read_text(encoding="utf-8")
    assert conteudo.startswith("# Notas — evento\n\n## Participantes")
    assert "- Felipe Armel (SPEAKER_00)\n- SPEAKER_01" in conteudo
    assert "(microfone)" not in conteudo
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/bin/python -m pytest scripts/test_alinhar.py scripts/test_notas.py -q`
Expected: FAIL com `ImportError: cannot import name 'rotulo_exibicao'` e `TypeError` em `montar_secao_participantes`.

- [ ] **Step 3: Implementar o rótulo e o uso no alinhador**

Adicionar a `scripts/alinhar.py`:

```python
def rotulo_exibicao(speaker: str, mapa: dict = None) -> str:
    """Mostra `Felipe Armel (SPEAKER_XX)` somente quando o mapa confirma o vínculo."""
    if mapa and mapa.get("status") == "matched" and mapa.get("mix_speaker") == speaker:
        return f"Felipe Armel ({speaker})"
    return speaker
```

Em `scripts/03_alinhar.py`, importar e usar:

```python
from alinhar import alinhar_falas, rotulo_exibicao
from common import audio_paths, ler_mapa_voz
```

Depois de carregar a diarização:

```python
    mapa = ler_mapa_voz(paths["mapa_voz_json"])
```

E na montagem das linhas:

```python
        rotulo = rotulo_exibicao(f["speaker"], mapa)
        linhas.append(f"**[{t}] {rotulo}:** {f['text']}")
```

- [ ] **Step 4: Trocar a seção de participantes**

Em `scripts/notas.py`, substituir `montar_secao_participantes` por:

```python
def montar_secao_participantes(transcricao: str, mapa_voz: dict = None) -> str:
    """Lista participantes a partir da transcrição já mapeada, sem linha fixa.

    O nome de Felipe vem do mapa do microfone; a existência do PCM não é
    evidência suficiente, então nenhuma identidade é inferida aqui.
    """
    from alinhar import rotulo_exibicao

    rotulos = []
    for speaker in re.findall(
        r"^\*\*\[[^\]]+\]\s+(.+?):\*\*",
        transcricao,
        flags=re.MULTILINE,
    ):
        rotulo = rotulo_exibicao(speaker.strip(), mapa_voz)
        if rotulo not in rotulos:
            rotulos.append(rotulo)
    participantes = [f"- {rotulo}" for rotulo in rotulos]
    if not participantes:
        participantes.append("- Não foi possível identificar os participantes pela transcrição.")
    return "## Participantes\n\n" + "\n".join(participantes)
```

Em `main()` de `scripts/notas.py`, substituir o bloco final por:

```python
    destino = paths["notas_md"]
    mapa_voz = ler_mapa_voz(paths["mapa_voz_json"])
    secao = montar_secao_participantes(transcricao, mapa_voz)
    documento = inserir_secao_participantes(f"# Notas — {nome_base}\n\n{texto}\n", secao)
    _write_notes_atomic(destino, normalizar_tabelas_markdown(documento))
    print(f"Notas → {destino}")
```

Ajustar o import de `common` em `notas.py`:

```python
from common import load_config, audio_paths, ler_mapa_voz
```

Atualizar também `test_main_model_override_only_changes_in_memory_config` em `scripts/test_notas.py`: o dublê de `audio_paths` precisa da chave nova, senão `main()` quebra com `KeyError`:

```python
    mapa_path = tmp_path / "mapa.json"
    monkeypatch.setattr(
        "notas.audio_paths",
        lambda _: {
            "evento": tmp_path,
            "transcricao_md": transcricao_path,
            "notas_md": notas_path,
            "mapa_voz_json": mapa_path,
        },
    )
```

- [ ] **Step 5: Rodar e ver passar**

Run: `.venv/bin/python -m pytest scripts/test_alinhar.py scripts/test_notas.py -q`
Expected: PASS (novos testes de rótulo e participantes; os antigos de `microfone` removidos).

- [ ] **Step 6: Commit**

```bash
git add scripts/alinhar.py scripts/03_alinhar.py scripts/notas.py scripts/test_alinhar.py scripts/test_notas.py
git commit -m "feat: aplicar mapa do microfone na transcrição e nas notas"
```

---

### Task 5: Registrar a etapa no worker e invalidar derivados

**Files:**
- Modify: `scripts/processamento.py:20`, `:71-85`, `:246-257`, `:295-303`, `:323-330`
- Test: `scripts/test_processamento.py`

**Interfaces:**
- Consumes: `stage_output_path`, `validate_stage_output`, `run_job`.
- Produces:
  - `STAGES` com `mapear` entre `fundir` e `alinhar`.
  - `_desatualizado(project_root, event, stage, output) -> bool`.
  - `validate_stage_output("mapear", caminho)` aceitando JSON com `status` em `{"matched", "unknown"}`.

- [ ] **Step 1: Escrever os testes que falham**

Adicionar a `scripts/test_processamento.py`:

```python
def test_stage_output_path_inclui_mapa_do_microfone(tmp_path):
    evento = "2026_11_25_10_00_reuniao"
    caminho = stage_output_path(tmp_path, evento, "mapear")

    assert caminho.name == f"{evento}_mapa_voz.json"
    assert caminho.parent.name == "_tmp"


def test_validate_stage_output_rejeita_mapa_sem_status(tmp_path):
    evento = "2026_11_25_10_00_reuniao"
    caminho = stage_output_path(tmp_path, evento, "mapear")
    caminho.parent.mkdir(parents=True)
    caminho.write_text('{"status": "talvez"}', encoding="utf-8")

    assert validate_stage_output("mapear", caminho) is False

    caminho.write_text('{"status": "unknown", "reason": "sem_microfone"}', encoding="utf-8")
    assert validate_stage_output("mapear", caminho) is True


def test_alinhar_desatualizado_pelo_mapa_e_refeito(tmp_path):
    evento = "2026_11_25_10_00_reuniao"
    project_with_event(tmp_path, evento)
    job = create_job(tmp_path, [evento])

    for etapa in ("transcrever", "diarizar", "fundir"):
        saida = stage_output_path(tmp_path, evento, etapa)
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text('[{"segment": 1}]', encoding="utf-8")

    mapa = stage_output_path(tmp_path, evento, "mapear")
    mapa.parent.mkdir(parents=True, exist_ok=True)
    mapa.write_text('{"status": "unknown"}', encoding="utf-8")

    transcricao = stage_output_path(tmp_path, evento, "alinhar")
    transcricao.parent.mkdir(parents=True, exist_ok=True)
    transcricao.write_text("# velho\n", encoding="utf-8")
    notas = stage_output_path(tmp_path, evento, "notas")
    notas.parent.mkdir(parents=True, exist_ok=True)
    notas.write_text("# velho\n", encoding="utf-8")

    import os
    import time

    antigo = time.time() - 3600
    os.utime(transcricao, (antigo, antigo))
    os.utime(notas, (antigo, antigo))

    chamadas = []
    script_etapa = {"03_alinhar.py": "alinhar", "04_notas.py": "notas"}

    def fake_runner(command, **kwargs):
        etapa = script_etapa[Path(command[1]).name]
        chamadas.append(etapa)
        saida = stage_output_path(tmp_path, evento, etapa)
        saida.write_text(f"# {etapa}\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    run_job(tmp_path, job["job_id"], command_runner=fake_runner)

    assert chamadas == ["alinhar", "notas"]
```

- [ ] **Step 2: Rodar e ver falhar**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -q`
Expected: FAIL — `ValueError: etapa desconhecida: mapear` nos dois primeiros e `chamadas == []` no terceiro.

- [ ] **Step 3: Adicionar a etapa**

Em `scripts/processamento.py`:

```python
STAGES = ("transcrever", "diarizar", "fundir", "mapear", "alinhar", "notas")
```

Em `stage_output_path`, no dicionário:

```python
        "mapear": temporary / f"{event}_mapa_voz.json",
```

Em `validate_stage_output`, antes do bloco de `alinhar`:

```python
    if stage == "mapear":
        try:
            data = json.loads(output.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return False
        return isinstance(data, dict) and data.get("status") in {"matched", "unknown"}
```

Em `_stage_scripts`:

```python
        "mapear": scripts / "mapear_microfone.py",
```

Adicionar a função de invalidação antes de `run_job`:

```python
def _desatualizado(project_root: Path, event: str, stage: str, output: Path) -> bool:
    """Etapas derivadas do mapa precisam ser mais novas que ele."""
    if stage not in {"alinhar", "notas"}:
        return False
    mapa = stage_output_path(project_root, event, "mapear")
    if not (mapa.is_file() and output.is_file()):
        return False
    return output.stat().st_mtime < mapa.stat().st_mtime
```

No laço de `run_job`, trocar a condição de pulo:

```python
                    if validate_stage_output(stage, output) and not _desatualizado(
                        project_root, event, stage, output
                    ):
```

- [ ] **Step 4: Atualizar os testes existentes que enumeram etapas**

Em `scripts/test_processamento.py`:

1. `test_run_job_executes_pipeline_in_order_and_records_state` — adicionar `"mapear_microfone.py": "mapear"` ao `script_stage`, tratar JSON da etapa e ajustar as asserções:

```python
    def fake_runner(command, **kwargs):
        stage = script_stage[Path(command[1]).name]
        calls.append(stage)
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        if stage == "mapear":
            output.write_text('{"status": "unknown"}', encoding="utf-8")
        elif output.suffix == ".json":
            output.write_text('[{"text":"fala"}]', encoding="utf-8")
        else:
            output.write_text("# resultado\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    assert calls == ["transcrever", "diarizar", "fundir", "mapear", "alinhar", "notas"]
    assert state["completed_stages"] == ["transcrever", "diarizar", "fundir", "mapear", "alinhar", "notas"]
```

2. `test_run_job_skips_valid_outputs_when_resuming` — criar também o mapa válido:

```python
    for stage in ("transcrever", "diarizar", "fundir"):
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text('[{"segment":1}]', encoding="utf-8")
    mapa = stage_output_path(tmp_path, event, "mapear")
    mapa.write_text('{"status": "unknown"}', encoding="utf-8")
```

3. `test_run_job_continues_batch_after_event_failure` — acrescentar a etapa ao mapa de scripts e escrever o JSON do mapa:

```python
    script_stage = {
        "01_transcrever.py": "transcrever",
        "02_diarizar.py": "diarizar",
        "fundir.py": "fundir",
        "mapear_microfone.py": "mapear",
        "03_alinhar.py": "alinhar",
        "04_notas.py": "notas",
    }

    def fake_runner(command, **kwargs):
        stage = script_stage[Path(command[1]).name]
        event = command[-1]
        calls.append((event, stage))
        if event == first and stage == "diarizar":
            return subprocess.CompletedProcess(command, 1, "", "falha de teste")
        output = stage_output_path(tmp_path, event, stage)
        output.parent.mkdir(parents=True, exist_ok=True)
        if stage == "mapear":
            output.write_text('{"status": "unknown"}', encoding="utf-8")
        elif output.suffix == ".json":
            output.write_text('[{"segment":1}]', encoding="utf-8")
        else:
            output.write_text("# resultado\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")
```

4. `test_run_job_removes_output_from_failed_stage_before_resume` não usa `script_stage` e falha já em `transcrever` — não precisa de alteração.

- [ ] **Step 5: Rodar a suíte do worker duas vezes**

Run: `.venv/bin/python -m pytest scripts/test_processamento.py -q`
Expected: PASS.

Run: `.venv/bin/python -m pytest scripts/ -q`
Expected: PASS (todas as etapas e testes novos verdes).

- [ ] **Step 6: Commit**

```bash
git add scripts/processamento.py scripts/test_processamento.py
git commit -m "feat: incluir mapeamento do microfone no worker"
```

---

### Task 6: Rodar no evento de 24/11, calibrar e regerar notas

**Files:**
- Modify: `config.yaml` (valores calibrados)
- Modify: `ROADMAP.md` (registro R-013)
- Modify: `README.md` (descrição dos participantes)
- Artifacts (não versionados): `99_material/2026_11_24_20_11_Ralfton_-_checkpoint/**`

**Interfaces:**
- Consumes: `python scripts/fundir.py`, `python scripts/mapear_microfone.py`, `python scripts/03_alinhar.py`, `python scripts/07_processar.py`.
- Produces: mapa calibrado, transcrição com 3 rótulos, notas regeradas.

- [ ] **Step 1: Conferir que os brutos existem e não serão tocados**

Run:

```bash
ls -l "99_material/2026_11_24_20_11_Ralfton_-_checkpoint/audio/bruto" && md5 -q "99_material/2026_11_24_20_11_Ralfton_-_checkpoint/audio/bruto/2026_11_24_20_11_Ralfton_-_checkpoint_mic.pcm" | tee /tmp/mic_md5_antes
```

Expected: dois `.pcm` listados e um hash registrado.

- [ ] **Step 2: Absorver os fragmentos da diarização existente**

Run:

```bash
.venv/bin/python scripts/fundir.py 2026_11_24_20_11_Ralfton_-_checkpoint
```

Expected: `Fusão: 6 → 3 speakers (limiar 0.5, fragmentos 2)` e criação de `transcricoes/_tmp/2026_11_24_20_11_Ralfton_-_checkpoint_fragmentos.json` com `SPEAKER_03`/`SPEAKER_04` absorvidos.

- [ ] **Step 3: Rodar o mapa com o limiar padrão**

Run:

```bash
.venv/bin/python scripts/mapear_microfone.py 2026_11_24_20_11_Ralfton_-_checkpoint && cat "99_material/2026_11_24_20_11_Ralfton_-_checkpoint/transcricoes/_tmp/2026_11_24_20_11_Ralfton_-_checkpoint_mapa_voz.json"
```

Expected: JSON com `status`, `candidates`, `similarity` e `dominance` preenchidos.

- [ ] **Step 4: Calibrar limiar e margem com a medição real**

Aplicar a regra fixa ao JSON produzido no Step 3: `melhor = candidates[0].similarity`, `segundo = candidates[1].similarity`; `limiar = round(max(0.35, melhor - 0.15), 2)`; `margem = round(max(0.03, min(0.10, melhor - segundo)), 2)`. Editar `config.yaml`:

```yaml
mapeamento_mic:
  limiar: <valor calculado>
  margem: <valor calculado>
  dominancia_minima: 0.70
```

Run:

```bash
.venv/bin/python scripts/mapear_microfone.py 2026_11_24_20_11_Ralfton_-_checkpoint
```

Expected: `Mapa do microfone: matched (SPEAKER_00)` — coerente com a correlação de energia medida (81,3% do microfone em `SPEAKER_00`). Se vier `unknown`, não forçar: manter o mapa `unknown`, registrar o motivo e avisar o usuário.

- [ ] **Step 5: Re-renderizar a transcrição e conferir**

Run:

```bash
.venv/bin/python scripts/03_alinhar.py 2026_11_24_20_11_Ralfton_-_checkpoint && grep -o "Felipe Armel (SPEAKER_[0-9]*)\|SPEAKER_[0-9]*" "99_material/2026_11_24_20_11_Ralfton_-_checkpoint/transcricoes/2026_11_24_20_11_Ralfton_-_checkpoint.md" | sort | uniq -c
```

Expected: exatamente três rótulos — `Felipe Armel (SPEAKER_00)`, `SPEAKER_01`, `SPEAKER_02` — sem `SPEAKER_03`/`SPEAKER_04`.

- [ ] **Step 6: Regerar as notas pelo worker**

As notas passam a ser regeradas com o LLM em background (11 blocos de map + reduções):

```bash
.venv/bin/python scripts/07_processar.py start --evento 2026_11_24_20_11_Ralfton_-_checkpoint
```

Expected: retorno JSON com `job_id` e `status: queued`; as etapas `transcrever`/`diarizar`/`fundir`/`mapear`/`alinhar` já válidas são puladas e `notas` roda.

Consulta posterior:

```bash
.venv/bin/python scripts/07_processar.py status --job-id <job_id>
```

Só declarar concluído com `status: completed` e, então, ler `notas/<evento>.md` para validar a seção `## Participantes` com três linhas e a tabela renderizável.

- [ ] **Step 7: Conferir integridade dos brutos**

Run:

```bash
md5 -q "99_material/2026_11_24_20_11_Ralfton_-_checkpoint/audio/bruto/2026_11_24_20_11_Ralfton_-_checkpoint_mic.pcm" | diff - /tmp/mic_md5_antes && echo "mic intacto"
```

Expected: `mic intacto`.

- [ ] **Step 8: Atualizar documentação**

Em `ROADMAP.md`, adicionar em `## Tasks`:

```markdown
### R-013 — Speaker do microfone e absorção de fragmentos
- **Prioridade:** 🔴 Alta
- **Status:** ✅ Concluída
- **Criada em:** 2026-11-25
- **Concluída em:** 2026-11-26
- **Motivo:** A nota listava 6 participantes para 3 pessoas: a diarização rodava só no WAV misturado e clusters curtos viravam speakers novos.
- **Implementação:** etapa `mapear` (diarização do PCM do microfone + embeddings + limiar/margem), absorção de fragmentos <60 s no speaker mais similar, participantes derivados da transcrição mapeada sem `(microfone)` e invalidação de `alinhar`/`notas` quando o mapa muda.
- **Validação:** suítes Python e Node verdes; evento de 24/11 com 3 rótulos e mapa `matched`.
```

Em `README.md`, substituir a frase da seção de participantes por:

```markdown
As notas começam com uma lista de participantes derivada da transcrição. O canal do microfone é diarizado separadamente e, quando a correspondência com um `SPEAKER_XX` do áudio misturado é segura, ele aparece como `Felipe Armel (SPEAKER_XX)`; sem evidência suficiente, a lista mantém apenas os rótulos e nenhum nome é inferido.
```

- [ ] **Step 9: Rodar as suítes completas**

Run:

```bash
.venv/bin/python -m pytest scripts/ server/ native_host/ -q
node --test extension/*.test.js
```

Expected: tudo verde, sem novos warnings além do `NotOpenSSLWarning` já conhecido.

- [ ] **Step 10: Commit**

```bash
git add config.yaml ROADMAP.md README.md
git commit -m "docs: registrar mapeamento do microfone e absorção de fragmentos"
```

---

## Autoverificação do plano

- Cobertura da spec: absorção (Task 2), mapa + dominância + limiar/margem (Task 3), apresentação e participantes (Task 4), worker e invalidação (Task 5), operação/calibração/notas (Task 6). Taxa do PCM e leitura tolerante do mapa ficam na Task 3.
- Sem placeholders: todos os passos têm código, comando e saída esperada; os únicos valores a preencher são os limiares calibrados, com regra explícita de cálculo no Step 4.
- Consistência de tipos: `fundir_por_embedding` devolve `(segmentos, decisoes)` na Task 2 e é usada assim em `main`; `decidir_mapeamento` recebe `duracao_mic` como dicionário; `rotulo_exibicao` é a única fonte do formato `Felipe Armel (SPEAKER_XX)`.
