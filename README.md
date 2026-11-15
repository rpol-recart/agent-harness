# Agent harness

Команда из девяти агентов OpenCode + remote MCP tool-discovery. Один обязательный MCP,
skills через сервис; модели и их ключи выбирает пользователь. Контракты ролей — [agents2/](agents2/README.md).

## Правила коммуникации

С v1.1.0 [AGENTS.md](AGENTS.md#правила-коммуникации-и-контекста) и все девять промптов
agents2 требуют сохранять полные формулировки требований, фактов и решений, не сжимать контекст,
писать без вводных, повторов и воды. В отчётах указываются пути, команды, значения и источники;
запрещённые выражения перечислены в AGENTS.md. Структурные поля Result/Evidence сохранены.
После обновления запустите installer и создайте новую сессию OpenCode.

## Установка за 5 минут

Требования: Linux/macOS, bash, git, python3 ≥3.9, доступ к MCP-серверу и персональный
API-ключ администратора. Цель пяти минут — настройка при уже выданных доступах; выдача
ключей и LLM-авторизация в неё не входят.

`install.sh` ставит OpenCode v2 сам, если CLI отсутствует: pinned `2.2.7`
(`OPENCODE_VERSION=2.2.x ./install.sh` — другая версия), затем `~/.opencode/bin` добавляется
в PATH текущего запуска. Ручная альтернатива — v2-установщик, старый
`https://opencode.ai/install` ставит 1.x:

```bash
curl -fsSL https://opencode.ai/v2/install | bash -s -- --version 2.2.7 --no-modify-path
export PATH="$HOME/.opencode/bin:$PATH"
```

1. Доступ к приватному git: `gh auth login` и `gh auth setup-git`, либо PAT через credential manager.
   Не вставляйте PAT в URL клонирования, shell history или файлы проекта.
2. `git clone <private-repository-url> agent-harness && cd agent-harness`
3. `./install.sh` — если OpenCode отсутствует, он ставится автоматически (v2, 2.2.7), затем
   введите MCP URL (`https://your-server/mcp`), API-ключ (ввод скрыт),
   модель `provider/model-id`. Или подготовьте файл данных:

   ```bash
   cp .env.example .env
   chmod 600 .env
   # Отредактируйте .env своим редактором. Не коммитьте его.
   ./install.sh --env-file .env
   ```

   Опциональные MCP (exa, zread, web-reader) включаются только полями файла данных:
   `EXA_MCP_URL`, `ZREAD_MCP_URL`+`ZREAD_API_KEY`, `WEB_READER_MCP_URL`+`WEB_READER_API_KEY`.
   Таблица полей и пример — [docs/OPTIONAL-MCP.md](docs/OPTIONAL-MCP.md).

   `AGENT_MODEL` — актуальная модель вашего провайдера; устаревшие id (например,
   `gemini-4-argon`) отвечают HTTP 410 — сверьтесь с `opencode models` перед установкой.

4. `opencode auth login` — обязательный пост-шаг: выберите провайдера модели и войдите
   (интерактивно; MCP-ключ tool-discovery его не заменяет). Ключ хранит сам OpenCode;
   альтернатива — env-переменная провайдера по его документации. В шаблоне ключей LLM нет.
5. `opencode` — default agent: orchestrator. Запросите задачу, утвердите направление и план.

Installer читает из `.env` рядом с install.sh или `--env-file` три обязательных поля
(`TOOL_DISCOVERY_URL`, `TOOL_DISCOVERY_API_KEY`, `AGENT_MODEL`) и опциональные MCP-поля;
неизвестные и повторные поля отклоняются. Shell-код, `export`, подстановки `$VAR`/`$(...)`
и inline-комментарии не поддерживаются и не исполняются. Интерактивный ввод не записывается
в репозиторий и не спрашивает опциональные MCP-поля. Для обновления URL/ключа/модели
запустите installer снова.

## Что устанавливается

`~/.config/opencode/{opencode.json,AGENTS.md,agents2/*.md}`. Installer предназначен для HOME,
не для переопределённого XDG_CONFIG_HOME; снимите override при обычном запуске OpenCode.
JSON генерируется из шаблона: env-поля заменяются безопасно через JSON, file-ссылки сохраняются.
Конфиг содержит Bearer-ключ и имеет права **0600**; не публикуйте конфиг и его бэкапы.
Существующие изменяемые файлы сохраняются в `harness-backup-<UTC timestamp>/` (секретные файлы 0600).
Существующий `opencode.jsonc` сохраняется туда и удаляется из активного места, чтобы не перекрывать JSON.
При неизменном вводе повторная установка не создаёт лишних бэкапов, но повторяет smoke.
Auth-store, чужие процессы и проектные preferences не изменяются. Перезапустите старые сессии после установки.

Восстановление: закройте OpenCode, верните нужные файлы из последнего `harness-backup-*`
в `~/.config/opencode/`, сохраните права 0600 для секретов; если вернули jsonc, уберите новый JSON.
Глобальный конфиг заменяется, а не сливается: собственные настройки перенесите из бэкапа вручную.
Проектные конфиги могут перекрывать глобальные permissions — проверяйте их перед работой.

## Проверки и безопасность

Installer делает реальный HTTP MCP initialize → notifications/initialized → tools/list и
требует search_skills/load_skill. Ошибка подключения завершает установку с ненулевым кодом;
файлы остаются для диагностики, бэкапы сохраняются. Проверка без LLM:

```bash
python3 scripts/smoke.py ~/.config/opencode/opencode.json
bash -n install.sh
```

Для проверки самим OpenCode без вызова модели создайте пустую сессию в обычном shared-сервере:

```bash
opencode api POST /api/session --data '{}'
opencode mcp list
```

Это создаёт локальную сессию, но не отправляет запрос LLM. В OpenCode 2.2.7 конфигурационные
MCP-плагины активируются при создании сессии; до этого `mcp list` может показывать пустой список.
`mcp list --standalone` запускает новый сервер без сессии и потому не является надёжным smoke.
В TUI после создания сессии статус можно посмотреть через `/mcps`.

Orchestrator не имеет shell/edit/read/web/execute: он делегирует. Worker имеет полный доступ
в рамках задания без вложенной делегации. Reviewer/architect/scientist: deny-by-default,
разрешённое чтение и только fail-closed read-only proxy. Native skills выключены.
Внешние trackers/KG не обязательны: fallback — `docs/research/`. Профиль задаётся ключом сервиса,
его можно посмотреть через get_profile_info; смену ключа согласуйте с администратором.

## Troubleshooting

- **401**: неверный, истёкший или отозванный API-ключ. Запросите действующий, повторите installer.
- **TLS / address / timeout**: проверьте URL `/mcp`, сертификат, сеть и доступность сервера.
  Не отключайте проверку TLS. HTTP допускается только на loopback для локального smoke.
- **No required tools**: проверьте сервис/профиль ключа; это не проблема LLM-провайдера.
- **Модель не найдена / нет авторизации**: проверьте AGENT_MODEL, `opencode auth login` и документацию
  провайдера; MCP-smoke не проверяет генерацию модели и не расходует LLM-токены.
- **Другая конфигурация/старый MCP**: уберите OPENCODE_CONFIG/XDG overrides, проверьте проектный
  opencode.json, перезапустите OpenCode; для независимого подключения используйте `--standalone`.
- **Installer failed**: проверьте версию CLI, обязательные поля и URL/ключи opt-in MCP, права записи и MCP;
  подробные исключения намеренно не печатаются во избежание утечки ключей.

Опциональные web MCP: [docs/OPTIONAL-MCP.md](docs/OPTIONAL-MCP.md). Installer включает их только
при наличии соответствующих env-полей; из коробки они выключены.
