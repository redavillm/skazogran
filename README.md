# Сказогрань

Локально запускаемая текстовая ролевая игра, где ИИ ведёт кампанию, а ваш компьютер остаётся авторитетным сервером и хранилищем данных. Интерфейс и игровой текст по умолчанию русские. Проект независимый, не является официальным продуктом Wizards of the Coast и использует совместимый материал SRD 5.1 по CC BY 4.0.

Текущий релиз — рабочий вертикальный срез: хост создаёт лобби, игрок входит по коду, проходит одобрение и создаёт персонажа, после чего группа играет свободным текстом. Все броски выполняет сервер, действия идемпотентны, а состояние и журнал переживают перезапуск. Mock-Ведущий работает без ключей и честно помечен в интерфейсе.

## Быстрый запуск

Нужно установить Python 3.11+ и Node.js 20+.

Windows:

```bat
start.bat
```

Linux/macOS:

```sh
chmod +x start.sh
./start.sh
```

Скрипт создаёт `.venv`, ставит зависимости, собирает React-клиент, запускает сервер на `http://127.0.0.1:8000` и открывает браузер. Первый запуск требует интернет только для установки Python/npm-пакетов.

## Ручной запуск для разработки

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
npm --prefix frontend install
npm --prefix frontend run build
python -m uvicorn backend.skazogran.main:app --reload
```

Отдельный Vite dev server:

```powershell
npm --prefix frontend run dev
```

## Настройка модели

По умолчанию используется `mock`: он нужен для тестов, знакомства с потоком игры и запуска без ключей. Это не языковая модель и не выдаётся за неё.

Скопируйте `.env.example` в `.env` и настройте OpenAI-compatible endpoint:

```dotenv
SKAZOGRAN_LLM_PROVIDER=openai_compatible
SKAZOGRAN_LLM_BASE_URL=http://127.0.0.1:11434/v1
SKAZOGRAN_LLM_MODEL=qwen2.5:7b
SKAZOGRAN_LLM_API_KEY=
```

- Ollama: запустите модель, используйте `http://127.0.0.1:11434/v1`.
- LM Studio: включите Local Server, обычно URL `http://127.0.0.1:1234/v1`.
- llama.cpp server: укажите его `/v1` endpoint.
- OpenAI/OpenRouter и другие API: укажите HTTPS base URL, модель и ключ.

При таймауте или невалидном ответе ход не теряется: сервер записывает действие, переключается на безопасный локальный fallback и показывает предупреждение только хосту. Ключ не пишется в БД лобби, экспорт или игровые события.

### Локальная Qwen4-35B-A3B Unbound (NVFP4)

Эта сборка рассчитана прежде всего на NVIDIA Blackwell: RTX 5090, RTX PRO 6000 или B200. Checkpoint занимает около 44 ГБ; для установки желательно иметь не менее 60 ГБ свободного места и 64 ГБ оперативной памяти. На RTX 30/40 и других видеокартах используйте [GGUF-вариант модели](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound-GGUF), а не NVFP4. Точные сведения о сборке и поддерживаемом оборудовании находятся в [карточке NVFP4-модели](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound-NVFP4).

На Windows проще всего запустить модель через Docker Desktop с WSL2 и доступом контейнеров к NVIDIA GPU. Сначала проверьте драйвер:

```powershell
nvidia-smi
```

Затем выполните в терминале Ubuntu/WSL:

```bash
docker run --rm --gpus all --ipc=host \
  -p 8001:8000 \
  -v ~/.cache/huggingface:/root/.cache/huggingface \
  vllm/vllm-openai:qwen4 \
  --model nokeepai/Qwen4-35B-A3B-Unbound-NVFP4 \
  --revision v2.0 \
  --served-model-name qwen4-unbound \
  --tensor-parallel-size 1 \
  --trust-remote-code \
  --max-model-len 32768 \
  --gpu-memory-utilization 0.92 \
  --enable-prefix-caching \
  --enable-auto-tool-choice \
  --tool-call-parser qwen3_coder \
  --reasoning-parser qwen4
```

Первый запуск скачает модель. Её OpenAI-compatible API будет доступен по адресу `http://127.0.0.1:8001/v1`. Порт `8001` выбран потому, что сама игра использует `8000`. Если серверу не хватает памяти, уменьшите `--max-model-len` до `16384`.

Проверьте API из Windows PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8001/v1/models
```

В ответе должна присутствовать модель `qwen4-unbound`. После этого скопируйте `.env.example` в `.env` и замените параметры модели:

```dotenv
SKAZOGRAN_LLM_PROVIDER=openai_compatible
SKAZOGRAN_LLM_BASE_URL=http://127.0.0.1:8001/v1
SKAZOGRAN_LLM_MODEL=qwen4-unbound
SKAZOGRAN_LLM_API_KEY=
SKAZOGRAN_LLM_TIMEOUT=180
```

Полностью перезапустите игру командой `start.bat` или `start.sh`. Пока `SKAZOGRAN_LLM_PROVIDER` имеет значение `mock`, игра не обращается к Qwen и отвечает встроенными демонстрационными репликами.

Тот же сервер можно подключить к OpenCode через `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "qwen-local": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Local Qwen",
      "options": {
        "baseURL": "http://127.0.0.1:8001/v1"
      },
      "models": {
        "qwen4-unbound": {
          "name": "Qwen4 35B A3B Unbound NVFP4"
        }
      }
    }
  }
}
```

В OpenCode выберите модель `qwen-local/qwen4-unbound`. OpenCode и игра будут обращаться к одному процессу vLLM; сам OpenCode модель не запускает. Формат пользовательских провайдеров описан в [документации OpenCode](https://opencode.ai/docs/providers/).

Версия Unbound минимизирует отказы модели, поэтому не отключайте системные ограничения игрового контента при публикации сервера для других пользователей.

## Приглашение игроков

В LAN замените `127.0.0.1` в ссылке на локальный IP хоста и запускайте Uvicorn с `--host 0.0.0.0`. Для доступа через интернет в этом этапе используйте установленный вами Cloudflare Tunnel/ngrok и задайте публичный адрес:

```dotenv
SKAZOGRAN_PUBLIC_URL=https://example.trycloudflare.com
```

Никогда не публикуйте порт напрямую без файрвола. Встроенный tunnel manager с проверяемой установкой `cloudflared` запланирован следующим этапом; приложение ничего не скачивает и не запускает молча.

## Озвучка

В игровой сцене кнопка динамика включает Web Speech API браузера. Текст всегда появляется сразу и не зависит от TTS. Piper, общий аудиокэш и облачные TTS-провайдеры пока не включены.

## Данные и резервное копирование

- База: `data/skazogran.db` (SQLite WAL).
- Кампании: `data/lobbies/<uuid>/campaign.json`, публичная и GM Markdown-версии.
- Секреты провайдера: только `.env`.

Для резервной копии остановите сервер и скопируйте всю папку `data`. Для восстановления верните её на прежнее место. Папка исключена из Git.

## Безопасность

- Токены создаются через криптографический RNG и хранятся только как SHA-256 fingerprints; пароли — PBKDF2-SHA256 с уникальной солью.
- Host/player scopes разделены. GM truth и чужие полные листы не попадают в player state.
- Origin WebSocket проверяется; CORS ограничен; включены CSP, frame, MIME и permissions headers.
- Размеры полей валидируются Pydantic; есть rate limit и ограничение WebSocket сообщений.
- Append-only event log и `idempotency_key` не позволяют повторно применить действие после реконнекта.

Для реального публичного сервера рекомендуется завершить TLS на туннеле, установить пароль комнаты и не передавать host token. Текущий threat model и границы этапа описаны в [спецификации](docs/specification.md).

## Проверки

```powershell
pytest
npm --prefix frontend run build
```

Backend-тесты проходят полный сценарий, проверяют фильтрацию секретов, пароль, идемпотентность, серверный бросок и стоп-слово.

## Что реализовано и что дальше

Детальная фиксация объёма находится в [docs/limitations.md](docs/limitations.md), принятые решения — в [docs/assumptions.md](docs/assumptions.md). Следующий инженерный этап: полноценная data-driven боевая state machine и расширение SRD-набора до уровней 1–5, затем Campaign Bible/память/FTS5 и tunnel/TTS managers.

## Лицензия и атрибуция

Материал SRD 5.1 используется по Creative Commons Attribution 4.0. См. [LICENSE-SRD.md](LICENSE-SRD.md). Собственный код проекта на этом этапе предоставляется для локальной разработки и оценки; перед публичным релизом следует добавить выбранную лицензию кода.
