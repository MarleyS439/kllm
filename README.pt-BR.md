<div align="center">
  <img src="data/io.github.marleys439.kllm.svg" width="96" height="96" alt="Ícone do KLLM" />
  <h1>KLLM</h1>
  <p><strong>Converse com modelos de IA que rodam no seu próprio computador, direto do KDE Plasma</strong></p>
  <p>
    <img src="https://img.shields.io/badge/Desktop-KDE%20Plasma%206-1D99F3.svg" alt="KDE Plasma 6" />
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/Qt-PySide6-41CD52.svg" alt="PySide6" />
    <img src="https://img.shields.io/badge/Motores-Ollama%20%7C%20Llamafile-555555.svg" alt="Ollama e Llamafile" />
    <a href="LICENSE"><img src="https://img.shields.io/badge/Licen%C3%A7a-Propriet%C3%A1ria%2C%20uso%20gratuito-lightgrey.svg" alt="Licença: proprietária, uso gratuito" /></a>
  </p>
  <p>
    <a href="https://marleys439.github.io/kllm/"><strong>Site</strong></a> ·
    <a href="#instalação"><strong>Instalação</strong></a> ·
    <a href="README.md">English</a> ·
    <a href="https://marleys439.github.io/">Mais apps</a>
  </p>
</div>

---

O **KLLM** é um cliente de chat nativo do **KDE Plasma** (**Python / PySide6 / Breeze**) para modelos de IA locais servidos pelo **[Ollama](https://ollama.com)** ou por um **[llamafile](https://github.com/Mozilla-Ocho/llamafile)** e, se você quiser, modelos online do Gemini, do Cloudflare Workers AI ou de qualquer API compatível com a OpenAI. As respostas aparecem enquanto são escritas, o código vem destacado e pronto para copiar, e suas conversas ficam salvas apenas no seu computador.

A interface segue o idioma do sistema: **inglês** ou **português do Brasil**.

## Capturas de tela

<p align="center">
  <img src="docs/screenshots/chat.png" width="49%" alt="Conversa com um modelo local, com um bloco de código destacado" />
  <img src="docs/screenshots/chat-dark.png" width="49%" alt="A mesma conversa no Breeze Escuro" />
  <img src="docs/screenshots/parameters.png" width="49%" alt="Parâmetros do modelo, conexões e prompt de sistema" />
  <img src="docs/screenshots/parameters-dark.png" width="49%" alt="Parâmetros do modelo no Breeze Escuro" />
</p>

## Instalação

```bash
curl -fsSL https://raw.githubusercontent.com/MarleyS439/kllm/main/install.sh | bash
```

O instalador vale só para o usuário atual e nunca executa `sudo`. Ele mostra o que vai fazer e pede confirmação antes. Copia o aplicativo para `~/.local/lib/kllm`, cria o comando `kllm` em `~/.local/bin` e adiciona a entrada no menu, o ícone, os metadados AppStream e as traduções compiladas em `~/.local/share`. Executá-lo de novo atualiza o KLLM no mesmo lugar.

Se faltar Python 3.10+, PySide6, requests ou Pygments, ele mostra o comando exato para a sua distribuição (Arch e derivadas, Debian/Ubuntu, Fedora, openSUSE) e para. Por exemplo, no Arch:

```bash
sudo pacman -S --needed pyside6 python-requests python-pygments
```

Opções (depois de `| bash -s --`, ou com `./install.sh` a partir do repositório):

| Opção | O que faz |
| --- | --- |
| `--dry-run` | Mostra o que seria feito, sem alterar nada |
| `--yes` | Não pede confirmação |
| `--uninstall` | Remove o KLLM; suas conversas e configurações são mantidas |
| `--venv` | Instala os pacotes Python que faltam num ambiente virtual próprio, em vez de pedir pacotes do sistema (o PySide6 do PyPI pode não usar o estilo Breeze) |
| `--prefix DIR` | Instala em `DIR` em vez de `~/.local` |

**Você também precisa de um servidor de modelos.** O KLLM conversa com o [Ollama](https://ollama.com/download) (no Arch: `sudo pacman -S ollama && sudo systemctl enable --now ollama`, depois, por exemplo, `ollama pull qwen2.5:3b-instruct`) ou com um [llamafile](https://github.com/Mozilla-Ocho/llamafile).

## Recursos

1. **Motores**
   * *Ollama:* lista os modelos instalados com tamanho, número de parâmetros e se raciocinam ou enxergam imagens, e recebe as respostas em streaming pela API do Ollama (padrão `http://localhost:11434`, configurável).
   * *Llamafile:* encontra arquivos `*.llamafile` na sua pasta pessoal, na pasta de Downloads (também quando ela tem nome traduzido, como `Downloads` ou `Baixados`), em `~/Applications`, `~/.llamafile`, `~/llamafile` e `~/models` (até um nível de subpasta), ou qualquer arquivo adicionado em **Adicionar Llamafile**. **Iniciar** sobe o servidor na porta escolhida e o KLLM espera o modelo terminar de carregar. Um llamafile que já esteja rodando nessa porta também é detectado. Em sistemas onde o Wine assume executáveis no formato do Windows, o KLLM inicia o llamafile pelo carregador APE ou pelo `/bin/sh`. Escolha outro llamafile e **Trocar** (ou **Modelos → Trocar Llamafile**) para o atual e inicia o novo; llamafiles mais novos (0.10 em diante) também funcionam.
   * *Serviços online:* **Modelos → Serviços Online** (ou **Adicionar Serviço Online** na lista de motores) configura o **Gemini**, o **Cloudflare Workers AI** ou uma API **compatível com a OpenAI** (OpenAI, OpenRouter, Groq, um LM Studio local...). Cole uma chave ou use a que o assistente [Kepler](https://github.com/MarleyS439/kepler) já guardou: as chaves ficam no **KWallet**, nunca num arquivo, e cada uma é testada antes de ser guardada. O serviço passa a aparecer como motor, com seus modelos de conversa e de **imagem**: os modelos de imagem do Gemini (que também editam a imagem anexada ou a última que criaram) e o Imagen, o FLUX e o Stable Diffusion do Cloudflare e as imagens da OpenAI. As imagens aparecem na resposta e ficam salvas em `~/Imagens/KLLM`; um clique as abre.
   * Um indicador ao lado da lista de modelos mostra sempre se o modelo está offline, carregando, carregado na memória ou respondendo.
2. **Chat**
   * As respostas aparecem enquanto são escritas; **Parar** interrompe e **Regenerar** pede de novo a última resposta. Enquanto você espera, a resposta mostra o que o modelo está fazendo: carregando na memória, lendo o prompt, pensando ou escrevendo.
   * Modelos de raciocínio (como qwen3 ou Qwen3.5): o raciocínio aparece ao vivo numa seção que pode ser recolhida, e o botão **Raciocínio** liga ou desliga isso para cada modelo.
   * Markdown com títulos, listas, citações e blocos de código destacados pelo Pygments, com cores que combinam com o Breeze Claro ou o Breeze Escuro. Quando o modelo não informa a linguagem, o KLLM a detecta (Python, SQL, JSON, Bash, Java, JavaScript, C/C++, HTML e outras).
   * **Fórmulas:** o LaTeX das respostas (`\( \frac{a}{b} \)`, `\[ \int_0^1 x^2\,dx \]`, `$$ ... $$`) aparece como matemática de verdade quando o matplotlib está instalado (opcional: `python-matplotlib` no Arch, `python3-matplotlib` no Debian/Ubuntu e no Fedora), nítido em telas HiDPI e na cor do texto do tema. Sem ele, ou com um LaTeX que ele não conhece, a fórmula vira texto legível: a/(b − 3), √90, x², ∫₀¹. Preços como "$10 e $20" e código no meio do texto ficam como estão.
   * **Gráficos interativos:** um bloco de código marcado como `plot` vira um gráfico na conversa. `y = x^2 - 2x` desenha funções de x (várias linhas, `derivative` para a derivada, `integral: 0..2` pinta a área e mostra o valor), `z = sin(x)*cos(y)` desenha uma superfície 3D que você gira com o mouse, `bars: Jan=120, Fev=80` desenha barras e `points: (1, 2), (2, 3.5)` desenha pontos. Formas 3D: `sphere: r=2` (ou `esfera`), `cube: size=2` (`cubo`), `box: w=2, d=1, h=3` (`caixa`), `cylinder: r=1, h=3` (`cilindro`), `cone: r=1, h=2`, `torus: R=2, r=0.5` (`toro`) e `helix: r=1, turns=3, h=4` (`hélice`), com `center=(x, y, z)` opcional (formas sem posição ficam lado a lado). Curvas: `x = cos(t)`, `y = sin(t)` com `t: 0..2pi` (com `z = t/5` vira uma curva no espaço), `circle: r=2` e `ellipse: a=3, b=2`, com os eixos na mesma escala para o círculo sair redondo. Superfícies paramétricas: `x = cos(u)*sin(v)`, `y = sin(u)*sin(v)`, `z = cos(v)` com intervalos de `u` e `v`. Pontos 3D: `points3d: (1, 2, 3)`. Sólidos: `pyramid: n=4, r=1, h=2` (`pirâmide`) e `prism: n=6` (`prisma`), com base de n lados, `tetrahedron`, `octahedron`, `icosahedron` e `dodecahedron` (`tetraedro`, `octaedro`, `icosaedro`, `dodecaedro`); e qualquer outro objeto por pontos: `polyhedron: (0,0,0) (2,0,0) (0,2,0) (0,0,2)` é o sólido em volta deles, `mesh: <pontos> | 0 1 2, 0 2 3` define as faces pelos números dos vértices, `polygon:` desenha um contorno fechado e `line:` um caminho. Várias formas podem dividir a mesma linha (`sphere: r=2, cone: r=1, h=2`). Formas, curvas e pontos mantêm as proporções; superfícies z = f(x, y) ganham cor pela altura. Aponte para o gráfico para ver os valores exatos; arraste para mover (ou girar); clique nele e use a roda (ou Ctrl + roda a qualquer momento) para aproximar; um duplo clique volta à vista inicial, o botão de salvar exporta um PNG e o de maximizar abre o gráfico numa janela própria, maximizada, para interagir com espaço (Esc fecha). **Exibir → Fórmulas e Gráficos nas Respostas** (ligado por padrão) avisa o modelo de que ele pode escrever fórmulas e esses blocos. Os gráficos são só matemática: o KLLM nunca executa código vindo do modelo, e as funções são conferidas para só passarem números, x, y, operações e funções matemáticas.
   * **Código** copia o bloco de código de uma resposta (ou deixa escolher, quando há vários); outro botão copia a mensagem inteira.
   * Velocidade de cada resposta em tokens por segundo.
   * **Anexar Arquivos** (ou solte arquivos na caixa de mensagem) envia texto e código, PDF (precisa do `pdftotext`), documentos Word, OpenDocument e PowerPoint como texto, e imagens para modelos de visão.
3. **Ajustes por conversa:** temperatura, máximo de tokens e prompt de sistema, com perfis prontos (Assistente Geral, Engenheiro de Código, Revisor / Debug, Especialista Linux / KDE) ou um texto seu.
4. **Barra de conversas:** filtre pelo título, renomeie, exclua e exporte qualquer conversa para Markdown. Conversas novas recebem o nome da primeira mensagem.

### Atalhos de teclado

| Atalho | Ação |
| --- | --- |
| `Enter` / `Shift+Enter` | Enviar / nova linha |
| `Ctrl+N` | Nova conversa |
| `Ctrl+Shift+E` | Exportar a conversa para Markdown |
| `Ctrl+B` | Mostrar ou ocultar a barra de conversas |
| `Ctrl+P` | Parâmetros do modelo e conexões |
| `F5` | Atualizar os modelos do Ollama e os llamafiles |
| `Ctrl+Q` | Sair |

## Uso

Abra o **KLLM** pelo menu de aplicativos (ou execute `kllm`). Escolha **Ollama**, **Llamafile** ou um serviço online como motor, selecione um modelo e digite sua mensagem. Com um modelo de imagem, a mensagem descreve a imagem a criar. Com um llamafile, clique antes em **Iniciar** e espere a luz de status ao lado do modelo ficar verde.

O botão de engrenagem (`Ctrl+P`) abre os parâmetros do modelo: endereço do Ollama, porta do llamafile, temperatura, máximo de tokens e prompt de sistema.

## Privacidade

* O KLLM não tem telemetria nem conta. Ele só se comunica com o endereço do Ollama definido nos parâmetros (por padrão, neste computador), com o servidor do llamafile em `127.0.0.1` e, apenas quando você escolhe um deles como motor, com o serviço online configurado: aí suas mensagens e anexos vão para esse serviço.
* As conversas ficam em `~/.local/share/kllm/conversations.json` e as configurações em `~/.config/kllm/settings.json` (ou em `$XDG_DATA_HOME` e `$XDG_CONFIG_HOME`, quando definidos). Só o seu usuário consegue ler esses arquivos. As configurações de versões anteriores à 1.0.0, guardadas em `~/.local/share/kllm/settings.json`, são movidas automaticamente para `~/.config/kllm`.
* A desinstalação mantém esses arquivos. Para apagá-los: `rm -r ~/.local/share/kllm ~/.config/kllm`.

## Executar e testar

O KLLM é Python puro; não há nada para compilar.

```bash
python3 main.py                  # executar a partir do repositório (ou: python3 -m kllm)
python3 -m unittest              # testes: armazenamento, provedores, traduções, metadados
./install.sh --dry-run           # ver o que o instalador faria
```

As traduções ficam em `po/`. O inglês é o idioma de origem; `po/pt_BR.po` contém o português do Brasil. O `tools/i18n.py` é um utilitário pequeno em Python puro, então nenhuma ferramenta do gettext é necessária:

```bash
python3 tools/i18n.py update     # atualiza po/kllm.pot e acrescenta textos novos em po/*.po
python3 tools/i18n.py check      # falha se algum texto estiver sem tradução
python3 tools/i18n.py compile    # gera kllm/locale/*/LC_MESSAGES/kllm.mo
```

A partir do repositório, o KLLM lê o arquivo `.po` diretamente quando não há catálogo compilado. Para testar outro idioma: `LANG=en_US.UTF-8 python3 main.py`.

As capturas em `docs/screenshots/` são geradas pelo `tools/screenshots.sh`, que abre a janela real sem tela, com uma pasta pessoal temporária, no Breeze Claro e no Breeze Escuro; as respostas de exemplo vêm do Ollama local.

A licença permite instalar e executar o código-fonte oficial, sem alterações, para uso próprio.

## Licença

Copyright © 2026 MarleyS439. Todos os direitos reservados.

O KLLM é **software proprietário**. Qualquer pessoa ou empresa pode baixar, instalar e usar gratuitamente, em quantos computadores quiser. **Não** é permitido redistribuir (inclusive no AUR, Flathub ou lojas de aplicativos), vender, modificar, criar versões derivadas ou reaproveitar o código em outros projetos sem autorização por escrito. O código-fonte é público apenas para consulta e auditoria de segurança. Os termos completos estão em [LICENSE](LICENSE); para pedir outras autorizações, abra uma issue.

Componentes de terceiros usados pelo KLLM (Qt, PySide6, requests, Pygments) continuam regidos por suas próprias licenças. Veja [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
