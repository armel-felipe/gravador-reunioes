# Diarização conservadora Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Evitar fusões indevidas de participantes, mantendo a capacidade de unir rótulos duplicados com evidência consistente e auditável.

**Architecture:** Alterar a fusão em `scripts/fundir.py` para usar agrupamento conservador completo, sem encadeamento por pares limítrofes. Exigir confiança mínima para absorver fragmentos curtos. Persistir um relatório separado das decisões, sem mudar o contrato dos JSONs atuais de diarização e fragmentos.

**Tech Stack:** Python 3.9, NumPy, PyTorch, PyYAML, pytest.

## Global Constraints

- Priorizar não fundir pessoas diferentes, aceitando que alguns rótulos duplicados possam permanecer para revisão.
- Não usar contagem mínima ou máxima de falantes como substituto da evidência de identidade.
- Uma gravação genuinamente monofalante continua podendo resultar em um único rótulo.
- Rótulos sem embedding, embeddings inválidos e similaridades não finitas não podem provocar fusão automática.
- Preservar os formatos existentes de `*_diarizacao_fundida.json` e `*_fragmentos.json`.
- Alterar apenas as chaves de configuração da diarização necessárias; preservar mudanças de usuário em outros providers e campos de `config.yaml`.

---

## File Structure

- `scripts/fundir.py` — cálculo de similaridade, agrupamento conservador, absorção segura de fragmentos e registro das decisões.
- `scripts/test_fundir.py` — testes unitários determinísticos para fusão, fragmentos, entradas inválidas e regressão de encadeamento.
- `scripts/common.py` — caminho do relatório auditável por evento.
- `scripts/test_common.py` — teste do novo caminho retornado por `audio_paths`.
- `config.yaml` — limiar conservador explícito para fusão na seção `diarizacao`; não alterar providers nem outros campos.

## Task 1: Trocar fusão transitiva por agrupamento completo conservador

**Files:**
- Modify: `scripts/fundir.py`
- Test: `scripts/test_fundir.py`

**Interfaces:**
- Preserve `fundir_por_similaridade(embeddings: dict, por_speaker: dict, limiar: float) -> dict`.
- Add `fundir_por_similaridade_com_auditoria(embeddings: dict, por_speaker: dict, limiar: float) -> tuple[dict, list]`.
- O novo helper retorna `(mapa_original_para_representante, decisoes)`. Cada decisão contém `tipo`, `origens`, score de similaridade e `limiar`; decisões de fusão incluem também `representante`. Tipos: `fundidos` e `mantidos_baixa_confianca`.
- `fundir_por_similaridade` permanece como wrapper compatível que devolve apenas o mapa.

- [ ] **Step 1: Adicionar teste RED para cadeia de similaridades**

Acrescentar em `scripts/test_fundir.py` um teste usando vetores unitários a 0°, 35° e 70°. Com limiar `0.8`, A–B e B–C ultrapassam o limiar, mas A–C não. O resultado deve conter dois clusters, nunca um só:

```python
def test_fusao_completa_nao_encadeia_pares_limitrofes():
    from fundir import fundir_por_similaridade_com_auditoria

    def vetor(graus):
        rad = np.deg2rad(graus)
        return np.array([np.cos(rad), np.sin(rad)])

    embeddings = {
        "A": vetor(0),
        "B": vetor(35),
        "C": vetor(70),
    }
    por_speaker = {
        speaker: [{"start": 0.0, "end": 10.0, "speaker": speaker}]
        for speaker in embeddings
    }

    mapa, decisoes = fundir_por_similaridade_com_auditoria(
        embeddings, por_speaker, limiar=0.8
    )

    assert len(set(mapa.values())) == 2
    assert mapa["A"] == mapa["B"] or mapa["B"] == mapa["C"]
    assert mapa["A"] != mapa["C"]
    assert any(decisao["tipo"] == "fundidos" for decisao in decisoes)
    assert any(
        decisao["tipo"] == "mantidos_baixa_confianca"
        and decisao["origens"] == ["A", "C"]
        for decisao in decisoes
    )
```

- [ ] **Step 2: Rodar o teste e confirmar a falha**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py::test_fusao_completa_nao_encadeia_pares_limitrofes -q`

Expected: FAIL inicialmente, porque o helper com auditoria ainda não existe.

- [ ] **Step 3: Implementar fusão aglomerativa complete-link**

Implementar `fundir_por_similaridade_com_auditoria` em `scripts/fundir.py`. Inicializar clusters individuais para todos os rótulos em `por_speaker`, inclusive os que não têm embedding. Para cada par de clusters candidatos, calcular o menor produto escalar entre todos os pares de embeddings cruzados. Só considerar o par quando todas essas similaridades forem finitas e `>= limiar`. Fundir primeiro o par elegível com maior similaridade mínima; desempatar deterministicamente pela tupla ordenada dos rótulos. Repetir até não haver pares elegíveis.

Escolher como representante o rótulo de maior duração total de fala no cluster; desempatar lexicograficamente. Registrar decisões de fusão e, ao final, todos os pares de rótulos que ficaram em clusters diferentes porque sua similaridade foi inferior ao limiar. Validar embeddings como vetores finitos de norma positiva; embeddings inválidos ficam sem fusão e são registrados como preservados por baixa confiança. Não permitir que rótulos sem embedding sejam fundidos. Manter `fundir_por_similaridade` como wrapper compatível para os testes e chamadas existentes.

- [ ] **Step 4: Adicionar teste para duplicatas com evidência forte**

Acrescentar um teste com dois rótulos de embeddings idênticos e um terceiro ortogonal. Usar limiar `0.85`; os dois primeiros devem compartilhar representante, o terceiro deve permanecer separado, e a decisão deve incluir os dois rótulos originais e similaridade mínima `1.0`.

- [ ] **Step 5: Rodar os testes focados de fusão**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`

Expected: PASS para os testes antigos e novos.

- [ ] **Step 6: Commit**

```bash
git add scripts/fundir.py scripts/test_fundir.py
git commit -m "fix: evitar fusao transitiva de falantes"
```

## Task 2: Exigir confiança mínima na absorção de fragmentos

**Files:**
- Modify: `scripts/fundir.py`
- Test: `scripts/test_fundir.py`

**Interfaces:**
- Extend `absorver_fragmentos` com argumento nomeado `limiar_similaridade: float = 0.85`.
- Preservar seu retorno `(mapa, decisoes)`.
- Para fragmentos sem similaridade elegível, manter identidade e não registrar absorção.

- [ ] **Step 1: Adicionar teste RED para fragmento sem confiança suficiente**

Adicionar teste onde o fragmento curto tem similaridade `0.6` com seu único destino, com limiar `0.85`. O fragmento deve continuar em seu próprio cluster e a lista de absorções deve ser vazia:

```python
def test_fragmento_sem_confianca_suficiente_permanece_separado():
    from fundir import absorver_fragmentos

    diarizacao = [
        {"start": 0.0, "end": 120.0, "speaker": "SPEAKER_00"},
        {"start": 120.0, "end": 125.0, "speaker": "SPEAKER_01"},
    ]
    embeddings = {
        "SPEAKER_00": _vetor("x"),
        "SPEAKER_01": np.array([0.6, 0.8]),
    }
    por_speaker = {
        speaker: [segmento for segmento in diarizacao if segmento["speaker"] == speaker]
        for speaker in embeddings
    }

    mapa, decisoes = absorver_fragmentos(
        embeddings, por_speaker, limite_segundos=60.0, limiar_similaridade=0.85
    )

    assert mapa["SPEAKER_01"] == "SPEAKER_01"
    assert decisoes == []
```

- [ ] **Step 2: Rodar o teste e confirmar a falha**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py::test_fragmento_sem_confianca_suficiente_permanece_separado -q`

Expected: FAIL inicialmente, porque a função atual absorve no destino mais parecido sem limiar mínimo.

- [ ] **Step 3: Implementar limiar absoluto e validação de similaridade**

Em `absorver_fragmentos`, ignorar destinos sem embedding, similaridades não finitas e scores abaixo de `limiar_similaridade`. Se não houver destino elegível, preservar o fragmento. Ao absorver, acrescentar à decisão o limiar usado e o tipo `absorção_fragmento`, mantendo os campos atuais `fragmento`, `absorvido_em`, `similaridade` e `duracao_s`.

- [ ] **Step 4: Cobrir absorção válida e entradas inválidas**

Manter o teste atual de absorção com score `0.9` e ajustá-lo para passar explicitamente `limiar_similaridade=0.85`. Adicionar testes para embedding de norma zero/não finito e para fragmento sem embedding: ambos permanecem separados sem exceção.

- [ ] **Step 5: Rodar os testes focados de fusão**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add scripts/fundir.py scripts/test_fundir.py
git commit -m "fix: exigir confianca para absorver fragmentos"
```

## Task 3: Persistir auditoria, aplicar configuração conservadora e validar o pipeline

**Files:**
- Modify: `scripts/common.py`
- Modify: `scripts/fundir.py`
- Modify: `config.yaml:15-21`
- Create: `scripts/test_common.py`
- Test: `scripts/test_fundir.py`

**Interfaces:**
- `audio_paths(nome_base)` passa a retornar `fusao_json`, caminho `transcricoes/_tmp/<nome_base>_fusao.json`.
- O novo relatório `*_fusao.json` é um objeto JSON com `speakers_antes`, `speakers_depois`, `limiar_fusao`, `limiar_fragmento`, `decisoes_fusao`, `decisoes_fragmentos` e `mantidos_por_baixa_confianca`. `decisoes_fusao` distingue pares fundidos dos preservados por baixa confiança.
- `*_diarizacao_fundida.json` e `*_fragmentos.json` mantêm seu formato atual.

- [ ] **Step 1: Criar teste RED para o caminho de auditoria**

Criar `scripts/test_common.py`, importar `audio_paths` e verificar que a chave `fusao_json` resolve para:

```python
import common
from pathlib import Path

def test_audio_paths_inclui_relatorio_fusao(monkeypatch):
    nome_base = "2026_12_06_teste"
    monkeypatch.setattr(
        common,
        "load_config",
        lambda: {"caminhos": {"material_dir": "99_material"}},
    )

    paths = common.audio_paths(nome_base)

    assert paths["fusao_json"] == (
        Path("99_material") / nome_base / "transcricoes" / "_tmp"
        / f"{nome_base}_fusao.json"
    )
```

O teste não deve ler nem criar arquivos dentro de `99_material`.

- [ ] **Step 2: Rodar o teste e confirmar a falha**

Run: `.venv/bin/python -m pytest scripts/test_common.py -q`

Expected: FAIL porque `audio_paths` ainda não retorna `fusao_json`.

- [ ] **Step 3: Adicionar o caminho sem alterar os existentes**

Adicionar `fusao_json` ao dicionário retornado em `scripts/common.py`. Não renomear nem remover as chaves atuais.

- [ ] **Step 4: Persistir relatório completo das decisões**

Em `fundir_por_embedding`, usar o helper com auditoria e enviar o limiar configurado para a absorção de fragmentos. Em `main`, persistir `*_fusao.json` com contagens, limiares, decisões de fusão, decisões de absorção e rótulos mantidos por baixa confiança. Preservar `*_fragmentos.json` como a lista atual de decisões de absorção. Imprimir uma linha de resumo com contagem inicial/final e destacar redução acentuada, sem bloquear gravações monofalantes.

- [ ] **Step 5: Atualizar a configuração central**

Alterar somente `diarizacao.limiar_fusao` em `config.yaml` para `0.85`, alinhando o valor explícito com o default conservador do código. Não editar `llm`, providers, endpoint, modelos ou quaisquer outras configurações existentes.

- [ ] **Step 6: Adicionar testes para relatório e regressão multi-speaker**

Adicionar testes determinísticos que confirmem que:

1. o relatório registra contagens, limiares e as duas classes de decisão;
2. rótulos preservados por baixa confiança aparecem no relatório;
3. uma matriz com vários rótulos sem similaridade suficiente permanece com mais de um rótulo;
4. não existe regra que force um número mínimo de falantes.

- [ ] **Step 7: Executar verificação focada e suíte do projeto**

Run: `.venv/bin/python -m pytest scripts/test_fundir.py scripts/test_common.py -q`

Expected: PASS.

Run: `.venv/bin/python -m pytest scripts/ server/ native_host/ -v`

Expected: todos os testes PASS.

Run: `node --test extension/*.test.js`

Expected: todos os testes PASS.

- [ ] **Step 8: Commit**

```bash
git add scripts/common.py scripts/fundir.py scripts/test_common.py scripts/test_fundir.py config.yaml
git commit -m "feat: auditar decisoes da diarizacao"
```
