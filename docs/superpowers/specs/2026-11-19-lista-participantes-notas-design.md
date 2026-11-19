# Lista de participantes nas notas e versão Word — Design

## Objetivo

Padronizar uma lista de participantes no início de todas as notas Markdown geradas pelo pipeline e permitir uma versão Word em que os participantes possam ser identificados com clareza quando Felipe pedir e fornecer ou confirmar os nomes. Para a gravação `2026_11_17_20_10_ralfton_-_checkpoint`, Felipe Armel informou que os participantes foram Felipe e Rodrigo; Rodrigo tem sotaque espanhol.

## Comportamento padrão do Markdown

- A nota começa com `## Participantes`, antes do resumo executivo.
- Se a gravação contiver captura de microfone (`*_mic.pcm` válido), incluir `Felipe Armel (microfone)`.
- Para os demais participantes, listar os rótulos diarizados encontrados (`SPEAKER_XX`) sem tentar inferir nomes ou associá-los a uma pessoa.
- Se não houver evidência confiável de captura do microfone, não presumir que Felipe participou.
- A seção existe mesmo quando não for possível enumerar participantes; nesse caso, registrar que não foi possível identificá-los.
- A aplicação ao evento atual acrescenta a seção à nota Markdown existente sem reescrever seu conteúdo restante.

## DOCX e identificação assistida

- Gerar um `.docx` novo na pasta `notas/`, sem sobrescrever o Markdown nem outro arquivo existente.
- O DOCX começa com a lista de participantes; quando solicitado, pode usar nomes informados ou confirmados por Felipe.
- Para este evento, listar Felipe Armel e Rodrigo com base na informação do usuário. O sotaque espanhol pode ser anotado como observação, mas não será usado sozinho para atrelar uma pessoa a um rótulo diarizado.
- Manter rótulos `SPEAKER_XX` no corpo e na tabela de ações, a menos que Felipe confirme o mapeamento. Não inventar identidades ou responsáveis.
- Preservar a estrutura da nota: resumo executivo, tópicos principais, decisões tomadas e plano de ação.

## Arquitetura e escopo

- Adicionar a seção de participantes no ponto de composição da nota final em `scripts/notas.py`, aplicando-a tanto à geração de trecho único quanto à consolidação map-reduce.
- Determinar os rótulos existentes a partir da transcrição diarizada correspondente e a presença de microfone a partir do arquivo bruto de microfone do evento.
- Atualizar ou criar testes para presença/ausência do microfone, rótulos desconhecidos, posicionamento da seção e os dois caminhos de geração.
- Usar o fluxo/skill canônico `.opencode/skills/gerar-nota-docx-identificada/SKILL.md` para a criação Word assistida, respeitando os arquivos de trabalho já existentes nessa pasta.
- Atualizar somente o Markdown deste evento de forma cirúrgica e criar um DOCX derivado. Não alterar os rótulos de falante nas notas ou na transcrição sem confirmação.

## Validação

- Executar os testes específicos de notas e os testes do pipeline previstos pelo projeto.
- Conferir que uma nota gerada sempre começa com a seção de participantes e que o resultado permanece Markdown válido.
- Validar que o DOCX contém a lista no início e preserva as seções, conteúdo e tabela de ações.
- Confirmar que os artefatos existentes não foram sobrescritos.
