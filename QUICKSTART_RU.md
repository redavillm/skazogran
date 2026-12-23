# Быстрый запуск «Сказограни»

## 1. Установите необходимое

- [Python 3.11+](https://www.python.org/downloads/)
- [Node.js 20+](https://nodejs.org/)

При установке Python на Windows включите опцию **Add Python to PATH**.

## 2. Скачайте проект

Скачайте ZIP-архив с GitHub и распакуйте его либо выполните:

```bash
git clone https://github.com/redavillm/skazogran.git
cd skazogran
```

## 3. Запустите

### Windows

Дважды щёлкните `start.bat` или выполните в PowerShell:

```powershell
.\start.bat
```

### Linux/macOS

```bash
chmod +x start.sh
./start.sh
```

Первый запуск установит зависимости и может занять несколько минут. После запуска откройте:

```text
http://127.0.0.1:8000
```

## 4. Начните игру

Хост создаёт кампанию и передаёт игрокам код или ссылку комнаты. Без дополнительной настройки используется демонстрационный mock-Ведущий — API-ключ не нужен.

Для подключения Ollama, LM Studio или внешнего API скопируйте `.env.example` в `.env` и измените параметры `SKAZOGRAN_LLM_*`.

Пошаговая настройка локальной **Qwen4-35B-A3B Unbound (NVFP4)** через vLLM находится в разделе [«Локальная Qwen4-35B-A3B Unbound (NVFP4)»](README.md#локальная-qwen4-35b-a3b-unbound-nvfp4).

Чтобы остановить сервер, вернитесь в окно терминала и нажмите `Ctrl+C`.

Подробная настройка моделей, сети и резервного копирования описана в [README.md](README.md).
