# SimplyMonitorGPU

Overlay flutuante e leve para Windows 10/11 e Linux (CachyOS, EndeavourOS, Arch e outras distros, inclusive Wayland) que mostra, em tempo real, o uso de **CPU, RAM, GPU, VRAM, da rede e da internet, e dos discos locais** — incluindo a porcentagem de utilização de cada unidade.

![Screenshot do SimplyMonitorGPU](docs/screenshot.png)

## Funcionalidades

- **CPU** — porcentagem de uso total e temperatura quando há sensor disponível.
- **RAM** — porcentagem e memória usada/total.
- **GPU** — uso e temperatura via NVML (NVIDIA).
- **VRAM** — memória de vídeo usada/total.
- **Rede** — velocidade de download e upload em tempo real (`↓1,2M/s ↑0,3M/s`), somando as interfaces ativas e ignorando o loopback; a barra fica cheia em 10 MB/s.
- **Internet** — status e latência (`Conectado · 12 ms` ou `Sem internet`), testada a cada 5 segundos com uma conexão TCP curta a IPs públicos (`1.1.1.1:443`, `8.8.8.8:53`, `9.9.9.9:443`) numa thread separada; a barra vai até 200 ms e muda de cor: **verde** abaixo de 100 ms, **amarelo** de 100 ms até 160 ms e **vermelho** acima disso (ou sem internet).
- **Discos locais** — uma linha por unidade (`C:`, `D:`, …) com barra, porcentagem de uso e capacidade total em GB/TB, colorida por faixa de ocupação.
- **Detecção dinâmica de discos** — o app reescaneia as unidades a cada 5 segundos, então HDs, SSDs e pendrives conectados depois da abertura aparecem (e são removidos ao desconectar) sem reiniciar.
- **6 temas de decoração** — paleta, transparência, altura das barras, rótulos e mini-histórico (sparkline) de cada métrica.
- **Overlay always-on-top** — sem barra de título; arraste com o botão esquerdo para reposicionar.
- **Lembra tema e posição** — a janela reabre onde você deixou, sempre dentro dos monitores conectados.
- **Ícone na bandeja** — dá para ocultar o overlay e continuar medindo; **Mostrar** traz de volta.
- **Instância única** — abrir o executável de novo não cria um segundo overlay.
- **Atualização automática** — ao abrir (e no menu **Verificar atualizações**), o app consulta a última release no GitHub e, se houver versão nova, pergunta antes de baixar. Durante o download (~20 MB) uma janela pequena mostra a barra e os MB baixados, e o título do ícone da bandeja mostra a porcentagem; no fim o app confere o `sha256`, troca o executável e reinicia.
- **Fechar pelo menu** — clique com o botão direito e escolha **Sair**.

## Requisitos

- Windows 10 ou 11 (64 bits) ou Linux com X11/Wayland (via XWayland).
- Placa NVIDIA com driver instalado para as métricas de GPU/VRAM via NVML. Sem NVML o app continua funcionando: o uso por GPU fica em 0% e o total de VRAM vem do registro do Windows (funciona também em AMD/Intel). Se nem isso estiver disponível, a VRAM aparece apenas como “X.X GB” usado.
- Temperatura de CPU é opcional: exige [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) ou OpenHardwareMonitor rodando, que expõem os sensores via WMI.
- Python 3.9+ somente se for rodar a partir do código-fonte.

## Instalação

Baixe na página de [releases](https://github.com/brodrigos/SimplyMonitorGPU/releases):

| Arquivo | Descrição |
| --- | --- |
| `SimplyMonitorGPU-Setup-<versão>.exe` — ex.: `SimplyMonitorGPU-Setup-1.0.3.exe` | Instalador (atalhos, desinstalador e opção de iniciar com o Windows). |
| `SimplyMonitorGPU-Portable-<versão>.exe` — ex.: `SimplyMonitorGPU-Portable-1.0.3.exe` | Executável portátil, sem instalação. |
| `SimplyMonitorGPU-Linux-<versão>` — ex.: `SimplyMonitorGPU-Linux-1.0.5` | Executável único para Linux (x86-64), sem instalação; já leva Tk e bibliotecas X embutidos. |
| `SimplyMonitorGPU-<versão>-x86_64.AppImage` — ex.: `SimplyMonitorGPU-1.0.7-x86_64.AppImage` | AppImage para Linux (x86-64) com o mesmo binário, ícone e atalho de menu; precisa de FUSE 2. |

O nome dos arquivos anexados na release sempre traz a versão, então dá para guardar builds antigos na mesma pasta sem dúvida.

O instalador é **por usuário** (não pede administrador) e oferece:

- atalho no Menu Iniciar;
- atalho opcional na área de trabalho;
- **Iniciar com o Windows** (marcado por padrão), via pasta Inicializar do usuário;
- execução automática ao final da instalação.

> O Windows SmartScreen pode avisar que o executável não é assinado. Isso é esperado em builds sem certificado de assinatura de código: use “Mais informações → Executar assim mesmo”. Veja [Assinatura de código](#assinatura-de-código) para o caminho de assinatura.

### Por que não um serviço do Windows?

Um serviço do Windows roda na **Sessão 0**, isolada, sem acesso à área de trabalho do usuário. Um overlay gráfico iniciado como serviço ficaria invisível. Por isso o instalador registra a inicialização **no logon do usuário**, que é o equivalente funcional correto para um app de bandeja/overlay: ele abre junto com o Windows, sem exigir interação.

## Atualização automática

Cerca de 3 segundos depois de abrir, e quando você escolhe **Verificar atualizações** no menu, o app consulta a última release do GitHub. Se houver uma versão mais nova, ele pergunta se pode baixar e atualizar agora:

- **Windows**: baixa `SimplyMonitorGPU-Portable-<versão>.exe`, confere o `sha256` e, ao fechar, um script PowerShell troca o exe em uso pelo novo (instalado ou portátil, os dois usam `monitorGPU.exe`) e reabre o app.
- **Linux (binário)**: baixa `SimplyMonitorGPU-Linux-<versão>`, confere o `sha256`, substitui o arquivo em uso e reabre o app.
- **Linux (AppImage)**: baixa `SimplyMonitorGPU-<versão>-x86_64.AppImage`, confere o `sha256`, substitui o AppImage em uso e reabre o app. O arquivo precisa estar num diretório em que você possa escrever.
- **Código-fonte** (`python monitorGPU.py`): não há executável para trocar; o app só avisa e oferece abrir a página de releases.

A troca só acontece se o `sha256` do arquivo baixado bater com o que o GitHub informa para o asset da release; se a release não trouxer o hash, a atualização é recusada. A checagem automática fica silenciosa quando você já está na versão mais recente ou quando não há internet.

Se a API do GitHub não responder (por exemplo, limite de 60 consultas por hora por IP ou bloqueio de `api.github.com`), o app lê a página pública de releases do `github.com` como plano B: a versão vem do redirecionamento de `releases/latest` e os assets e o `sha256` vêm de `releases/expanded_assets/<tag>`. Se as duas consultas falharem, o aviso **Verificar atualizações** mostra o motivo real (ex.: `HTTP 403`, tempo esgotado) e o link para baixar manualmente em `https://github.com/brodrigos/SimplyMonitorGPU/releases/latest`.

Durante o download (cerca de 20 MB) aparece uma janela pequena com a barra de progresso e o texto `12,5 / 20,0 MB (62%)`, e o título do ícone da bandeja mostra `SimplyMonitorGPU <versão> — baixando atualização 62%`. O download roda numa thread separada, então o overlay continua atualizando CPU, RAM, GPU, VRAM, rede, internet e discos normalmente, e a janela de progresso fica por cima das outras.

## Linux (CachyOS, EndeavourOS, Arch e Wayland)

O CachyOS e o EndeavourOS são Arch-based: usam `pacman` e os mesmos repositórios (o CachyOS acrescenta os pacotes otimizados dele). Tudo abaixo vale para os três.

No Linux o app usa as mesmas telas e temas. O Tk é um cliente X11, então no Wayland (KDE Plasma do CachyOS e do EndeavourOS) ele roda pelo **XWayland**: arrastar, transparência e ficar por cima continuam valendo, porque o KWin trata a janela como X11.

Instalação por usuário, sem root:

```bash
git clone https://github.com/brodrigos/SimplyMonitorGPU.git
cd SimplyMonitorGPU
./packaging/linux/install.sh              # atalho em ~/.local/bin/simplymonitorgpu
./packaging/linux/install.sh --autostart  # e abre junto com a sessão
```

### AppImage

Para rodar sem instalar nada (nem depender do Python do sistema), use o AppImage da release. Ele leva o Python, o Tk e as bibliotecas X embutidos (`libxcb`, `libX11`, …) e só precisa de FUSE 2:

```bash
sudo pacman -S fuse2   # só uma vez, se o AppImage reclamar de FUSE
chmod +x SimplyMonitorGPU-1.0.7-x86_64.AppImage
./SimplyMonitorGPU-1.0.7-x86_64.AppImage
```

Sem FUSE 2 (ou em contêiner), rode extraindo na hora:

```bash
./SimplyMonitorGPU-1.0.7-x86_64.AppImage --appimage-extract-and-run
```

O AppImage usa o mesmo XWayland do binário comum e aceita os mesmos argumentos (`--version`/`-V`).

Dependências (o script avisa se faltar alguma):

```bash
sudo pacman -S python python-psutil tk python-pillow
pip install --user -r requirements-linux.txt   # inclui pystray/python-xlib para a bandeja
# opcionais:
sudo pacman -S python-nvidia-ml-py     # GPU NVIDIA via NVML (sem ele usa nvidia-smi)
sudo pacman -S python-gobject libappindicator  # ícone na bandeja via GTK/AppIndicator
```

O que vem de onde:

- **GPU NVIDIA** — uso, temperatura e VRAM via NVML (`nvidia-utils` + `nvidia-ml-py`, instalado pelo `pip`).
- **GPU AMD/Intel** — uso e temperatura pelo `gpu_busy_percent`/hwmon do amdgpu e VRAM pelo `mem_info_vram_total`; sem NVML e sem amdgpu a linha fica em 0%.
- **Temperatura da CPU** — `psutil.sensors_temperatures()` (k10temp/coretemp/zenpower); sem sensor a linha mostra só o uso.
- **Rede e internet** — taxas de download/upload por `psutil.net_io_counters(pernic=True)` (sem loopback) e latência por TCP a IPs públicos via `socket`; não precisam de pacote extra, `ping` ou ICMP.
- **Discos** — uma linha por unidade montada (`/`, `home`, `SSD`, …). Ficam de fora tmpfs, snap, containers, a partição EFI e subvolumes repetidos do mesmo disco.
- **Ícone e bandeja** — o binário e o AppImage já levam o ícone (janela e bandeja) e o pystray/Pillow embutidos; para a bandeja eles usam GTK/AppIndicator se existir e, sem ele, o backend Xorg (Xlib). Pelo código-fonte, instale o `pystray` (em `requirements-linux.txt`); sem ele o app abre sem ícone na bandeja, e o menu continua no botão direito.

A release também traz o executável `SimplyMonitorGPU-Linux-<versão>`, gerado pelo CI. Ele é um arquivo só e já leva o Tk, as bibliotecas X (`libxcb`, `libX11`, `libXext`, `libXrender`, `libXft`, `libXss`) e o ícone (`assets/icon.png`) embutidos, então não depende do `tk` do sistema. O AppImage `SimplyMonitorGPU-<versão>-x86_64.AppImage` é o mesmo binário com `AppRun`, entrada `.desktop` e o ícone em todos os tamanhos hicolor (16 a 512, além de `.DirIcon` e `simplymonitorgpu.png` na raiz). O `install.sh` instala o mesmo conjunto em `~/.local/share/icons/hicolor`, então o ícone aparece no menu de aplicativos, no dock e nos atalhos. Se algo ainda faltar num sistema muito mínimo, instale:

```bash
sudo pacman -S tk libxcb libx11 libxext libxrender libxft libxss
```

### Se o binário não abrir

O executável novo já mostra a biblioteca que falta e o comando `pacman` pronto. Ao rodar pelo código-fonte, o erro do Python é este:

```
ImportError: libxcb.so.1: cannot open shared object file: No such file or directory
```

Isso é falta de biblioteca do sistema, não defeito do arquivo. Veja o que falta e instale:

```bash
ldd SimplyMonitorGPU-Linux-1.0.5 | grep "not found"
sudo pacman -S tk libxcb libx11 libxext libxrender libxft libxss
```

Em sessão Wayland o Tk também precisa do XWayland e de um `DISPLAY`:

```bash
sudo pacman -S xorg-xwayland
echo "$DISPLAY"   # vazio = sem XWayland; o app avisa isso ao abrir
```

Para rodar direto do código (o `pip` do sistema é bloqueado no Arch, CachyOS e EndeavourOS; use `pacman` ou um venv):

```bash
sudo pacman -S python-psutil python-pillow python-nvidia-ml-py
python3 monitorGPU.py
```

Alternativa com venv:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-linux.txt
python3 monitorGPU.py
```

## Temas de decoração

Clique com o botão direito → **Tema**. A escolha fica salva em `%APPDATA%\SimplyMonitorGPU\config.json`.

![Os seis temas do SimplyMonitorGPU](docs/themes/overview.png)

| Tema | Decoração |
| --- | --- |
| **Escuro** | Padrão: fundo quase preto, barras finas de 5 px e rótulos à esquerda. |
| **Neon** | Fundo quase preto com acentos saturados, borda de 2 px, barras de 7 px e sparkline do histórico. |
| **Vidro** | Painel azul-acinzentado translúcido (72% de opacidade), barras de 6 px e sparkline. |
| **Papel** | Tema claro, alto contraste para ambientes iluminados. |
| **Compacto** | Sem rótulos, barras de 9 px e janela mais estreita (190 px). |
| **Detalhado** | Fonte maior, barras de 6 px, mais espaçamento e sparkline. |

O sparkline guarda os últimos 60 segundos de cada métrica de CPU, RAM, GPU, VRAM, REDE e PING — as linhas dos discos não usam sparkline, só a barra com a faixa de cor. Os temas são definidos em [`themes.py`](themes.py); cada entrada é uma paleta + uma decoração, e adicionar um tema novo é acrescentar um item ao dicionário `THEMES`.

### Galeria

Capturas reais geradas por [`tools/capture_screenshot.py`](tools/capture_screenshot.py) no CI (Windows), com dados de exemplo:

| Escuro | Neon | Vidro |
| --- | --- | --- |
| ![Escuro](docs/themes/escuro.png) | ![Neon](docs/themes/neon.png) | ![Vidro](docs/themes/vidro.png) |

| Papel | Compacto | Detalhado |
| --- | --- | --- |
| ![Papel](docs/themes/papel.png) | ![Compacto](docs/themes/compacto.png) | ![Detalhado](docs/themes/detalhado.png) |

## Uso

1. Abra o executável (`SimplyMonitorGPU-Portable-<versão>.exe` ou o atalho instalado).
2. A janela aparece no canto superior direito, sobre os demais aplicativos.
3. Arraste com o **botão esquerdo** para mover (a posição é lembrada).
4. Clique com o **botão direito** para o menu:
   - **Tema** — troca a decoração;
   - **Verificar atualizações** — compara com a última release publicada;
   - **Sobre** — versão instalada, autor (**by Brodrigos**) e repositório;
   - **Sair** — encerra o app.
5. Com o ícone na bandeja, **Ocultar** esconde o overlay sem parar as medições; use **Mostrar** na bandeja para trazê-lo de volta.

As linhas **REDE** e **PING** ficam logo abaixo de VRAM. A **REDE** mostra download e upload em KB/s, MB/s ou GB/s e tem a barra proporcional à soma das duas velocidades (cheia em 10 MB/s). O **PING** mostra `Conectado · 12 ms` ou `Sem internet`; a barra vai até 200 ms e segue as mesmas faixas de cor dos discos (verde abaixo de 100 ms, amarelo até 160 ms, vermelho acima disso ou offline).

Os discos aparecem na parte de baixo do overlay, um por linha, mostrando a porcentagem, a capacidade total (em GB ou TB) e uma barra cuja cor indica a ocupação: **verde** abaixo de 50%, **amarelo** de 50% até 80% e **vermelho** acima de 80%. Se uma unidade for conectada ou removida com o app aberto, a lista se atualiza em até 5 segundos e a janela se redimensiona sozinha.

## Rodando a partir do código-fonte

```powershell
python -m pip install -r requirements.txt
python monitorGPU.py
```

No Linux, use `requirements-linux.txt` (o Tkinter vem do pacote do sistema):

```bash
python3 -m pip install -r requirements-linux.txt
python3 monitorGPU.py
```

Em qualquer sistema, `python monitorGPU.py --version` mostra a versão sem abrir o overlay.

## Build

Dois workflows rodam a cada push em `main` e a cada release publicada: [`.github/workflows/build.yml`](.github/workflows/build.yml) no Windows e [`.github/workflows/linux.yml`](.github/workflows/linux.yml) no Linux. Em release, os dois anexam seus arquivos à release.

O workflow do Windows executa:

1. conferência de versão: em release, a tag precisa ser `v` + `version.py`;
2. testes de lógica pura (`tests/test_core.py`): unidades, posição da janela, comparação de versões, temas e preferências;
3. teste de fumaça da interface com **0, 1 e 3 discos** e todos os temas (`tests/ui_smoke.py`);
4. captura real do screenshot (`tools/capture_screenshot.py`) em `docs/screenshot.png`;
5. geração do recurso de versão do executável (`tools/make_version_files.py`);
6. build do executável com PyInstaller;
7. compilação do instalador com Inno Setup, recebendo a mesma versão;
8. verificação dos recursos de versão do `.exe` e do instalador — o build falha se algum não bater com a tag;
9. upload dos artefatos e, em releases, anexo automático dos arquivos à release.

O workflow do Linux roda os mesmos testes, o smoke da interface sob Xvfb, confere a tag contra `version.py`, gera `SimplyMonitorGPU-Linux-<versão>` com pystray/Pillow e o ícone embutidos (`libtk8.6.so`, `libX11.so.6`, `libxcb.so.1` e `assets/icon.png` conferidos), empacota o `SimplyMonitorGPU-<versão>-x86_64.AppImage` com `packaging/linux/build_appimage.sh`, roda o AppImage com `--version` e confere dentro dele o `.desktop` com `Icon=simplymonitorgpu`, o `.DirIcon` e os PNGs hicolor; em release, anexa os dois arquivos.

Para reproduzir localmente no Windows:

```powershell
python -m pip install -r requirements.txt pyinstaller
python tools/make_icon.py
python -m unittest discover -s tests -p "test_*.py"
python tests/ui_smoke.py
python tools/capture_screenshot.py
python tools/make_version_files.py
pyinstaller --noconfirm --clean --onefile --windowed --name monitorGPU `
  --icon assets/icon.ico --add-data "assets/icon.ico;assets" `
  --add-data "assets/icon.png;assets" `
  --version-file build/win_version_info.txt `
  --hidden-import PIL.Image --collect-submodules pystray monitorGPU.py

choco install innosetup -y
$version = python -c "import version; print(version.__version__)"
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" "/DAppVersion=$version" installer\SimplyMonitorGPU.iss
```

Arquivos gerados:

- `dist/monitorGPU.exe` (executável base do instalador)
- `dist/SimplyMonitorGPU-Portable-<versão>.exe` (cópia anexada à release)
- `installer/Output/SimplyMonitorGPU-Setup-<versão>.exe`

### Versão única

`version.py` é a única fonte da versão. O CI lê esse arquivo, passa o valor ao Inno Setup (`/DAppVersion=`) e gera o recurso de versão do PyInstaller; a tag da release é comparada com ele, e os binários gerados são conferidos antes do upload. Foi assim que a divergência da v1.0.1 (instalador reportando 1.0.0) deixou de ser possível sem o build falhar.

### Publicando uma release

O fluxo inteiro — subir a versão, commitar, criar a tag, publicar, esperar o CI e conferir os assets — está em [`tools/release.py`](tools/release.py). Rode a partir de `main`, com a árvore limpa e o `gh` autenticado (`gh auth login`):

```powershell
python tools/release.py --bump patch --notes-file NOTAS.md --readme
python tools/release.py --version 1.1.0 --notes "..." --readme
python tools/release.py --bump patch --dry-run    # só mostra o plano
```

O que o script faz:

1. exige branch `main` limpa, `gh` autenticado e a tag ainda inexistente;
2. troca a linha `__version__` de `version.py` e o fallback `AppVersion` de `installer/SimplyMonitorGPU.iss` (e, com `--readme`, insere a seção de release no README);
3. commita, faz push e cria a release apontando para o commit enviado;
4. espera o workflow do evento `release` e mostra o passo que falhou, se houver;
5. espera os **dois** workflows do evento `release` (Windows e Linux) e falha se algum não rodar;
6. baixa os quatro assets, compara o `sha256` com o digest da API e confere `FileVersion`/`ProductVersion` dos `.exe` com a versão da tag.

Ele nunca força nada: se a tag já existir, se o CI falhar ou se algum binário reportar outra versão, o script para com erro em vez de reescrever histórico.

### Assinatura de código

Sem certificado, o SmartScreen avisa na primeira execução. Para assinar, é preciso um certificado de assinatura de código (por exemplo, Azure Trusted Signing ou um certificado EV) e então:

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 `
  /f certificado.pfx /p <senha> dist\monitorGPU.exe installer\Output\SimplyMonitorGPU-Setup-<versão>.exe
```

A ordem correta é assinar o executável **antes** de compilar o instalador, e assinar o instalador depois. O certificado nunca deve entrar no repositório: use um segredo do repositório e o `signtool` no CI.

## Estrutura do projeto

```
monitorGPU.py                     App (Tkinter + psutil + NVML + bandeja)
version.py                        Fonte única da versão
themes.py                         Temas de decoração (paleta + layout)
settings.py                       Preferências: tema e posição da janela
system_info.py                    Helpers puros: discos, posição, versão, VRAM, temperatura, rede e internet
requirements.txt                  Dependências de execução/build
assets/icon.ico                   Ícone do app: executável, instalador e atalhos (Windows)
assets/icon.png                   Ícone 1024x1024: janela, bandeja e executável Linux
assets/icons/icon-<N>.png         Ícone em tamanhos hicolor 16 a 512 (menu, AppImage e install.sh)
installer/SimplyMonitorGPU.iss    Script do instalador (Inno Setup)
tests/test_core.py                Testes de lógica pura e de consistência de versão
tests/test_release.py             Testes do script de release
tests/ui_smoke.py                 Teste de UI: 0, 1, 3 discos + temas + persistência
tools/make_icon.py                Gera o ícone (monitor com as barras do app) em PNG, ICO e hicolor
tools/make_version_files.py       Gera o recurso de versão do executável
tools/release.py                  Publica a release e confere os assets
tools/capture_screenshot.py       Captura real da janela e dos temas para o README
packaging/linux/install.sh        Instalação por usuário no Linux (atalho, ícone e autostart)
requirements-linux.txt            Dependências de execução no Linux
.github/workflows/build.yml       CI Windows: testes, screenshot, exe, instalador e release
.github/workflows/linux.yml       CI Linux: testes, smoke com Xvfb, binário e anexo na release
docs/screenshot.png               Screenshot usado neste README
```

## Limitações

- As métricas de GPU usam o **primeiro** dispositivo NVIDIA (`nvmlDeviceGetHandleByIndex(0)`).
- Temperatura de CPU depende de LibreHardwareMonitor/OpenHardwareMonitor; sem eles a linha mostra apenas o uso.
- A velocidade de rede soma todas as interfaces que não são loopback (pode incluir tráfego entre máquinas virtuais e containers) e a latência usa TCP a IPs públicos, sem ICMP/DNS, atualizada a cada 5 segundos.
- A lista considera unidades locais retornadas pelo `psutil` (`all=False`); unidades de CD-ROM são ignoradas.
- O app não possui tela de configuração; tema e posição são as únicas preferências, e o restante das cores/tamanhos está em `themes.py` e no código.
- No Linux é preciso XWayland (o Tk não tem backend Wayland); as bibliotecas X (`libxcb`, `libX11`, `libXext`, `libXrender`, `libXft`, `libXss`) vão embutidas no binário e no AppImage. A bandeja depende de GTK/AppIndicator.
- A atualização automática só troca executável ou AppImage; rodando pelo código-fonte é preciso atualizar com `git pull`.

## Licença

[MIT](LICENSE) © 2026 brodrigos.

## Release v1.0.13

- **Correção da atualização automática**: quando a API do GitHub falha (limite de 60 consultas por hora por IP, bloqueio de `api.github.com` ou erro de rede), o app agora lê a página pública de releases do `github.com` (`releases/latest` + `expanded_assets`) para obter a versão, os links dos assets e o `sha256`, e segue com a atualização normalmente.
- O aviso **Verificar atualizações** passa a mostrar o motivo real da falha (ex.: `HTTP 403`, tempo esgotado) e o link para baixar a release manualmente.
- Testes novos em `tests/test_updater.py` cobrem o plano B sem rede (parser do HTML e falha da API) e a formatação dos erros.
- Quem está numa versão antiga (como a 1.0.9) e não consegue consultar o GitHub precisa instalar esta versão uma vez manualmente; depois disso a atualização automática já usa o plano B.

## Release v1.0.12

- **Velocidade de rede**: nova linha **REDE** com download e upload em tempo real (`↓1,2M/s ↑0,3M/s`), somando todas as interfaces sem o loopback; a barra fica cheia em 10 MB/s.
- **Internet**: nova linha **PING** com status e latência (`Conectado · 12 ms` ou `Sem internet`), conferida a cada 5 s por uma conexão TCP a IPs públicos (`1.1.1.1:443`, `8.8.8.8:53`, `9.9.9.9:443`) numa thread separada; a barra vai até 200 ms e muda de cor: verde abaixo de 100 ms, amarelo até 160 ms e vermelho acima disso ou sem internet.
- As duas linhas entram nos 6 temas, com sparkline quando o tema tem; a linha PING usa as mesmas faixas de cor dos discos.
- Testes novos em `tests/test_core.py` (taxas, formatação e latência TCP) e no `tests/ui_smoke.py`; screenshots do README atualizados pelo CI.
- Sem dependências novas: usa `psutil` (já usado) e `socket` da biblioteca padrão.

## Release v1.0.11

- **Ícone novo para o app**: desenho novo (monitor com as barras de uso) gerado por `tools/make_icon.py` em `assets/icon.png` (1024x1024), `assets/icon.ico` com todos os tamanhos do Windows (16 a 256) e PNGs em `assets/icons/icon-<N>.png` (16 a 512).
- **Windows**: o executável, o portátil, o instalador e os atalhos usam o novo `icon.ico`; a janela e o ícone da bandeja usam o PNG.
- **Linux**: o AppImage agora traz o ícone em todos os tamanhos hicolor (16 a 512), `.DirIcon` e `simplymonitorgpu.png` na raiz, com `Icon=simplymonitorgpu` no `.desktop`; o `install.sh` instala o mesmo conjunto em `~/.local/share/icons/hicolor`. O binário e o AppImage levam o ícone, o pystray e o Pillow embutidos: a bandeja funciona com GTK/AppIndicator ou, sem ele, pelo backend Xorg (Xlib).
- `install.sh` agora é executável (como o README manda usar), copia `updater.py` (faltava desde a v1.0.9) e avisa se faltar pystray; `requirements-linux.txt` inclui `pystray`.
- CI Linux confere `assets/icon.png` e pystray embutidos no binário e o `.desktop`, `.DirIcon` e PNGs hicolor dentro do AppImage; testes novos em `tests/test_core.py`.

## Release v1.0.10

- **Progresso do download na atualização automática**: durante o download (~20 MB) uma janela pequena mostra a versão que está sendo baixada, uma barra de progresso e o texto `5,0 / 20,0 MB (31%)`. O título do ícone da bandeja também mostra `SimplyMonitorGPU <versão> — baixando atualização 31%`.
- O download continua numa thread separada: overlay e bandeja seguem responsivos, e a janela de progresso fica por cima. Se o servidor não informar o tamanho, a janela mostra só os MB baixados.
- `updater.download()` ganhou o parâmetro opcional `progress(done, total)` e as funções `progress_percent`/`progress_text`; novos testes em `tests/test_updater.py` e checagem da janela em `tests/ui_smoke.py`.

## Release v1.0.9

- **Atualização automática**: ao abrir (cerca de 3 s depois) e no menu **Verificar atualizações**, o app consulta a última release do GitHub e, se houver versão nova, pergunta se pode baixar e atualizar agora.
- **Windows**: baixa `SimplyMonitorGPU-Portable-<versão>.exe`, confere o `sha256` informado pela release e, ao fechar, um script PowerShell troca o exe em uso (instalado ou portátil) e reabre o app.
- **Linux**: baixa `SimplyMonitorGPU-Linux-<versão>` ou `SimplyMonitorGPU-<versão>-x86_64.AppImage`, confere o `sha256`, substitui o arquivo em uso e reabre o app; o AppImage precisa estar num diretório em que você possa escrever.
- Rodando pelo código-fonte nada é trocado: o app só avisa e abre a página de releases.
- Novo módulo `updater.py`, com testes em `tests/test_updater.py`.

## Release v1.0.8

- **Build do AppImage reproduzível**: `packaging/linux/build_appimage.sh` fixa o `appimagetool` 1.9.1 e o runtime tipo 2 na versão `20251108` (passado por `--runtime-file`), em vez de baixar do canal `continuous`. `APPIMAGETOOL` e `APPIMAGE_RUNTIME` continuam aceitando arquivos locais.
- Sem mudanças de comportamento do app em relação à v1.0.7: CPU, RAM, GPU, VRAM, discos, bandeja, XWayland/X11, aviso de biblioteca ausente e suporte a CachyOS/EndeavourOS/Arch seguem iguais.

## Release v1.0.7

- **AppImage**: novo anexo `SimplyMonitorGPU-<versão>-x86_64.AppImage`, gerado por `packaging/linux/build_appimage.sh` com `AppRun`, ícone e entrada `.desktop`; roda no EndeavourOS/Arch com `fuse2` (ou com `--appimage-extract-and-run`) e leva Python, Tk e bibliotecas X embutidos.
- **`libxcb.so.1` embutido no binário Linux**: o PyInstaller deixava essa biblioteca de fora; agora o `ImportError: libxcb.so.1` não acontece nem em sistema sem as bibliotecas X.
- O CI Linux confere as bibliotecas embutidas, roda o AppImage com `--version` e anexa o binário e o AppImage à release.
- `tools/release.py` passa a baixar e conferir os quatro assets da release.

## Release v1.0.6

- **Aviso de biblioteca ausente**: quando falta `libxcb`, `libX11` ou outra biblioteca X (ou o `tkinter`), o app mostra uma mensagem clara com a biblioteca que falta, o comando `pacman` para instalar e a dica do XWayland, em vez de um traceback.
- `--version`/`-V` passa a funcionar mesmo sem as bibliotecas X/Tk instaladas.
- **EndeavourOS**: passa a ser citado como distro Arch-based suportada, junto com CachyOS e Arch, no README, no instalador e nas mensagens de erro.
- O `packaging/linux/install.sh` avisa se faltar `python-gobject`/AppIndicator (bandeja) e o README mostra as dependências via `pacman` e como rodar pelo código-fonte sem o `pip` do sistema.

## Release v1.0.5

- **Versão Linux (CachyOS, EndeavourOS, Arch e Wayland)**: o overlay roda pelo XWayland, com GPU AMD/Intel pelo sysfs, VRAM por sysfs ou `nvidia-smi`, temperatura da CPU pelo `psutil` e discos filtrados (sem snap, containers, EFI e subvolumes repetidos).
- Instalação por usuário no Linux: `packaging/linux/install.sh` cria atalho, entrada no menu e opção de iniciar com a sessão.
- A release passa a trazer `SimplyMonitorGPU-Linux-<versão>` (arquivo único, sem instalação), gerado pelo CI Linux.
- `tools/release.py` espera os dois workflows do evento `release` e confere os três assets.

## Release v1.0.4

- Discos mostram a capacidade total em GB/TB e a barra muda de cor: verde abaixo de 50%, amarelo de 50% a 80% e vermelho acima de 80%.
- Linhas de disco não usam mais sparkline; o mini-histórico fica só em CPU, RAM, GPU e VRAM.
- Menu **Sobre** passa a mostrar o autor: "by Brodrigos".
- Anexos da release trazem a versão no nome: `SimplyMonitorGPU-Setup-1.0.4.exe` e `SimplyMonitorGPU-Portable-1.0.4.exe`.

## Release v1.0.3

- **Temas de decoração**: Escuro, Neon, Vidro, Papel, Compacto e Detalhado, com sparkline de 60 s nas métricas.
- Ícone na bandeja com **Ocultar/Mostrar**, menu **Tema**, **Verificar atualizações** e **Sobre** com a versão.
- Tema e posição da janela são lembrados entre execuções, sempre dentro dos monitores atuais.
- Instância única: abrir o executável de novo não cria um segundo overlay.
- Consciência de DPI: sem texto borrado em telas com 125%/150% de escala.
- VRAM em placas AMD/Intel: total lido do registro (`qwMemorySize`) em vez do `AdapterRAM` de 32 bits; sem medição confiável o app mostra só o usado, sem inventar porcentagem.
- Temperatura de CPU exibida quando há LibreHardwareMonitor/OpenHardwareMonitor.
- Executável portátil agora tem recurso de versão; tag, exe e instalador compartilham a mesma fonte (`version.py`) e o CI falha se divergirem.

## Release v1.0.2

- Instalador passa a reportar a própria versão do release: `1.0.2` (`AppVersion` e `VersionInfoVersion`) em vez de `1.0.0`.
- Sem mudanças de comportamento em relação à v1.0.1: ícone próprio, discos, reescaneamento, menu **Sair**.

## Release v1.0.1

- Ícone próprio do SimplyMonitorGPU no executável, no instalador e nos atalhos.
- Sem mudanças de comportamento em relação à v1.0.0: discos, reescaneamento, menu **Sair**.

## Release v1.0.0

- Primeira versão publicada com leitura de discos locais e porcentagem por unidade.
- Fechamento pelo menu de botão direito → **Sair**.
- Reescaneamento periódico de discos (5 s).
- Instalador Windows com inicialização automática no logon.
