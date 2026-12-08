"""Prepare local audio excerpts and confirmation data for diarized speakers."""

from __future__ import annotations

import re
from pathlib import Path

import torchaudio


def validar_mapa_confirmado(
    confirmed_map: dict, speaker_ids: set[str], participants: list[str]
) -> dict:
    if not isinstance(confirmed_map, dict) or set(confirmed_map) != set(speaker_ids):
        raise ValueError("o mapa confirmado deve incluir todos os rótulos")
    roster = set(participants)
    normalized = {}
    for speaker, entry in confirmed_map.items():
        if not isinstance(entry, dict):
            raise ValueError(f"classificação inválida para {speaker}")
        kind = entry.get("kind")
        name = entry.get("name")
        if kind == "participant":
            if not isinstance(name, str) or name not in roster:
                raise ValueError(f"nome fora da lista de participantes para {speaker}")
        elif kind in {"incidental", "unknown"}:
            if name is not None:
                raise ValueError(f"nome deve ser nulo para {kind}")
        else:
            raise ValueError(f"classificação inválida para {speaker}")
        normalized[speaker] = {"kind": kind, "name": name}
    return normalized


def _safe_filename(speaker: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", speaker).strip("._")
    return safe or "speaker"


def _speaker_segments(diarizacao: list) -> dict:
    segments = {}
    for segment in diarizacao:
        speaker = segment.get("speaker")
        if not isinstance(speaker, str):
            continue
        try:
            start, end = float(segment["start"]), float(segment["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if start < 0 or end <= start:
            continue
        segments.setdefault(speaker, []).append((start, end))
    return segments


def _candidate_merges(fusao: dict) -> list:
    candidates = fusao.get("candidatos", [])
    if not candidates:
        for decision in fusao.get("decisoes_fusao", []):
            speakers = decision.get("origens", [])
            if len(speakers) == 2:
                candidates.append({
                    "speakers": speakers,
                    "similaridade": decision.get("similaridade"),
                    "evidencias": decision.get("evidencias", 0),
                    "tipo": decision.get("tipo"),
                    "limiar": decision.get("limiar"),
                })
    return sorted(
        (candidate for candidate in candidates if isinstance(candidate, dict)),
        key=lambda candidate: (
            -(candidate.get("similaridade") or -1),
            tuple(candidate.get("speakers", [])),
        ),
    )


def aplicar_sugestao_microfone(manifest: dict, mapa_voz: dict) -> dict:
    """Annotate the microphone match as a suggestion, never as confirmation."""
    if not isinstance(mapa_voz, dict) or mapa_voz.get("status") != "matched":
        return manifest
    matched_speaker = mapa_voz.get("mix_speaker")
    suggested_name = (
        "Felipe Armel"
        if "Felipe Armel" in manifest.get("participants", [])
        else None
    )
    for entry in manifest.get("speakers", []):
        if entry.get("speaker") != matched_speaker:
            continue
        entry["microphone_match"] = True
        if suggested_name:
            entry["suggested_name"] = suggested_name
            entry["suggestion_reason"] = "mapa_microfone"
    return manifest


def montar_revisao_falantes(
    event: str,
    participants: list[str],
    diarizacao: list,
    fusao: dict,
    wav_path: Path,
    output_dir: Path,
) -> dict:
    """Write one representative clip per final speaker and return its manifest."""
    waveform, sample_rate = torchaudio.load(str(wav_path))
    output_dir = Path(output_dir) / "revisao_falantes"
    output_dir.mkdir(parents=True, exist_ok=True)
    grouped = _speaker_segments(diarizacao)
    speakers = []
    for speaker, segments in sorted(grouped.items()):
        duration = sum(end - start for start, end in segments)
        usable = sorted(
            ((start, end) for start, end in segments if end - start >= 0.25),
            key=lambda segment: (-(segment[1] - segment[0]), segment[0]),
        )
        entry = {
            "speaker": speaker,
            "duration_s": round(duration, 2),
            "clip": None,
            "suggested_name": None,
            "suggested_merges": [],
            "reason": "identidade_nao_confirmada",
        }
        if not usable:
            entry["reason"] = "sem_trecho_representativo"
        else:
            start, end = usable[0]
            start_sample = min(int(start * sample_rate), waveform.shape[-1])
            end_sample = min(
                int(end * sample_rate),
                start_sample + sample_rate * 8,
                waveform.shape[-1],
            )
            clip = waveform[:, start_sample:end_sample]
            if clip.shape[-1] == 0:
                entry["reason"] = "sem_trecho_representativo"
            else:
                path = output_dir / f"{_safe_filename(speaker)}.wav"
                torchaudio.save(str(path), clip, sample_rate)
                entry["clip"] = str(path.resolve())
        speakers.append(entry)

    candidates = _candidate_merges(fusao or {})
    for candidate in candidates:
        for entry in speakers:
            if entry["speaker"] in candidate.get("speakers", []):
                entry["suggested_merges"].append(candidate)
    return {
        "event": event,
        "status": "awaiting_confirmation",
        "participants": list(participants),
        "speakers": speakers,
        "candidatos": candidates,
        "confirmed_map": None,
    }
