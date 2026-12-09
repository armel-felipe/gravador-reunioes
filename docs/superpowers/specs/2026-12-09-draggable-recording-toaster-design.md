# Toaster de gravação reposicionável — design

## Contexto

O complemento injeta `#gravador-toaster` na aba que está sendo gravada. Hoje o
controle fica fixo no canto inferior direito e mostra o tempo, um indicador de
gravação e o botão **Parar**. O início e a recuperação do timer dependem do
`startTime` enviado pelo background; mover o componente não pode reiniciar esse
relógio nem alterar o ciclo da gravação.

O usuário relatou que o toaster não está visível durante uma gravação. A sessão
atual deve continuar intacta: não recarregar a extensão, reiniciar o servidor,
parar a captura nem interagir com a aba enquanto ela estiver gravando.

## Objetivos

- Iniciar o toaster no centro da parte superior da viewport quando ainda não
  houver posição salva.
- Permitir reposicionamento livre por uma alça dedicada, sem interceptar o
  botão **Parar**.
- Salvar a posição escolhida para gravações e abas futuras.
- Manter o timer baseado no horário original e preservar o comportamento atual
  de mostrar, ocultar e parar a gravação.
- Diagnosticar a ausência relatada do toaster com uma reprodução e evidência
  próprias, sem atribuir a causa ao servidor por suposição.

## Fora de escopo

- Alterar a captura, o processamento de áudio, o controle Native Messaging ou o
  servidor.
- Mudar o significado ou a confirmação do botão **Parar**.
- Fazer alterações ou recarregar a extensão enquanto a gravação atual estiver
  ativa.
- Persistir uma posição diferente por site; a preferência é global para o
  usuário.

## Experiência e interação

- Primeiro uso: toast horizontal, centralizado no topo com margem segura.
- A posição salva prevalece nas gravações seguintes.
- Uma alça visível e focável inicia o arraste. O gesto não começa sobre
  **Parar** nem sobre outro controle.
- O arraste usa Pointer Events e captura do ponteiro para continuar mesmo se o
  cursor sair da alça; a seleção de texto da página não deve ser iniciada pelo
  gesto.
- A alça também oferece operação por teclado com setas, movimento em passos
  pequenos e indicação acessível do seu propósito.
- A posição é limitada à viewport. Após redimensionar a janela, o toaster
  permanece inteiramente visível.
- Mostrar, ocultar, reabrir a página e mover o toaster não alteram `startTime`.

## Arquitetura e persistência

- Manter a implementação no content script do toaster; não criar uma segunda
  janela ou superfície.
- Usar `chrome.storage.local` para persistir coordenadas normalizadas em
  relação à viewport, permitindo restaurar uma posição aproximada em
  resoluções diferentes.
- Na criação, calcular o centro superior como padrão. Ao carregar uma posição
  salva, converter as coordenadas para pixels usando as dimensões atuais e
  limitar o retângulo do toaster à área visível.
- Atualizar a preferência durante ou ao final do arraste sem bloquear a
  interação. Uma falha ao persistir mantém a posição corrente nesta sessão e
  não interfere na gravação.
- Continuar usando as mensagens `toaster:show` e `toaster:hide` e a recuperação
  de estado atual do background.

## Diagnóstico da ausência atual

Quando a gravação terminar, seguir o fluxo entre background, injeção/envio de
mensagem e content script para identificar por que o toaster não apareceu.
Reproduzir o cenário em uma aba de teste ou fixture segura, registrar se
`toaster:show` chega e verificar estados de página/recarga. Corrigir a causa
somente após evidência; não alterar nem recarregar a extensão na sessão ativa.

## Critérios de aceitação e testes

- Sem posição salva, o toaster aparece centralizado no topo após `toaster:show`.
- Uma posição arrastada é restaurada após ocultar/reinjetar o toaster e em outra
  gravação/aba.
- Coordenadas restauradas continuam visíveis após mudanças de tamanho da
  viewport, inclusive quando a janela fica menor que o toaster.
- Arrastar pela alça não dispara **Parar**, não seleciona texto da página e
  não altera o timer; clicar em **Parar** continua funcionando.
- Teclas de seta reposicionam a alça/toaster e persistem a posição.
- `toaster:hide`, recuperação de gravação ativa e limpeza de contextos órfãos
  continuam funcionando.
- Testes determinísticos cobrem movimento, persistência, limites de viewport e
  estabilidade de `startTime`.
- A validação visual interativa no Chrome ocorre somente depois que o usuário
  confirmar que a gravação atual terminou; nenhuma etapa de teste deve
  interromper ou parar a gravação em andamento.
