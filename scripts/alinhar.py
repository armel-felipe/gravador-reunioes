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


def rotulo_exibicao(speaker: str, mapa: dict = None) -> str:
    """Mostra `Felipe Armel (SPEAKER_XX)` somente quando o mapa confirma o vínculo."""
    if mapa and mapa.get("status") == "matched" and mapa.get("mix_speaker") == speaker:
        return f"Felipe Armel ({speaker})"
    return speaker
