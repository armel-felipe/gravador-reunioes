"""Lógica de alinhamento transcrição × diarização (importável e testável)."""


def alinhar_falas(transcricao: list, diarizacao: list) -> list:
    falas = []
    for fala in transcricao:
        speaker = "Desconhecido"
        melhor_sobreposicao = 0.0
        for seg in diarizacao:
            inicio = max(fala["start"], seg["start"])
            fim = min(fala["end"], seg["end"])
            sobreposicao = max(0.0, fim - inicio)
            if sobreposicao > melhor_sobreposicao:
                melhor_sobreposicao = sobreposicao
                speaker = seg["speaker"]
        falas.append({**fala, "speaker": speaker})
    return falas


def rotulo_exibicao(
    speaker: str, mapa: dict = None, confirmed_map: dict = None
) -> str:
    """Render only confirmed participant identities; keep incidental voices explicit."""
    if confirmed_map is not None:
        identity = confirmed_map.get(speaker, {})
        if identity.get("kind") == "participant":
            return f"{identity['name']} ({speaker})"
        if identity.get("kind") == "incidental":
            return f"Voz incidental ({speaker})"
        return speaker
    if mapa and mapa.get("status") == "matched" and mapa.get("mix_speaker") == speaker:
        return f"Felipe Armel ({speaker})"
    return speaker
