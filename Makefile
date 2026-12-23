# YouTube Music Downloader — tarefas do projeto
#
# Uso: make <alvo> [VARIAVEL=valor]
# Exemplos:
#   make install
#   make run
#   make test
#   make download URL="https://www.youtube.com/watch?v=..." FORMAT=mp3 QUALITY=320
#   make installer
#
# No Windows, instale o GNU Make (winget install GnuWin32.Make ou
# choco install make) e rode os alvos num terminal com make no PATH.

PY      ?= python
PIP     ?= $(PY) -m pip
APP     := app.py

# Parâmetros do download/conversão pelo terminal
URL     ?=
FORMAT  ?= mp3
QUALITY ?= 320
OUTPUT  ?=
PLAYLIST ?=

# Monta as opções opcionais da CLI
OPCOES_CLI := --format $(FORMAT) --quality $(QUALITY)
ifneq ($(OUTPUT),)
OPCOES_CLI += --output "$(OUTPUT)"
endif
ifeq ($(PLAYLIST),1)
OPCOES_CLI += --playlist
endif

.DEFAULT_GOAL := help
.PHONY: help install update run download convert test test-verbose \
        check lint installer site clean distclean

help: ## Mostra esta ajuda
	@$(PY) -c "print('YouTube Music Downloader - alvos disponiveis:'); print('  make install        Instala as dependencias (requirements.txt)'); print('  make update         Atualiza as dependencias'); print('  make run            Abre a interface grafica'); print('  make download       Baixa pelo terminal: URL=... [FORMAT=mp3] [QUALITY=320] [OUTPUT=pasta] [PLAYLIST=1]'); print('  make convert        Converte/corrige os MP4 de OUTPUT'); print('  make test           Roda os testes unitarios'); print('  make test-verbose   Roda os testes com detalhes'); print('  make check          Compila todos os .py (checagem de sintaxe)'); print('  make installer      Gera o instalador Windows'); print('  make site           Serve a pagina em http://localhost:8000/site/'); print('  make clean          Apaga caches do Python'); print('  make distclean      clean + apaga build/ do instalador')"

install: ## Instala as dependências
	$(PIP) install -r requirements.txt

update: ## Atualiza as dependências
	$(PIP) install --upgrade -r requirements.txt

run: ## Abre a interface gráfica
	$(PY) $(APP)

download: ## Baixa pelo terminal (URL obrigatória)
ifeq ($(URL),)
	@echo Erro: informe a URL. Exemplo:
	@echo   make download URL="https://www.youtube.com/watch?v=..." FORMAT=mp4
	@exit 1
endif
	$(PY) $(APP) "$(URL)" $(OPCOES_CLI)

convert: ## Converte/corrige os MP4 existentes (OUTPUT=pasta, FORMAT=mp3|m4a|opus|mp4)
	$(PY) $(APP) --convert-existing $(OPCOES_CLI)

test: ## Roda os testes unitários
	$(PY) -m unittest discover -s tests

test-verbose: ## Roda os testes unitários com detalhes
	$(PY) -m unittest discover -s tests -v

check: ## Checagem de sintaxe de todos os arquivos Python
	$(PY) -m py_compile $(APP) build_installer.py youtube_downloader/*.py tests/*.py
	@echo Sintaxe OK.

lint: check ## Alias de check

installer: ## Gera o instalador Windows
	$(PY) build_installer.py

site: ## Serve a página de download localmente
	$(PY) -m http.server 8000

clean: ## Apaga caches do Python
	$(PY) -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]; [p.unlink() for p in pathlib.Path('.').rglob('*.pyc')]"
	@echo Caches apagados.

distclean: clean ## clean + apaga a pasta build/ do instalador
	$(PY) -c "import shutil; shutil.rmtree('build', ignore_errors=True)"
	@echo Build apagado.
