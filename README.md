# SimplyMonitorGPU

Overlay flutuante e leve para Windows 10/11 que mostra, em tempo real, o uso de **CPU, RAM, GPU, VRAM e dos discos locais** — incluindo a porcentagem de utilização de cada unidade.

![Screenshot do SimplyMonitorGPU](docs/screenshot.png)

## Funcionalidades

- **CPU** — porcentagem de uso total.
- **RAM** — porcentagem e memória usada/total.
- **GPU** — uso e temperatura via NVML (NVIDIA).
- **VRAM** — memória de vídeo usada/total.
- **Discos locais** — uma linha por unidade (`C:`, `D:`, …) com barra e porcentagem de uso.
- **Detecção dinâmica de discos** — o app reescaneia as unidades a cada 5 segundos, então HDs, SSDs e pendrives conectados depois da abertura aparecem (e são removidos ao desconectar) sem reiniciar.
- **Overlay always-on-top** — sem barra de título; arraste com o botão esquerdo para reposicionar.
- **Fechar pelo menu** — clique com o botão direito e escolha **Sair**.

## Requisitos

- Windows 10 ou 11 (64 bits).
- Placa NVIDIA com driver instalado para as métricas de GPU/VRAM via NVML. Sem NVML o app continua funcionando: GPU fica em 0% e a VRAM total é estimada pelo Windows (WMI).
- Python 3.9+ somente se for rodar a partir do código-fonte.

## Instalação

Baixe na página de [releases](https://github.com/brodrigos/SimplyMonitorGPU/releases):

| Arquivo | Descrição |
| --- | --- |
| `SimplyMonitorGPU-Setup.exe` | Instalador (atalhos, desinstalador e opção de iniciar com o Windows). |
| `monitorGPU.exe` | Executável portátil, sem instalação. |

O instalador é **por usuário** (não pede administrador) e oferece:

- atalho no Menu Iniciar;
- atalho opcional na área de trabalho;
- **Iniciar com o Windows** (marcado por padrão), via pasta Inicializar do usuário;
- execução automática ao final da instalação.

> O Windows SmartScreen pode avisar que o executável não é assinado. Isso é esperado em builds sem certificado de assinatura de código: use “Mais informações → Executar assim mesmo”.

### Por que não um serviço do Windows?

Um serviço do Windows roda na **Sessão 0**, isolada, sem acesso à área de trabalho do usuário. Um overlay gráfico iniciado como serviço ficaria invisível. Por isso o instalador registra a inicialização **no logon do usuário**, que é o equivalente funcional correto para um app de bandeja/overlay: ele abre junto com o Windows, sem exigir interação.

## Uso

1. Abra `monitorGPU.exe` (ou o atalho instalado).
2. A janela aparece no canto superior direito, sobre os demais aplicativos.
3. Arraste com o **botão esquerdo** para mover.
4. Para encerrar, clique com o **botão direito** e escolha **Sair**.

Os discos aparecem logo abaixo de VRAM, um por linha. Se uma unidade for conectada ou removida com o app aberto, a lista se atualiza em até 5 segundos e a janela se redimensiona sozinha.

## Rodando a partir do código-fonte

```powershell
python -m pip install -r requirements.txt
python monitorGPU.py
```

## Build

O workflow [`.github/workflows/build.yml`](.github/workflows/build.yml) roda no Windows e, a cada push em `main` ou release publicada, executa:

1. teste de fumaça da interface com **0, 1 e 3 discos** (`tests/ui_smoke.py`), verificando altura da janela, linhas de disco e o menu **Sair**;
2. captura real do screenshot (`tools/capture_screenshot.py`) em `docs/screenshot.png`;
3. build do executável com PyInstaller;
4. compilação do instalador com Inno Setup;
5. upload dos artefatos e, em releases, anexo automático dos arquivos à release.

Para reproduzir localmente no Windows:

```powershell
python -m pip install -r requirements.txt pillow pyinstaller
python tools/make_icon.py
python tests/ui_smoke.py
python tools/capture_screenshot.py
pyinstaller --noconfirm --clean --onefile --windowed --name monitorGPU `
  --icon assets/icon.ico --add-data "assets/icon.ico;assets" monitorGPU.py

choco install innosetup -y
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\SimplyMonitorGPU.iss
```

Arquivos gerados:

- `dist/monitorGPU.exe`
- `installer/Output/SimplyMonitorGPU-Setup.exe`

## Estrutura do projeto

```
monitorGPU.py                     App (Tkinter + psutil + NVML)
requirements.txt                  Dependências de execução/build
assets/icon.ico                   Ícone do app (executável, instalador e atalhos)
assets/icon.png                   Versão PNG do ícone
installer/SimplyMonitorGPU.iss    Script do instalador (Inno Setup)
tests/ui_smoke.py                 Teste de UI: 0, 1 e 3 discos + rescan
tools/make_icon.py                Gera o ícone (tema escuro + barras do app)
tools/capture_screenshot.py       Captura real da janela para o README
.github/workflows/build.yml       CI: teste, screenshot, exe, instalador e release
docs/screenshot.png               Screenshot usado neste README
```

## Limitações

- As métricas de GPU usam o **primeiro** dispositivo NVIDIA (`nvmlDeviceGetHandleByIndex(0)`).
- A lista considera unidades locais retornadas pelo `psutil` (`all=False`); unidades de CD-ROM são ignoradas.
- O app não possui tela de configuração; cores, tamanho e intervalo de atualização são definidos no código.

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
