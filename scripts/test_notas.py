import sys
import json
import hashlib
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))

import notas

from notas import (
    _write_notes_atomic,
    chamar_ollama,
    dividir_em_blocos,
    gerar_notas_map_reduce,
    main,
    montar_prompt,
    montar_prompt_map,
    montar_prompt_reduce,
)


def _review_file(path, identities, diarization_path):
    participants = sorted({
        entry["name"] for entry in identities.values()
        if entry["kind"] == "participant"
    }) or ["Ana"]
    diarization_path.write_text(json.dumps([
        {"speaker": speaker, "start": 0, "end": 1}
        for speaker in identities
    ]), encoding="utf-8")
    path.write_text(json.dumps({
        "status": "confirmed",
        "participants": participants,
        "speakers": [{"speaker": speaker} for speaker in identities],
        "confirmed_map": identities,
        "source_diarization_sha256": hashlib.sha256(
            diarization_path.read_bytes()
        ).hexdigest(),
    }), encoding="utf-8")
    return path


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


def test_montar_secao_participantes_ignora_desconhecido():
    transcricao = (
        "**[00:00:00] Desconhecido:** fala sem diarização\n"
        "**[00:00:01] SPEAKER_01:** fala"
    )

    secao = notas.montar_secao_participantes(transcricao)

    assert "Desconhecido" not in secao
    assert "- SPEAKER_01" in secao


def test_montar_secao_participantes_normaliza_rotulo_ja_mapeado():
    transcricao = (
        "**[00:00:00] Felipe Armel (SPEAKER_00):** fala\n"
        "**[00:00:01] SPEAKER_00:** fala com rótulo cru"
    )
    mapa = {"status": "matched", "mix_speaker": "SPEAKER_00"}

    secao = notas.montar_secao_participantes(transcricao, mapa)

    assert secao.count("Felipe Armel") == 1
    assert [
        linha for linha in secao.splitlines()
        if linha.startswith("- Felipe Armel (SPEAKER_00)")
    ] == ["- Felipe Armel (SPEAKER_00)"]


def test_montar_secao_participantes_so_desconhecido_usa_fallback():
    secao = notas.montar_secao_participantes(
        "**[00:00:00] Desconhecido:** fala\n"
        "**[00:00:01] Desconhecido:** outra fala"
    )

    assert secao == (
        "## Participantes\n\n"
        "- Não foi possível identificar os participantes pela transcrição."
    )


def test_secao_participantes_so_lista_pessoas_confirmadas_presentes_na_transcricao():
    transcricao = (
        "**[00:00:00] Ana (SPEAKER_00):** fala\n"
        "**[00:00:01] Ana (SPEAKER_01):** rótulo duplicado\n"
        "**[00:00:02] Voz incidental (SPEAKER_02):** vídeo\n"
        "**[00:00:03] SPEAKER_03:** não confirmado"
    )
    confirmed = {
        "SPEAKER_00": {"kind": "participant", "name": "Ana"},
        "SPEAKER_01": {"kind": "participant", "name": "Ana"},
        "SPEAKER_02": {"kind": "incidental", "name": None},
        "SPEAKER_03": {"kind": "unknown", "name": None},
        "SPEAKER_04": {"kind": "participant", "name": "Bruno"},
    }

    section = notas.montar_secao_participantes(
        transcricao,
        confirmed_map=confirmed,
    )

    assert section == "## Participantes\n\n- Ana (SPEAKER_00)"
    assert "Voz incidental" not in section
    assert "Bruno" not in section
    assert "SPEAKER_03" not in section


def test_notas_recusam_job_que_ainda_aguarda_confirmacao(tmp_path, monkeypatch):
    import json
    import pytest

    transcription = tmp_path / "transcricao.md"
    transcription.write_text("fala", encoding="utf-8")
    review = tmp_path / "revisao.json"
    review.write_text(
        json.dumps({"status": "awaiting_confirmation"}),
        encoding="utf-8",
    )
    monkeypatch.setattr("notas.load_config", lambda: {})
    monkeypatch.setattr(
        "notas.audio_paths",
        lambda _: {
            "transcricao_md": transcription,
            "notas_md": tmp_path / "notas.md",
            "mapa_voz_json": tmp_path / "mapa.json",
            "speaker_review_json": review,
        },
    )
    monkeypatch.setattr(
        "notas.gerar_notas_map_reduce",
        lambda *_args, **_kwargs: pytest.fail("LLM não deve ser chamado sem confirmação"),
    )

    with pytest.raises(RuntimeError, match="aguarda confirmação"):
        main("evento")


def test_notas_recusam_gerar_sem_manifesto_de_confirmacao(tmp_path, monkeypatch):
    import pytest

    transcription = tmp_path / "transcricao.md"
    transcription.write_text(
        "**[00:00:01] Felipe Armel (SPEAKER_00):** fala\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("notas.load_config", lambda: {})
    monkeypatch.setattr(
        "notas.audio_paths",
        lambda _: {
            "transcricao_md": transcription,
            "notas_md": tmp_path / "notas.md",
            "mapa_voz_json": tmp_path / "mapa.json",
            "speaker_review_json": tmp_path / "missing-review.json",
        },
    )
    monkeypatch.setattr(
        "notas.ler_mapa_voz",
        lambda _: {"status": "matched", "mix_speaker": "SPEAKER_00"},
    )
    monkeypatch.setattr(
        "notas.gerar_notas_map_reduce",
        lambda *_args, **_kwargs: pytest.fail("LLM não deve rodar sem revisão"),
    )

    with pytest.raises(RuntimeError, match="revisão confirmada"):
        main("evento")


def test_inserir_secao_participantes_apos_titulo_sem_duplicar():
    notas_md = "# Notas — evento\n\n## Resumo executivo\n\nResumo.\n"
    secao = "## Participantes\n\n- Felipe Armel (microfone)"

    resultado = notas.inserir_secao_participantes(notas_md, secao)

    assert resultado.startswith("# Notas — evento\n\n## Participantes\n")
    assert resultado.count("## Participantes") == 1
    assert "## Resumo executivo" in resultado


def test_inserir_secao_substitui_participantes_escritos_pelo_modelo():
    notas_md = (
        "# Notas — evento\n\n"
        "## Participantes\n\n- Voz incidental\n\n"
        "## Resumo executivo\n\nResumo.\n"
    )
    secao = "## Participantes\n\n- Ana (SPEAKER_00)"

    resultado = notas.inserir_secao_participantes(notas_md, secao)

    assert resultado.count("## Participantes") == 1
    assert "- Ana (SPEAKER_00)" in resultado
    assert "Voz incidental" not in resultado
    assert "## Resumo executivo" in resultado


def test_montar_prompt_inclui_transcricao():
    prompt = montar_prompt("transcrição de teste")
    assert "transcrição de teste" in prompt
    assert "resumo executivo" in prompt.lower()
    assert "plano de ação" in prompt.lower()


def test_montar_prompt_map_inclui_trecho_e_indices():
    prompt = montar_prompt_map("trecho de teste", 2, 5)
    assert "trecho de teste" in prompt
    assert "parte 2 de 5" in prompt


def test_montar_prompt_reduce_inclui_resumos():
    prompt = montar_prompt_reduce("resumo 1\n\nresumo 2")
    assert "resumo 1" in prompt
    assert "resumo 2" in prompt
    assert "consolida" in prompt.lower()


def test_prompts_preservam_fatos_e_evitem_invencoes():
    prompts = [
        montar_prompt("transcrição"),
        montar_prompt_map("trecho", 1, 2),
        montar_prompt_reduce("resumo"),
    ]
    for prompt in prompts:
        assert "Preserve nomes, empresas, números, datas e decisões" in prompt
        assert "Não invente informações" in prompt


def test_prompts_exigem_contexto_e_rastreabilidade():
    prompts = [
        montar_prompt("transcrição"),
        montar_prompt_map("trecho", 1, 2),
        montar_prompt_reduce("resumo"),
    ]
    for prompt in prompts:
        assert "contexto suficiente" in prompt.lower()
        assert "somente quando estiverem explicitamente" in prompt.lower()
        assert "não corrija" in prompt.lower()


def test_dividir_em_blocos_curto_retorna_um_bloco():
    transcricao = "**[00:00:00] SPEAKER_00:** fala curta"
    blocos = dividir_em_blocos(transcricao, bloco_min=10, overlap_min=2)
    assert len(blocos) == 1
    assert "fala curta" in blocos[0]


def test_dividir_em_blocos_longo_cria_varios_com_overlap():
    # 25 min de falas (1 fala por minuto)
    linhas = []
    for minuto in range(25):
        linhas.append(f"**[00:{minuto:02d}:00] SPEAKER_00:** fala do minuto {minuto}")
    transcricao = "\n".join(linhas)
    blocos = dividir_em_blocos(transcricao, bloco_min=10, overlap_min=2)
    # 25 min com blocos de 10 e overlap de 2: blocos [0-10], [8-18], [16-26] → 3 blocos
    assert len(blocos) == 3
    # Overlap: a fala do minuto 8 aparece no bloco 1 e no bloco 2
    assert "fala do minuto 8" in blocos[0]
    assert "fala do minuto 8" in blocos[1]
    # Última fala no último bloco
    assert "fala do minuto 24" in blocos[-1]


def test_dividir_em_blocos_vazio():
    assert dividir_em_blocos("") == []


def test_chamar_lmstudio_usa_api_openai_compatível(monkeypatch):
    chamadas = {}

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "notas geradas"}}]}

    def fake_post(url, json, headers, timeout):
        chamadas.update(url=url, json=json, headers=headers, timeout=timeout)
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    cfg = {"llm": {"active": "llm-studio", "providers": {"llm-studio": {
        "type": "openai", "base_url": "http://localhost:1234/v1", "model": "qwen3.5-35b-a3b",
        "connect_timeout_seconds": 30, "read_timeout_seconds": 1200,
    }}}}

    assert chamar_ollama(cfg, "resuma isto") == "notas geradas"
    assert chamadas["url"] == "http://localhost:1234/v1/chat/completions"
    assert chamadas["json"] == {
        "model": "qwen3.5-35b-a3b",
        "messages": [{"role": "user", "content": "resuma isto"}],
        "stream": False,
    }
    assert chamadas["headers"] == {}
    assert chamadas["timeout"] == (30, 1200)


def test_llama_cpp_usa_endpoint_openai_compatível(monkeypatch):
    chamadas = {}

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "notas llama.cpp"}}]}

    def fake_post(url, json, headers, timeout):
        chamadas.update(url=url, json=json, headers=headers, timeout=timeout)
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    cfg = {"llm": {"active": "llama-cpp", "providers": {"llama-cpp": {
        "type": "openai",
        "base_url": "http://100.87.71.48:18080/v1",
        "model": "gemma-4-26b-a4b-it-q4_k_m",
    }}}}

    assert chamar_ollama(cfg, "resuma isto") == "notas llama.cpp"
    assert chamadas["url"] == "http://100.87.71.48:18080/v1/chat/completions"
    assert chamadas["json"]["model"] == "gemma-4-26b-a4b-it-q4_k_m"
    assert chamadas["json"]["messages"] == [
        {"role": "user", "content": "resuma isto"}
    ]
    assert chamadas["headers"] == {}
    assert chamadas["timeout"] == (30, 1200)


def test_config_define_llama_cpp_profile():
    config_path = Path(__file__).resolve().parent.parent / "config.yaml"
    with config_path.open(encoding="utf-8") as arquivo:
        cfg = yaml.safe_load(arquivo)

    provider = cfg["llm"]["providers"]["llama-cpp"]
    assert provider["type"] == "openai"
    assert provider["base_url"] == "http://100.87.71.48:18080/v1"
    assert isinstance(provider["model"], str)
    assert provider["model"].strip()


def test_config_llm_studio_read_timeout_is_20_minutes():
    config_path = Path(__file__).resolve().parent.parent / "config.yaml"
    with config_path.open(encoding="utf-8") as arquivo:
        cfg = yaml.safe_load(arquivo)

    assert cfg["llm"]["active"] in cfg["llm"]["providers"]
    assert cfg["llm"]["providers"]["llm-studio"]["connect_timeout_seconds"] == 30
    assert cfg["llm"]["providers"]["llm-studio"]["read_timeout_seconds"] == 1200


def test_chamar_ollama_uses_20_minute_read_timeout_for_every_provider(monkeypatch):
    config_path = Path(__file__).resolve().parent.parent / "config.yaml"
    with config_path.open(encoding="utf-8") as arquivo:
        cfg = yaml.safe_load(arquivo)

    timeouts = []

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"content": "notas geradas"}}],
                "response": "notas geradas",
            }

    def fake_post(url, json, headers, timeout):
        timeouts.append(timeout)
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    for provider, profile in cfg["llm"]["providers"].items():
        env_name = profile.get("api_key_env")
        if env_name:
            monkeypatch.setenv(env_name, "test-key")
        cfg["llm"]["active"] = provider
        assert chamar_ollama(cfg, "resuma isto") == "notas geradas"

    assert len(timeouts) == len(cfg["llm"]["providers"])
    assert timeouts == [(30, 1200)] * len(cfg["llm"]["providers"])


def test_llama_cpp_encaminha_ids_alternativos_sem_alterar(monkeypatch):
    modelos_enviados = []

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "notas"}}]}

    def fake_post(url, json, headers, timeout):
        modelos_enviados.append(json["model"])
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    alternativos = [
        "gemma-4-26b-a4b-it-q4_k_m",
        "qwen3.5-35b-a3b-q4_k_m",
    ]
    cfg = {"llm": {"active": "llama-cpp", "providers": {"llama-cpp": {
        "type": "openai",
        "base_url": "http://100.87.71.48:18080/v1",
        "model": "",
    }}}}

    for model in alternativos:
        cfg["llm"]["providers"]["llama-cpp"]["model"] = model
        assert chamar_ollama(cfg, "resuma isto") == "notas"

    assert modelos_enviados == alternativos


def test_chamar_cloud_limita_tokens_da_resposta(monkeypatch):
    chamadas = {}

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "notas geradas"}}]}

    def fake_post(url, json, headers, timeout):
        chamadas.update(url=url, json=json, headers=headers, timeout=timeout)
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    monkeypatch.setenv("TEST_OLLAMA_KEY", "chave-de-teste")
    cfg = {
        "llm": {"active": "ollama-cloud", "providers": {"ollama-cloud": {
            "type": "openai", "base_url": "https://ollama.com/v1",
            "model": "glm-5.3-flash:cloud", "api_key_env": "TEST_OLLAMA_KEY",
            "max_tokens": 4096, "reasoning_effort": "low"
        }}}
    }

    assert chamar_ollama(cfg, "resuma isto") == "notas geradas"
    assert chamadas["json"]["max_tokens"] == 4096
    assert chamadas["json"]["reasoning_effort"] == "low"


def test_chamar_cloud_repete_quando_resposta_vazia(monkeypatch):
    respostas = iter([
        {"choices": [{"message": {"content": ""}}]},
        {"choices": [{"message": {"content": "notas após retry"}}]},
    ])
    chamadas = {"total": 0}

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return next(respostas)

    def fake_post(url, json, headers, timeout):
        chamadas["total"] += 1
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    monkeypatch.setenv("TEST_OLLAMA_KEY", "chave-de-teste")
    cfg = {
        "llm": {"active": "ollama-cloud", "providers": {"ollama-cloud": {
            "type": "openai", "base_url": "https://ollama.com/v1",
            "model": "glm-5.3-flash:cloud", "api_key_env": "TEST_OLLAMA_KEY", "retries": 3
        }}}
    }

    assert chamar_ollama(cfg, "resuma isto") == "notas após retry"
    assert chamadas["total"] == 2


def test_chamar_openrouter_usa_api_openai_compatível(monkeypatch):
    chamadas = {}

    class Resposta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "notas do openrouter"}}]}

    def fake_post(url, json, headers, timeout):
        chamadas.update(url=url, json=json, headers=headers, timeout=timeout)
        return Resposta()

    monkeypatch.setattr("notas.requests.post", fake_post)
    monkeypatch.setenv("TEST_OPENROUTER_KEY", "chave-de-teste")
    cfg = {
        "llm": {"active": "openrouter", "providers": {"openrouter": {
            "type": "openai", "base_url": "https://openrouter.ai/api/v1",
            "model": "openai/gpt-4o-mini", "api_key_env": "TEST_OPENROUTER_KEY",
            "max_tokens": 2048
        }}}
    }

    assert chamar_ollama(cfg, "resuma isto") == "notas do openrouter"
    assert chamadas["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert chamadas["json"]["model"] == "openai/gpt-4o-mini"
    assert chamadas["json"]["max_tokens"] == 2048
    assert chamadas["headers"] == {"Authorization": "Bearer chave-de-teste"}


def test_map_reduce_reaproveita_checkpoints_e_processa_so_faltantes(tmp_path, monkeypatch):
    linhas = [
        f"**[00:{minuto:02d}:00] SPEAKER_00:** fala do minuto {minuto}"
        for minuto in range(25)
    ]
    transcricao = "\n".join(linhas)
    checkpoint_dir = tmp_path / "_tmp"
    checkpoint_dir.mkdir()

    cfg = {"llm": {"active": "ollama-cloud", "providers": {"ollama-cloud": {
        "type": "openai", "model": "glm-5.3-flash:cloud"
    }}}}
    blocos = dividir_em_blocos(transcricao, bloco_min=10, overlap_min=2)
    # O primeiro mapa já foi concluído em uma execução anterior.
    chamadas = []
    monkeypatch.setattr(
        "notas.chamar_ollama",
        lambda cfg, prompt: chamadas.append(prompt) or "resumo novo",
    )
    # O nome do checkpoint é descoberto pela primeira execução; aqui simulamos
    # um checkpoint por meio do diretório padrão após a chamada de preparação.
    gerar_notas_map_reduce(cfg, transcricao, checkpoint_dir=checkpoint_dir)
    assert len(chamadas) == len(blocos) + 3

    chamadas.clear()
    checkpoints = sorted(checkpoint_dir.glob("*/map_01.md"))
    assert len(checkpoints) == 1
    checkpoints[0].write_text("resumo já salvo", encoding="utf-8")
    checkpoint_map_02 = checkpoints[0].with_name("map_02.md")
    checkpoint_map_02.write_text("", encoding="utf-8")
    for checkpoint_reduce in checkpoints[0].parent.glob("reduce_*.md"):
        checkpoint_reduce.unlink()
    gerar_notas_map_reduce(cfg, transcricao, checkpoint_dir=checkpoint_dir)
    assert len(chamadas) == 4  # mapa 2 ausente + 3 reduções


def test_map_reduce_divide_reduce_grande_em_grupos(monkeypatch):
    linhas = [
        f"**[00:{minuto:02d}:00] SPEAKER_00:** fala do minuto {minuto}"
        for minuto in range(40)
    ]
    transcricao = "\n".join(linhas)
    cfg = {"llm": {"active": "llm-studio", "providers": {"llm-studio": {
        "type": "openai", "model": "qwen3.5-35b-a3b"
    }}}}
    chamadas = []
    monkeypatch.setattr(
        "notas.chamar_ollama",
        lambda cfg, prompt: chamadas.append(prompt) or "resumo",
    )

    gerar_notas_map_reduce(cfg, transcricao)

    # 5 mapas + 3 reduções do primeiro nível + 2 do segundo + 1 final.
    assert len(chamadas) == 11


def test_write_notes_atomic_rejects_empty_text_and_preserves_existing_file(tmp_path):
    destination = tmp_path / "notas.md"
    destination.write_text("versão anterior", encoding="utf-8")

    import pytest

    with pytest.raises(ValueError, match="notas vazias"):
        _write_notes_atomic(destination, "  \n")
    assert destination.read_text(encoding="utf-8") == "versão anterior"


def test_write_notes_atomic_replaces_complete_text(tmp_path):
    destination = tmp_path / "notas.md"

    _write_notes_atomic(destination, "# notas\nconteúdo\n")

    assert destination.read_text(encoding="utf-8") == "# notas\nconteúdo\n"
    assert not list(tmp_path.glob("*.tmp"))


def test_normalizar_tabelas_separa_tabela_colada_do_texto_anterior():
    notas_md = (
        "4. **Plano de ação**\n"
        "| Ação | Responsável | Prazo |\n"
        "|---|---|---|\n"
        "| Enviar ata | Felipe | — |\n"
    )

    resultado = notas.normalizar_tabelas_markdown(notas_md)

    assert resultado == (
        "4. **Plano de ação**\n"
        "\n"
        "| Ação | Responsável | Prazo |\n"
        "|---|---|---|\n"
        "| Enviar ata | Felipe | — |\n"
    )


def test_normalizar_tabelas_insere_separador_quando_modelo_omite():
    notas_md = (
        "\n| Ação | Responsável | Prazo |\n"
        "| Enviar ata | Felipe | — |\n"
    )

    resultado = notas.normalizar_tabelas_markdown(notas_md)

    assert resultado == (
        "\n| Ação | Responsável | Prazo |\n"
        "|---|---|---|\n"
        "| Enviar ata | Felipe | — |\n"
    )


def test_normalizar_tabelas_alinha_linhas_com_colunas_divergentes():
    notas_md = (
        "\n| Ação | Responsável | Prazo |\n"
        "|---|---|---|\n"
        "| Enviar ata | Felipe |\n"
        "| Revisar | Ana | amanhã | sobrando |\n"
    )

    resultado = notas.normalizar_tabelas_markdown(notas_md)

    assert resultado == (
        "\n| Ação | Responsável | Prazo |\n"
        "|---|---|---|\n"
        "| Enviar ata | Felipe | — |\n"
        "| Revisar | Ana | amanhã / sobrando |\n"
    )


def test_prompts_exigem_tabela_de_plano_de_acao_com_linha_em_branco():
    exemplo = (
        "| Ação | Responsável | Prazo |\n"
        "|---|---|---|\n"
        "| Ação confirmada | Quem executa | Prazo citado ou — |"
    )

    for prompt in (
        montar_prompt("transcrição"),
        montar_prompt_map("trecho", 1, 2),
        montar_prompt_reduce("resumo"),
    ):
        assert exemplo in prompt
        assert "linha em branco" in prompt.lower()
        assert "exatamente três colunas" in prompt.lower()


def test_normalizar_tabelas_corrige_separador_com_colunas_erradas():
    notas_md = (
        "\n| Ação | Prazo |\n"
        "|---|---|---|\n"
        "| Enviar ata | — |\n"
    )

    resultado = notas.normalizar_tabelas_markdown(notas_md)

    assert resultado == (
        "\n| Ação | Prazo |\n"
        "|---|---|\n"
        "| Enviar ata | — |\n"
    )


def test_normalizar_tabelas_ignora_conteudo_dentro_de_bloco_de_codigo():
    texto = "```\n| a | b |\n|---|---|\n```\n"

    assert notas.normalizar_tabelas_markdown(texto) == texto


def test_main_grava_tabela_renderizavel_mesmo_colada_no_texto(tmp_path, monkeypatch):
    evento = tmp_path / "evento"
    transcricao_path = tmp_path / "transcricao.md"
    notas_path = tmp_path / "notas.md"
    mapa_path = tmp_path / "mapa.json"
    diarizacao_path = tmp_path / "diarizacao.json"
    review_path = _review_file(mapa_path.with_name("review.json"), {
        "SPEAKER_01": {"kind": "participant", "name": "Ana"},
    }, diarizacao_path)
    transcricao_path.write_text("**[00:00:00] SPEAKER_01:** fala\n", encoding="utf-8")

    monkeypatch.setattr("notas.load_config", lambda: {})
    monkeypatch.setattr(
        "notas.audio_paths",
        lambda _: {
            "evento": evento,
            "transcricao_md": transcricao_path,
            "notas_md": notas_path,
            "mapa_voz_json": mapa_path,
            "speaker_review_json": review_path,
            "diarizacao_fundida_json": diarizacao_path,
        },
    )
    monkeypatch.setattr(
        "notas.gerar_notas_map_reduce",
        lambda *args, **kwargs: (
            "4. **Plano de ação**\n"
            "| Ação | Responsável | Prazo |\n"
            "|---|---|---|\n"
            "| Enviar ata | Felipe | — |"
        ),
    )

    main("evento")

    conteudo = notas_path.read_text(encoding="utf-8")
    assert "4. **Plano de ação**\n\n| Ação | Responsável | Prazo |" in conteudo


def test_main_model_override_only_changes_in_memory_config(tmp_path, monkeypatch):
    config_path = Path(__file__).resolve().parent.parent / "config.yaml"
    original_config = config_path.read_bytes()
    transcricao_path = tmp_path / "transcricao.md"
    notas_path = tmp_path / "notas.md"
    mapa_path = tmp_path / "mapa.json"
    diarizacao_path = tmp_path / "diarizacao.json"
    review_path = _review_file(
        mapa_path.with_name("review.json"), {}, diarizacao_path
    )
    transcricao_path.write_text("transcrição de teste", encoding="utf-8")
    cfg = {
        "llm": {
            "active": "llama-cpp",
            "providers": {"llama-cpp": {"model": "modelo-padrao"}},
        }
    }
    monkeypatch.setattr("notas.load_config", lambda: cfg)
    monkeypatch.setattr(
        "notas.audio_paths",
        lambda _: {
            "evento": tmp_path,
            "transcricao_md": transcricao_path,
            "notas_md": notas_path,
            "mapa_voz_json": mapa_path,
            "speaker_review_json": review_path,
            "diarizacao_fundida_json": diarizacao_path,
        },
    )
    modelos_usados = []
    monkeypatch.setattr(
        "notas.gerar_notas_map_reduce",
        lambda cfg, transcricao, checkpoint_dir: modelos_usados.append(cfg["llm"]["providers"]["llama-cpp"]["model"]) or "# Notas",
    )

    main("evento", model_override="gemma-4-26b-a4b-it-q4_k_m")

    assert modelos_usados == ["gemma-4-26b-a4b-it-q4_k_m"]
    assert config_path.read_bytes() == original_config
    assert notas_path.read_text(encoding="utf-8") == (
        "# Notas — evento\n\n"
        "## Participantes\n\n"
        "- Não foi possível identificar os participantes pela transcrição.\n"
        "\n# Notas\n"
    )


def test_main_monta_participantes_a_partir_da_transcricao(tmp_path, monkeypatch):
    evento = tmp_path / "evento"
    transcricao_path = tmp_path / "transcricao.md"
    notas_path = tmp_path / "notas.md"
    mapa_path = tmp_path / "mapa.json"
    diarizacao_path = tmp_path / "diarizacao.json"
    review_path = _review_file(mapa_path.with_name("review.json"), {
        "SPEAKER_00": {"kind": "participant", "name": "Felipe Armel"},
        "SPEAKER_01": {"kind": "participant", "name": "Ana"},
    }, diarizacao_path)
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
            "speaker_review_json": review_path,
            "diarizacao_fundida_json": diarizacao_path,
        },
    )
    monkeypatch.setattr("notas.gerar_notas_map_reduce", lambda *a, **k: "## Resumo executivo\n\nResumo.")

    main("evento")

    conteudo = notas_path.read_text(encoding="utf-8")
    assert conteudo.startswith("# Notas — evento\n\n## Participantes")
    assert "- Felipe Armel (SPEAKER_00)\n- Ana (SPEAKER_01)" in conteudo
    assert "(microfone)" not in conteudo


def test_main_rejects_control_characters_in_model_override(monkeypatch):
    monkeypatch.setattr(
        "notas.load_config",
        lambda: {"llm": {"active": "llama-cpp", "providers": {"llama-cpp": {"model": "padrao"}}}},
    )

    import pytest

    with pytest.raises(ValueError, match="identificador de modelo inválido"):
        main("evento", model_override="modelo\ninjetado")
