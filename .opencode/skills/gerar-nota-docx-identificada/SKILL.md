---
name: gerar-nota-docx-identificada
description: "Use when Felipe asks for a meeting note or recording summary as a Word/DOCX file, especially to identify SPEAKER_x labels, add the participant list, or replace speaker labels with names in action-item owners."
---

# Gerar nota DOCX com participantes identificados

Gere uma cópia Word de uma nota de reunião, identificando speakers com evidências e colocando os participantes no início. A fonte Markdown é preservada. Atribuição incorreta de uma fala ou de uma ação é pior do que deixar um `SPEAKER_x` sem resolver.

## Fluxo

1. **Defina a nota de origem.** Se Felipe indicar evento, use `99_material/<evento>/notas/<evento>.md`. Se disser “a nota de ontem”, “a última nota” ou equivalente, liste as notas candidatas e confirme quando houver mais de uma plausível. Verifique se existe a transcrição correspondente em `transcricoes/`.
2. **Identifique participantes sob demanda.** Use nomes e pistas que Felipe fornecer na solicitação como confirmados; não repita perguntas já respondidas nem exija que todos os rótulos sejam associados a nomes. Ao criar DOCX ou quando Felipe pedir identificação, apresente a lista de participantes e os mapeamentos provisórios que forem relevantes. Peça confirmação apenas quando houver ambiguidade que afete um nome ou atribuição; se não houver confirmação, mantenha o rótulo `SPEAKER_x`. Uma lista com nomes confirmados pode coexistir com rótulos ainda não identificados.
3. **Monte um mapa de identidades com evidências.** Cruze a nota, a transcrição diarizada e o contexto das falas (nomes citados, apresentação, função, continuidade da conversa). Normalize variações de escrita (`SPEAKER_00`, `Speaker 00`, `speaker_00`) para o mesmo identificador e registre internamente `SPEAKER_x → nome` e o grau de confiança. Contexto sugere identidade, mas não prova; não use apenas o gênero, sotaque ou tema para atribuir um nome.
4. **Use o microfone para identificar a participação de Felipe, não para adivinhar rótulos.** A lista padrão das notas inclui `Felipe Armel (microfone)` quando há um arquivo `*_mic.pcm` válido. A diarização padrão usa o WAV mixado; portanto, a mera presença do arquivo não prova qual `SPEAKER_x` corresponde a Felipe. Só aplique o nome a um rótulo de fala se a correlação temporal/voz for suficientemente clara. Se os brutos não existirem, não associe Felipe a um rótulo por suposição.
5. **Gere a cópia DOCX.** Siga a estrutura e o estilo da nota. Se houver um DOCX anterior do mesmo evento, use-o como referência visual. Caso contrário, produza uma hierarquia simples de título, subtítulo/data, cabeçalhos e listas, preservando tabelas — sobretudo o plano de ação. Insira `Participantes` logo após o título/data e antes do resumo. Liste cada pessoa pelo nome e, entre parênteses, o rótulo original quando conhecido (ex.: `Felipe Armel (SPEAKER_02)`).
6. **Substitua os rótulos resolvidos em todo o documento**, incluindo resumo, tópicos, decisões e coluna `Responsável` do plano de ação. Preserve a redação e os prazos. Em ações compartilhadas, substitua cada speaker conhecido e mantenha o sentido (“Felipe Armel / Rodrigo”); não converta `Ambos` em nomes se não estiver claro quem são.
7. **Salve a cópia sem tocar na fonte.** Use o diretório `notas/` do evento e um nome que diferencie a versão, preferencialmente `<evento>_identificada.docx`. Não altere a nota Markdown ao gerar o DOCX, a menos que Felipe também peça explicitamente essa atualização. Nunca sobrescreva `.md` ou `.docx` existente. Se o nome de saída já existir, escolha um sufixo novo ou confirme com Felipe.
8. **Valide e reporte.** Reabra/extrair o texto do DOCX gerado e confirme: participantes aparecem no início; todas as ocorrências dos rótulos mapeados foram substituídas; responsáveis não permanecem como `Speaker 00`/`SPEAKER_01` quando foram resolvidos; ações, prazos e tabelas foram mantidos; fonte original continua intacta. Informe o caminho do DOCX e liste qualquer speaker que permaneceu sem identificação e por quê.

## Uso de microfone durante a gravação

Para que a voz de Felipe possa ser capturada, o microfone precisa estar habilitado e a permissão do Chrome precisa ser aceita ao iniciar a gravação. Esta skill não muda permissões do sistema, não liga o microfone remotamente e não presume que uma gravação antiga tenha canal de microfone utilizável.

## Ferramentas

- Para criar ou inspecionar `.docx`, use a skill `docx` quando estiver disponível e uma biblioteca DOCX instalada (por exemplo, `python-docx`).
- Use a transcrição diarizada como texto de referência; o DOCX é uma versão derivada, não uma nova transcrição.
- A geração de DOCX não altera a nota Markdown nem os arquivos de áudio/transcrição; quando Felipe pedir a atualização do `.md`, faça somente a alteração solicitada.

## Casos que exigem confirmação

- Dois nomes encaixam igualmente no mesmo speaker.
- A nota e a transcrição contradizem o nome informado.
- Ação atribuída a uma pessoa não pode ser vinculada com segurança ao speaker correto.
- Ausência de áudio bruto, ou fala no canal `mic` que não possa ser correlacionada com um speaker diarizado.

Nesses casos, peça a confirmação específica. Se Felipe preferir não responder, mantenha o rótulo original em vez de inventar uma identidade.
