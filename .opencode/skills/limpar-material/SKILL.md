---
name: limpar-material
description: Use when the user asks to clean old meeting audio, says "limpa o material" or "limpa os áudios antigos", or when running the daily 08:00 cleanup.
---

# Limpar Material

## Quando usar
Quando o usuário pedir para limpar o material, ou via automação diária.

## Passos

1. Rodar da raiz do projeto:
   ```bash
   .venv/bin/python scripts/05_limpar.py
   ```

2. A rotina lê `limpeza.dias_retencao_audio` do `config.yaml`. Usa a modificação do WAV mais recente e só remove `99_material/<evento>/audio/` se o áudio exceder esse limite, a transcrição diarizada e as notas finais forem válidas e não houver job ativo nem evento aguardando revisão de falantes.

3. Nunca remova transcrições, notas ou outros arquivos fora de `audio/`. A rotina registra o áudio como removido sem alterar o status do processamento. Previews temporários que estejam fora de `audio/` permanecem preservados.

4. Informe quantos arquivos foram removidos. Não estime espaço liberado sem medir; para comparar o espaço usado, consulte `du -sh 99_material` antes e depois.

O painel também oferece uma limpeza manual: o limite vem inicialmente do `config.yaml`, uma alteração vale apenas para aquela execução, e a interface pede confirmação e mostra removidos/preservados. A limpeza do painel compartilha os mesmos critérios desta skill e não substitui o comando acima quando a pessoa pedir a execução pelo chat.
