"""Gera notas (resumo + plano de ação) via LLM local/cloud, com map-reduce."""
import json
import os
import re
import uuid
import time
import hashlib
from pathlib import Path

import requests
from dotenv import load_dotenv

from common import load_config, audio_paths, ler_mapa_voz

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)

# Configuração do map-reduce (em minutos)
BLOCO_MINUTOS = 10
OVERLAP_MINUTOS = 2
REDUCE_GRUPO = 2

REGRAS_QUALIDADE = """Regras de qualidade:
- Preserve nomes, empresas, números, datas e decisões presentes no texto, além de exemplos, instituições, valores e referências.
- Mantenha todos os tópicos discutidos, mesmo que pareçam secundários; agrupe apenas quando falarem do mesmo assunto.
- Dê contexto suficiente para que cada tópico seja entendido por alguém que não ouviu a reunião: explique o ponto levantado, os motivos, exemplos, consequências e relações mencionados no texto, sem repetir a transcrição inteira.
- Não invente informações nem transforme hipótese em fato.
- Registre decisões, ações, responsáveis e prazos somente quando estiverem explicitamente confirmados no texto. Sugestões, possibilidades, recomendações didáticas e assuntos a investigar não são ações ou decisões tomadas.
- Não corrija, complete ou substitua nomes próprios, siglas, termos técnicos ou conceitos que pareçam erro do reconhecimento de voz. Preserve a forma transcrita e, se a incerteza for relevante, marque [termo incerto na transcrição].
- "Conciso" significa eliminar redundância e repetição, não omitir detalhe relevante."""

PLANO_DE_ACAO = """tabela Markdown com exatamente três colunas, precedida de uma linha em branco:

| Ação | Responsável | Prazo |
|---|---|---|
| Ação confirmada | Quem executa | Prazo citado ou — |

Regras da tabela: comece a tabela em uma linha própria, separada do título por uma linha em branco; toda linha tem exatamente três colunas; use "—" quando a informação não foi citada; não substitua a tabela por lista."""

PROMPT = """Você é um assistente que transforma transcrições de reuniões em notas estruturadas em português.

Transcrição:
{transcricao}

{regras}

Gere:
1. **Resumo executivo** (máx. 250 palavras)
2. **Tópicos principais** (lista)
3. **Decisões tomadas** (lista; se não houver, diga "Nenhuma decisão explícita")
4. **Plano de ação** — {plano}

Formato: Markdown limpo, sem introdução nem conclusão."""

PROMPT_MAP = """Você é um assistente que transforma um TRECHO de transcrição de reunião em notas estruturadas em português.

Trecho (parte {indice} de {total}):
{trecho}

{regras}

Gere:
1. **Resumo do trecho** (máx. 200 palavras)
2. **Tópicos principais** (lista)
3. **Decisões tomadas** (lista; se não houver, diga "Nenhuma decisão explícita")
4. **Plano de ação** — {plano}

Formato: Markdown limpo, sem introdução nem conclusão."""

PROMPT_REDUCE = """Você é um assistente que consolida resumos parciais de uma reunião em notas finais em português.

Resumos parciais (cada um cobre um trecho da reunião, com sobreposição de 2 min entre trechos):
{resumos}

{regras}

Consolide em:
1. **Resumo executivo** (máx. 350 palavras) — visão geral da reunião inteira
2. **Tópicos principais** (lista consolidada, sem duplicatas)
3. **Decisões tomadas** (lista consolidada; se não houver, diga "Nenhuma decisão explícita")
4. **Plano de ação** — {plano}

Regras:
- Cruze referências entre os trechos: se um tópico aparece em vários, consolide em um só.
- Não invente informações que não estejam nos resumos.
- Formato: Markdown limpo, sem introdução nem conclusão."""


def montar_prompt(transcricao: str) -> str:
    return (
        PROMPT.replace("{transcricao}", transcricao)
        .replace("{regras}", REGRAS_QUALIDADE)
        .replace("{plano}", PLANO_DE_ACAO)
    )


def montar_prompt_map(trecho: str, indice: int, total: int) -> str:
    return (
        PROMPT_MAP.replace("{trecho}", trecho)
        .replace("{indice}", str(indice))
        .replace("{total}", str(total))
        .replace("{regras}", REGRAS_QUALIDADE)
        .replace("{plano}", PLANO_DE_ACAO)
    )


def montar_prompt_reduce(resumos: str) -> str:
    return (
        PROMPT_REDUCE.replace("{resumos}", resumos)
        .replace("{regras}", REGRAS_QUALIDADE)
        .replace("{plano}", PLANO_DE_ACAO)
    )


def dividir_em_blocos(transcricao: str, bloco_min: int = BLOCO_MINUTOS, overlap_min: int = OVERLAP_MINUTOS) -> list:
    """Divide a transcrição diarizada em blocos por tempo, com sobreposição.

    A transcrição tem linhas no formato:
      **[MM:SS] SPEAKER_XX:** texto
    (ou **[H:MM:SS]** para reuniões longas). Cada bloco cobre bloco_min minutos,
    com overlap_min minutos de sobreposição com o bloco anterior.
    """
    linhas = transcricao.splitlines()
    if not linhas:
        return []

    # Extrai (timestamp_em_segundos, linha) de cada fala
    falas = []
    for linha in linhas:
        m = re.match(r"^\*\*\[(\d+):(\d+):(\d+)\]\s+", linha)
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
            falas.append((h * 3600 + mi * 60 + s, linha))
        else:
            # linha sem timestamp (ex.: cabeçalho) — anexa à fala anterior
            if falas:
                falas[-1] = (falas[-1][0], falas[-1][1] + "\n" + linha)

    if not falas:
        return [transcricao]

    duracao_total = falas[-1][0]
    bloco_seg = bloco_min * 60
    overlap_seg = overlap_min * 60

    # Reunião curta (ou sem timestamps): um único bloco com tudo
    if duracao_total <= bloco_seg:
        return ["\n".join(l for _, l in falas)]

    # Gera os intervalos de blocos
    blocos = []
    inicio = 0
    while inicio < duracao_total:
        fim = inicio + bloco_seg
        blocos.append((inicio, fim))
        if fim >= duracao_total:
            break
        inicio = fim - overlap_seg

    # Monta o texto de cada bloco
    resultado = []
    for i, (b_inicio, b_fim) in enumerate(blocos):
        linhas_bloco = [l for t, l in falas if b_inicio <= t < b_fim]
        if linhas_bloco:
            resultado.append("\n".join(linhas_bloco))
    return resultado


def chamar_ollama(cfg: dict, prompt: str) -> str:
    llm = cfg.get("llm") or {}
    provider = llm.get("active")
    profiles = llm.get("providers") or {}
    profile = profiles.get(provider)
    if not provider or not profile:
        disponiveis = ", ".join(profiles) or "nenhum"
        raise RuntimeError(
            f"perfil LLM inválido: {provider!r} (use um de: {disponiveis})"
        )

    tipo = profile.get("type")
    model = profile.get("model")
    if not model:
        raise RuntimeError(f"modelo não configurado no perfil LLM {provider!r}")

    if tipo == "ollama":
        url = profile.get("base_url", "http://localhost:11434").rstrip("/") + "/api/generate"
        payload = {"model": model, "prompt": prompt, "stream": False}
        headers = {}
    elif tipo == "openai":
        url = profile["base_url"].rstrip("/") + "/chat/completions"
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }
        if "max_tokens" in profile:
            payload["max_tokens"] = profile["max_tokens"]
        if "reasoning_effort" in profile:
            # Campo aceito pelo endpoint OpenAI-compatible do Ollama Cloud.
            payload["reasoning_effort"] = profile["reasoning_effort"]
        headers = {}
        env_name = profile.get("api_key_env")
        if env_name:
            api_key = os.environ.get(env_name, "")
            if not api_key:
                raise RuntimeError(f"API key não configurada — defina a env var {env_name}")
            headers["Authorization"] = f"Bearer {api_key}"
    else:
        raise RuntimeError(f"tipo de perfil LLM inválido: {tipo!r}")

    if provider == "llm-studio":
        # Requests aceita (connect, read); o read timeout cobre a espera
        # pelos cabeçalhos e pelos dados da resposta JSON não-streaming.
        timeout = (
            profile.get("connect_timeout_seconds", 30),
            profile.get("read_timeout_seconds", 900),
        )
    else:
        timeout = 600

    tentativas = profile.get("retries", 1)
    for tentativa in range(tentativas):
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        resp.raise_for_status()
        if tipo == "openai":
            content = resp.json()["choices"][0]["message"].get("content", "").strip()
            if content:
                return content
            if tentativa + 1 < tentativas:
                time.sleep(min(2 ** tentativa, 8))
                continue
            raise RuntimeError("modelo retornou conteúdo vazio para as notas")
        return resp.json()["response"]
    raise RuntimeError("não foi possível gerar notas")


def _id_checkpoint(cfg: dict, transcricao: str) -> str:
    llm = cfg.get("llm") or {}
    provider = llm.get("active", "")
    model = (llm.get("providers") or {}).get(provider, {}).get("model", provider)
    material = "|".join(("v1", provider, model, PROMPT_MAP, REGRAS_QUALIDADE, transcricao))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def _chamar_reduce_com_checkpoint(cfg: dict, resumos: list, checkpoint: Path = None) -> str:
    if checkpoint is not None and checkpoint.exists():
        resumo = checkpoint.read_text(encoding="utf-8").strip()
        if resumo:
            return resumo
    prompt = montar_prompt_reduce("\n\n---\n\n".join(resumos))
    resumo = chamar_ollama(cfg, prompt)
    if checkpoint is not None:
        temporario = checkpoint.with_suffix(".tmp")
        temporario.write_text(resumo + "\n", encoding="utf-8")
        temporario.replace(checkpoint)
    return resumo


def gerar_notas_map_reduce(cfg: dict, transcricao: str, checkpoint_dir: Path = None) -> str:
    """Map-reduce: divide em blocos, resume cada um, consolida no final."""
    blocos = dividir_em_blocos(transcricao)
    if len(blocos) <= 1:
        # Reunião curta — prompt único (comportamento original)
        return chamar_ollama(cfg, montar_prompt(transcricao))

    pasta_checkpoint = None
    if checkpoint_dir is not None:
        pasta_checkpoint = Path(checkpoint_dir) / f"notas_map_{_id_checkpoint(cfg, transcricao)}"
        pasta_checkpoint.mkdir(parents=True, exist_ok=True)

    print(f"Map-reduce: {len(blocos)} blocos de ~{BLOCO_MINUTOS} min (overlap {OVERLAP_MINUTOS} min)")
    resumos = []
    for i, bloco in enumerate(blocos, 1):
        checkpoint = pasta_checkpoint / f"map_{i:02d}.md" if pasta_checkpoint else None
        resumo = checkpoint.read_text(encoding="utf-8").strip() if checkpoint and checkpoint.exists() else ""
        if resumo:
            print(f"  Map {i}/{len(blocos)} — checkpoint reutilizado")
        else:
            print(f"  Map {i}/{len(blocos)}...")
            prompt = montar_prompt_map(bloco, i, len(blocos))
            resumo = chamar_ollama(cfg, prompt)
            if checkpoint:
                temporario = checkpoint.with_suffix(".tmp")
                temporario.write_text(resumo + "\n", encoding="utf-8")
                temporario.replace(checkpoint)
        resumos.append(resumo)

    if len(resumos) <= REDUCE_GRUPO:
        print("  Reduce: consolidando...")
        checkpoint = pasta_checkpoint / "reduce_final.md" if pasta_checkpoint else None
        return _chamar_reduce_com_checkpoint(cfg, resumos, checkpoint)

    print(f"  Reduce: consolidando em grupos de até {REDUCE_GRUPO}...")
    parciais = resumos
    nivel = 1
    while len(parciais) > REDUCE_GRUPO:
        grupos = [parciais[i:i + REDUCE_GRUPO] for i in range(0, len(parciais), REDUCE_GRUPO)]
        proximos = []
        for i, grupo in enumerate(grupos, 1):
            nome = "reduce_grupo" if nivel == 1 else f"reduce_nivel_{nivel}"
            checkpoint = pasta_checkpoint / f"{nome}_{i:02d}.md" if pasta_checkpoint else None
            proximos.append(_chamar_reduce_com_checkpoint(cfg, grupo, checkpoint))
        parciais = proximos
        nivel += 1

    print("  Reduce final: consolidando grupos...")
    checkpoint = pasta_checkpoint / "reduce_final.md" if pasta_checkpoint else None
    return _chamar_reduce_com_checkpoint(cfg, parciais, checkpoint)


def _eh_linha_tabela(linha: str) -> bool:
    texto = linha.strip()
    return texto.startswith("|") and texto.count("|") >= 2


def _dividir_celulas(linha: str) -> list:
    texto = linha.strip()
    if texto.startswith("|"):
        texto = texto[1:]
    if texto.endswith("|"):
        texto = texto[:-1]
    return [celula.strip() for celula in texto.split("|")]


def _eh_separador(linha: str) -> bool:
    if not _eh_linha_tabela(linha):
        return False
    celulas = _dividir_celulas(linha)
    return bool(celulas) and all(re.fullmatch(r":?-{3,}:?", celula) for celula in celulas)


def _montar_separador(colunas: int) -> str:
    return "|" + "|".join("---" for _ in range(colunas)) + "|"


def _ajustar_celulas(celulas: list, colunas: int) -> list:
    if len(celulas) > colunas:
        return celulas[:colunas - 1] + [" / ".join(celulas[colunas - 1:])]
    return celulas + ["—"] * (colunas - len(celulas))


def _formatar_linha(celulas: list) -> str:
    return "| " + " | ".join(celulas) + " |"


def _normalizar_bloco_tabela(bloco: list) -> list:
    colunas = len(_dividir_celulas(bloco[0]))
    linhas = [_formatar_linha(_ajustar_celulas(_dividir_celulas(bloco[0]), colunas))]
    if len(bloco) < 2 or not _eh_separador(bloco[1]):
        linhas.append(_montar_separador(colunas))
        corpo = bloco[1:]
    else:
        separador = bloco[1]
        if len(_dividir_celulas(separador)) != colunas:
            separador = _montar_separador(colunas)
        linhas.append(separador)
        corpo = bloco[2:]
    for linha in corpo:
        linhas.append(_formatar_linha(_ajustar_celulas(_dividir_celulas(linha), colunas)))
    return linhas


def normalizar_tabelas_markdown(texto: str) -> str:
    """Garante que blocos de tabela Markdown sejam renderizáveis."""
    linhas = texto.splitlines()
    saida = []
    indice = 0
    dentro_de_codigo = False
    while indice < len(linhas):
        if linhas[indice].strip().startswith(("```", "~~~")):
            dentro_de_codigo = not dentro_de_codigo
            saida.append(linhas[indice])
            indice += 1
            continue
        if dentro_de_codigo or not _eh_linha_tabela(linhas[indice]):
            saida.append(linhas[indice])
            indice += 1
            continue
        bloco = []
        while indice < len(linhas) and _eh_linha_tabela(linhas[indice]):
            bloco.append(linhas[indice])
            indice += 1
        if saida and saida[-1].strip():
            saida.append("")
        saida.extend(_normalizar_bloco_tabela(bloco))
    resultado = "\n".join(saida)
    if texto.endswith("\n"):
        resultado += "\n"
    return resultado


def _write_notes_atomic(destination: Path, text: str) -> None:
    if not text.strip():
        raise ValueError("notas vazias não podem marcar o evento como processado")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def _speaker_bruto(rotulo: str):
    """Devolve o ``SPEAKER_XX`` de um rótulo válido, ou ``None``.

    Aceita o rótulo cru e o já mapeado; ignora ``Desconhecido`` e qualquer
    outro texto para não transformar falha de diarização em participante.
    """
    if re.fullmatch(r"SPEAKER_\d+", rotulo):
        return rotulo
    mapeado = re.fullmatch(r"Felipe Armel \((SPEAKER_\d+)\)", rotulo)
    if mapeado:
        return mapeado.group(1)
    mapeado = re.fullmatch(r".+ \((SPEAKER_\d+)\)", rotulo)
    if mapeado:
        return mapeado.group(1)
    return None


def montar_secao_participantes(
    transcricao: str, mapa_voz: dict = None, confirmed_map: dict = None
) -> str:
    """Lista participantes a partir da transcrição já mapeada, sem linha fixa.

    O nome de Felipe vem do mapa do microfone; a existência do PCM não é
    evidência suficiente, então nenhuma identidade é inferida aqui.
    """
    from alinhar import rotulo_exibicao

    rotulos = []
    vistos = set()
    vistos_nomes = set()
    for speaker in re.findall(
        r"^\*\*\[[^\]]+\]\s+(.+?):\*\*",
        transcricao,
        flags=re.MULTILINE,
    ):
        original = speaker.strip()
        bruto = _speaker_bruto(original)
        if bruto is None or bruto in vistos:
            continue
        vistos.add(bruto)
        if confirmed_map is not None:
            identity = confirmed_map.get(bruto, {})
            if identity.get("kind") != "participant":
                continue
            name = identity.get("name")
            if name in vistos_nomes:
                continue
            vistos_nomes.add(name)
            rotulos.append(f"{name} ({bruto})")
            continue
        # Sem mapa não há como rederivar o nome; preserva o rótulo já mapeado
        # que a própria transcrição traz, em vez de rebaixá-lo para SPEAKER_XX.
        if mapa_voz is None and bruto != original:
            rotulo = original
        else:
            rotulo = rotulo_exibicao(bruto, mapa_voz)
        rotulos.append(rotulo)
    participantes = [f"- {rotulo}" for rotulo in rotulos]
    if not participantes:
        participantes.append("- Não foi possível identificar os participantes pela transcrição.")
    return "## Participantes\n\n" + "\n".join(participantes)


def inserir_secao_participantes(notas: str, secao: str) -> str:
    participantes = re.compile(
        r"^## Participantes[ \t]*\n.*?(?=^## |\Z)",
        flags=re.MULTILINE | re.DOTALL,
    )
    if participantes.search(notas):
        return participantes.sub(f"{secao}\n\n", notas, count=1)

    titulo = re.search(r"^# [^\n]+$", notas, flags=re.MULTILINE)
    if not titulo:
        return f"{secao}\n\n{notas}"

    return f"{notas[:titulo.end()]}\n\n{secao}{notas[titulo.end():]}"


def main(nome_base: str, model_override: str = None):
    cfg = load_config()
    if model_override:
        if not model_override.strip() or len(model_override) > 256 or any(ord(character) < 32 for character in model_override):
            raise ValueError("identificador de modelo inválido")
        active = cfg.get("llm", {}).get("active")
        profiles = cfg.get("llm", {}).get("providers", {})
        profile = profiles.get(active)
        if not profile:
            raise ValueError(f"perfil LLM ativo inválido: {active!r}")
        profile["model"] = model_override
    paths = audio_paths(nome_base)
    transcricao = paths["transcricao_md"].read_text(encoding="utf-8")
    review_path = paths.get("speaker_review_json")
    if review_path is None or not review_path.is_file():
        raise RuntimeError("é necessária uma revisão confirmada dos falantes")
    try:
        review_status = json.loads(review_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("manifesto de revisão dos falantes inválido ou ausente") from error
    if not isinstance(review_status, dict) or review_status.get("status") != "confirmed":
        raise RuntimeError("a revisão dos falantes ainda aguarda confirmação")
    diarizacao_path = paths.get("diarizacao_fundida_json")
    if diarizacao_path is None or not diarizacao_path.is_file():
        diarizacao_path = paths.get("diarizacao_json")
    if diarizacao_path is None or not diarizacao_path.is_file():
        raise RuntimeError("a diarização necessária para validar a revisão está ausente")
    try:
        diarizacao = json.loads(diarizacao_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("a diarização necessária para validar a revisão está inválida") from error
    if not isinstance(diarizacao, list) or any(
        not isinstance(segment, dict)
        or not isinstance(segment.get("speaker"), str)
        or not segment["speaker"]
        for segment in diarizacao
    ):
        raise RuntimeError("a diarização necessária para validar a revisão está inválida")
    speaker_ids = {segment["speaker"] for segment in diarizacao}
    from revisao_falantes import carregar_mapa_confirmado

    confirmed_map = carregar_mapa_confirmado(
        review_path, speaker_ids, source_diarization_path=diarizacao_path
    )
    transcript_speakers = {
        speaker_id for label in re.findall(
            r"^\*\*\[[^\]]+\]\s+(.+?):\*\*",
            transcricao,
            flags=re.MULTILINE,
        )
        if (speaker_id := _speaker_bruto(label.strip())) is not None
    }
    if not transcript_speakers.issubset(confirmed_map):
        raise RuntimeError("a transcrição contém falantes fora da revisão confirmada")
    texto = gerar_notas_map_reduce(
        cfg, transcricao, checkpoint_dir=paths["transcricao_md"].parent / "_tmp"
    )
    destino = paths["notas_md"]
    mapa_voz = ler_mapa_voz(paths["mapa_voz_json"]) if confirmed_map is None else None
    secao = montar_secao_participantes(
        transcricao,
        mapa_voz,
        confirmed_map=confirmed_map,
    )
    documento = inserir_secao_participantes(f"# Notas — {nome_base}\n\n{texto}\n", secao)
    _write_notes_atomic(destino, normalizar_tabelas_markdown(documento))
    print(f"Notas → {destino}")
