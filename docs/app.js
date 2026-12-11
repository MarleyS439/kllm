(function () {
  const root = document.documentElement;
  const themeBtn = document.getElementById("themeToggle");
  const themeLabel = document.getElementById("themeLabel");
  const sunIcon = document.getElementById("themeIconSun");
  const moonIcon = document.getElementById("themeIconMoon");
  const langBtn = document.getElementById("langToggle");
  const langLabel = document.getElementById("langLabel");

  const previewImg = document.getElementById("previewImage");
  const lightbox = document.getElementById("lightbox");
  const lightboxImg = document.getElementById("lightboxImg");
  const lightboxClose = document.getElementById("lightboxClose");

  // English comes from the page itself; these are the texts that are not in
  // the markup, plus the Portuguese translation.
  const extra = {
    en: {
      themeLight: "Light",
      themeDark: "Dark",
      btnCopied: "Copied",
      altchat: "KLLM window with a chat with a local model and a highlighted Python code block",
      altparameters: "KLLM model parameters: Ollama address, llamafile port, temperature, maximum tokens and system prompt"
    },
    pt: {
      themeLight: "Claro",
      themeDark: "Escuro",
      btnCopied: "Copiado",
      altchat: "Janela do KLLM com uma conversa com um modelo local e um bloco de código Python destacado",
      altparameters: "Parâmetros do modelo no KLLM: endereço do Ollama, porta do llamafile, temperatura, máximo de tokens e prompt de sistema"
    }
  };

  const pt = {
    panelBadge: "Linux · KDE Plasma",
    navFeatures: "Recursos",
    navUsage: "Uso",
    navPrivacy: "Privacidade",
    navCompat: "Requisitos",
    navInstall: "Instalar",
    navApps: "Mais apps",
    heroKicker: "Chat de IA local · Ollama e llamafile · v1.1.0",
    heroTitle: "Converse com modelos de IA que rodam no seu próprio computador, direto do KDE Plasma",
    heroLead: "O KLLM é um cliente de chat nativo do Plasma para modelos locais servidos pelo Ollama ou por um llamafile e, quando você quiser, para modelos online do Gemini, do Cloudflare Workers AI ou de qualquer API compatível com a OpenAI, inclusive os de imagem. As respostas aparecem enquanto são escritas, o código vem destacado e pronto para copiar, e suas conversas ficam salvas apenas no seu computador. Sem conta e sem telemetria.",
    ctaInstall: "Instalar",
    ctaSource: "Código-fonte",
    chipLocal: "Conversas ficam no seu computador",
    chipLang: "Português e English",
    tabChat: "Conversa",
    tabParams: "Parâmetros",
    zoomHint: "Clique para ampliar",
    featEyebrow: "O que ele faz",
    featTitle: "Um chat de desktop feito para modelos locais",
    featSub: "Dois motores, respostas em streaming, Markdown com código destacado e uma barra com todas as suas conversas, numa janela que combina com o Plasma.",
    f1Title: "Modelos do Ollama",
    f1Desc: "Lista os modelos instalados com tamanho e número de parâmetros, e recebe as respostas em streaming pela API do Ollama, por padrão neste computador. O endereço pode ser alterado.",
    f2Title: "Llamafiles Encontrados e Iniciados",
    f2Desc: "Encontra llamafiles na pasta pessoal, em Downloads e nas pastas de modelos, ou qualquer arquivo que você adicionar. Iniciar sobe o servidor na porta escolhida, e Trocar muda para outro llamafile. Uma luz de status mostra quando o modelo está carregando, carregado ou respondendo.",
    f3Title: "Respostas em Streaming e Raciocínio",
    f3Desc: "As respostas aparecem enquanto são escritas, e enquanto você espera dá para ver o que o modelo está fazendo. Modelos de raciocínio mostram o que pensam numa seção que pode ser recolhida, e você pode ligar ou desligar o raciocínio.",
    f4Title: "Código Destacado, Cópia em Um Clique",
    f4Desc: "Markdown com títulos, listas, citações e blocos de código destacados pelo Pygments, nas cores do Breeze Claro ou Escuro, com a linguagem detectada quando o modelo não a informa. O botão Código copia o código da resposta; outro copia a mensagem inteira. Fórmulas em LaTeX aparecem como matemática, e blocos plot viram gráficos 2D e 3D interativos, que você aponta, aproxima e gira: funções, curvas, superfícies, formas como esferas, cones e toros, pirâmides, prismas e poliedros, e qualquer outro objeto montado por pontos. O botão de maximizar abre o gráfico numa janela própria.",
    f5Title: "Perfis e Parâmetros",
    f5Desc: "Temperatura, máximo de tokens e prompt de sistema para cada conversa, com perfis prontos (Assistente Geral, Engenheiro de Código, Revisor / Debug, Especialista Linux / KDE) ou um texto seu.",
    f6Title: "Barra de Conversas e Exportação",
    f6Desc: "Filtre as conversas pelo título, renomeie, exclua e exporte qualquer conversa para Markdown. Conversas novas recebem o nome da primeira mensagem. Anexe texto, código, PDF, documentos de escritório ou imagens, e o modelo lê o conteúdo.",
    useEyebrow: "Como funciona",
    useTitle: "Escolha o motor, escolha o modelo e comece a digitar",
    useSub: "O KLLM não traz um modelo. Ele conversa com um servidor de modelos no seu computador: o Ollama ou um llamafile.",
    u1Title: "1. Tenha um Modelo",
    u1Desc: "Instale o <a href=\"https://ollama.com\" target=\"_blank\" rel=\"noopener noreferrer\">Ollama</a> e baixe um modelo, como <code>ollama pull qwen2.5:3b-instruct</code>, ou salve um <a href=\"https://github.com/Mozilla-Ocho/llamafile\" target=\"_blank\" rel=\"noopener noreferrer\">llamafile</a> na sua pasta pessoal ou em Downloads.",
    u2Title: "2. Escolha o Motor",
    u2Desc: "Abra o KLLM pelo menu de aplicativos ou execute <code>kllm</code>. Escolha Ollama ou Llamafile e selecione um modelo. Com um llamafile, clique em Iniciar e espere a luz de status ao lado do modelo ficar verde.",
    u3Title: "3. Converse",
    u3Desc: "Digite e aperte <code>Enter</code> (<code>Shift+Enter</code> cria uma nova linha). O botão de engrenagem, ou <code>Ctrl+P</code>, abre o endereço do Ollama, a porta do llamafile, a temperatura, o máximo de tokens e o prompt de sistema.",
    kColKey: "Atalho",
    kColAction: "Ação",
    kSend: "Enviar / nova linha",
    kNew: "Nova conversa",
    kExport: "Exportar a conversa para Markdown",
    kSidebar: "Mostrar ou ocultar a barra de conversas",
    kParams: "Parâmetros do modelo e conexões",
    kRefresh: "Atualizar os modelos do Ollama e os llamafiles",
    kQuit: "Sair",
    privEyebrow: "Privacidade",
    privTitle: "Suas perguntas e suas conversas ficam no seu computador",
    p1Title: "Local Primeiro, Sem Conta",
    p1Desc: "O KLLM não tem telemetria nem conta. Ele só se comunica com o endereço do Ollama definido nos parâmetros (por padrão, neste computador), com o servidor do llamafile em <code>127.0.0.1</code> e, apenas quando você escolhe um deles como motor, com o serviço online configurado. As chaves de API ficam no KWallet.",
    p2Title: "Salvas Apenas Aqui",
    p2Desc: "As conversas ficam em <code>~/.local/share/kllm/conversations.json</code> e as configurações em <code>~/.config/kllm/settings.json</code> (ou em <code>$XDG_DATA_HOME</code> e <code>$XDG_CONFIG_HOME</code>). Só o seu usuário consegue lê-las.",
    p3Title: "Suas para Guardar ou Apagar",
    p3Desc: "A desinstalação mantém suas conversas e configurações. Para apagá-las: <code>rm -r ~/.local/share/kllm ~/.config/kllm</code>. Qualquer conversa também pode ser exportada para um arquivo Markdown.",
    compatEyebrow: "Requisitos",
    compatTitle: "Python puro, nada para compilar",
    compatSub: "Se faltar alguma coisa, o instalador mostra o comando exato para a sua distribuição e para.",
    cColComponent: "Requisito",
    cColDetails: "Detalhes",
    cRowDeskLabel: "Ambiente",
    cRowDeskVal: "Feito para o KDE Plasma 6 e o estilo Breeze, no Linux.",
    cRowPyLabel: "Python",
    cRowPyVal: "Python 3.10 ou mais recente, PySide6, requests e Pygments.",
    cRowOtherLabel: "Outras distribuições",
    cRowOtherVal: "Instale os mesmos pacotes pelo seu gerenciador de pacotes, ou use <code>--venv</code> para colocá-los num ambiente virtual próprio (o PySide6 do PyPI pode não usar o estilo Breeze).",
    cRowEngineLabel: "Servidor de modelos",
    cRowEngineVal: "<a href=\"https://ollama.com/download\" target=\"_blank\" rel=\"noopener noreferrer\">Ollama</a> (endereço padrão <code>http://localhost:11434</code>) ou um <a href=\"https://github.com/Mozilla-Ocho/llamafile\" target=\"_blank\" rel=\"noopener noreferrer\">llamafile</a>. A velocidade e o uso de memória dependem do modelo escolhido.",
    cRowLangLabel: "Idioma",
    cRowLangVal: "A interface segue o idioma do sistema: inglês ou português do Brasil.",
    cRowLicLabel: "Licença",
    cRowLicVal: "Proprietária, gratuita para baixar, instalar e usar, inclusive em empresas e em quantos computadores quiser. Redistribuir, vender ou modificar depende de autorização por escrito. Veja a <a href=\"https://github.com/MarleyS439/kllm/blob/main/LICENSE\" target=\"_blank\" rel=\"noopener noreferrer\">LICENSE</a>.",
    instEyebrow: "Instalação",
    instTitle: "Um comando, só para o seu usuário",
    instSub: "O instalador nunca executa sudo. Ele mostra o que vai fazer e pede confirmação antes, depois cria o comando kllm, a entrada no menu e o ícone em ~/.local. Para atualizar, execute de novo.",
    tabScript: "Script de instalação",
    tabOptions: "Opções",
    tabSource: "Pelo código",
    tabModel: "Ollama e um modelo",
    scriptTitle: "Instalar com curl",
    scriptNote: "Copia o KLLM para ~/.local/lib/kllm e adiciona o comando kllm em ~/.local/bin.",
    btnReadScript: "Ler o script",
    optTitle: "Opções do instalador",
    optNote: "As opções vão depois de | bash -s -- (ou depois de ./install.sh, a partir do repositório).",
    oDry: "Mostra o que seria feito, sem alterar nada",
    oYes: "Não pede confirmação",
    oUninstall: "Remove o KLLM; suas conversas e configurações são mantidas",
    oVenv: "Instala os pacotes Python que faltam num ambiente virtual próprio, em vez de pedir pacotes do sistema",
    oPrefix: "Instala em <code>DIR</code> em vez de <code>~/.local</code>",
    sourceTitle: "Pelo repositório",
    sourceNote: "O mesmo instalador, a partir de uma cópia que você pode ler antes. Para só experimentar, execute python3 main.py na pasta do repositório.",
    modelTitle: "Instale o Ollama e um modelo",
    modelNote: "No Arch, como abaixo. Em outras distribuições, siga <a href=\"https://ollama.com/download\" target=\"_blank\" rel=\"noopener noreferrer\">ollama.com/download</a> e depois baixe um modelo. Prefere um <a href=\"https://github.com/Mozilla-Ocho/llamafile\" target=\"_blank\" rel=\"noopener noreferrer\">llamafile</a>? Salve-o na sua pasta pessoal ou em Downloads e o KLLM vai encontrá-lo.",
    btnCopy: "Copiar",
    footLicense: "Proprietário, gratuito para baixar e usar",
    footRepo: "Repositório",
    footLicenseLink: "Licença",
    footApps: "Todos os apps",
    footNote: "O KLLM é um projeto independente, não feito pelo KDE. KDE® e Plasma® são marcas registradas da KDE e.V."
  };

  // Snapshot of the English texts that ship in the markup.
  const en = {};
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    en[el.getAttribute("data-i18n")] = el.textContent.trim();
  });
  document.querySelectorAll("[data-i18n-html]").forEach((el) => {
    en[el.getAttribute("data-i18n-html")] = el.innerHTML.trim();
  });
  const strings = { en: en, pt: pt };

  let currentLang = "en";
  let currentScreen = "chat";

  function resolvedDark() {
    const mode = root.getAttribute("data-theme");
    if (mode === "dark") return true;
    if (mode === "light") return false;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  function shotSrc(name) {
    return "screenshots/" + name + (resolvedDark() ? "-dark" : "") + ".png";
  }

  function syncShots() {
    const alt = extra[currentLang]["alt" + currentScreen];
    if (alt) previewImg.alt = alt;
    document.querySelectorAll("img[data-shot]").forEach((img) => {
      const src = shotSrc(img.getAttribute("data-shot"));
      if (img.getAttribute("src") !== src) img.setAttribute("src", src);
    });
  }

  function syncThemeUI() {
    const isDark = resolvedDark();
    sunIcon.style.display = isDark ? "block" : "none";
    moonIcon.style.display = isDark ? "none" : "block";
    themeLabel.textContent = isDark ? extra[currentLang].themeLight : extra[currentLang].themeDark;
    syncShots();
  }

  function applyLang(lang) {
    currentLang = lang;
    root.setAttribute("data-lang", lang);
    root.lang = lang === "pt" ? "pt-BR" : "en";
    langLabel.textContent = lang === "pt" ? "EN" : "PT";
    const dict = strings[lang];
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (dict[key] !== undefined) el.textContent = dict[key];
    });
    document.querySelectorAll("[data-i18n-html]").forEach((el) => {
      const key = el.getAttribute("data-i18n-html");
      if (dict[key] !== undefined) el.innerHTML = dict[key];
    });
    syncThemeUI();
  }

  themeBtn.addEventListener("click", () => {
    root.setAttribute("data-theme", resolvedDark() ? "light" : "dark");
    syncThemeUI();
  });

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", syncThemeUI);
  }

  langBtn.addEventListener("click", () => {
    applyLang(currentLang === "pt" ? "en" : "pt");
  });

  document.querySelectorAll(".win-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentScreen = btn.getAttribute("data-screen");
      document.querySelectorAll(".win-tab").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      previewImg.setAttribute("data-shot", currentScreen);
      syncShots();
    });
  });

  document.querySelectorAll(".inst-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-install");
      document.querySelectorAll(".inst-tab").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-selected", active ? "true" : "false");
      });
      document.querySelectorAll(".install-pane").forEach((pane) => {
        pane.classList.toggle("active", pane.id === "pane-" + target);
      });
    });
  });

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const codeEl = document.getElementById(btn.getAttribute("data-copy"));
      if (!codeEl) return;
      try {
        await navigator.clipboard.writeText(codeEl.textContent.trim());
        btn.textContent = extra[currentLang].btnCopied;
        setTimeout(() => {
          btn.textContent = strings[currentLang].btnCopy;
        }, 1600);
      } catch (_) {}
    });
  });

  document.querySelectorAll(".viewport-zoom").forEach((btn) => {
    btn.addEventListener("click", () => {
      const img = btn.querySelector("img");
      lightboxImg.src = img.src;
      lightboxImg.alt = img.alt;
      lightbox.hidden = false;
    });
  });

  lightboxClose.addEventListener("click", () => {
    lightbox.hidden = true;
  });

  lightbox.addEventListener("click", (e) => {
    if (e.target === lightbox) lightbox.hidden = true;
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !lightbox.hidden) lightbox.hidden = true;
  });

  const preferred = (navigator.languages && navigator.languages[0]) || navigator.language || "en";
  applyLang(preferred.toLowerCase().startsWith("pt") ? "pt" : "en");
})();
