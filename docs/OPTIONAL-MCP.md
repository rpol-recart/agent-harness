# Опциональные MCP

Основной шаблон подключает только tool-discovery. Exa, zread и web-reader можно включить
через installer, если есть свои учётные записи и ключи. Получите актуальные URL/схемы
у провайдера; ключи сервиса tool-discovery для них не подходят. Не копируйте чужие credentials.

## Поля installer'а (opt-in)

Installer читает эти поля только из `.env`/`--env-file`; интерактивный ввод спрашивает
только три обязательных поля. Отсутствие поля = сервер не добавляется: поведение с тремя
обязательными полями не меняется. Неизвестные и повторные поля отклоняются.

| Поле | Обязательно | Назначение |
|---|---|---|
| `EXA_MCP_URL` | нет | Включает сервер `exa` (`type: remote`, без headers) |
| `ZREAD_MCP_URL` | нет | Включает сервер `zread` |
| `ZREAD_API_KEY` | при `ZREAD_MCP_URL` | Bearer-ключ для `zread` |
| `WEB_READER_MCP_URL` | нет | Включает сервер `web-reader` |
| `WEB_READER_API_KEY` | при `WEB_READER_MCP_URL` | Bearer-ключ для `web-reader` |

Правила для URL: HTTPS; HTTP допустим только для loopback (`localhost`, `127.0.0.1`, `::1`);
credentials в URL, query и fragment запрещены. Ключ без URL отклоняется (иначе секрет был бы
молча отброшен), URL без требуемого ключа — тоже, с именем недостающего поля.
Сгенерированные entries попадают в `mcp.servers` после `tool-discovery` с `disabled: false`.

## Пример `.env`

```bash
TOOL_DISCOVERY_URL=https://your-server/mcp
TOOL_DISCOVERY_API_KEY=tdk_YOUR_KEY
AGENT_MODEL=provider/model-id
EXA_MCP_URL=https://exa-provider.example/mcp
ZREAD_MCP_URL=https://zread-provider.example/mcp
ZREAD_API_KEY=zread_YOUR_KEY
WEB_READER_MCP_URL=https://web-reader.example/mcp
WEB_READER_API_KEY=reader_YOUR_KEY
```

```bash
chmod 600 .env
./install.sh --env-file .env
```

`.env` не коммитьте. Ключи попадают в `~/.config/opencode/opencode.json` (0600) и в бэкапы
`harness-backup-<UTC>/` (0600); при повторной установке без изменений бэкапы не создаются.

## Ручная альтернатива

Если installer не используется, те же entries можно добавить в `mcp.servers` вручную
(выключенные примеры; реальные URL предоставляет провайдер):

```json
{
  "exa": {"type":"remote", "url":"{env:EXA_MCP_URL}", "disabled":false},
  "zread": {"type":"remote", "url":"{env:ZREAD_MCP_URL}", "disabled":false,
    "headers":{"Authorization":"Bearer {env:ZREAD_API_KEY}"}},
  "web-reader": {"type":"remote", "url":"{env:WEB_READER_MCP_URL}", "disabled":false,
    "headers":{"Authorization":"Bearer {env:WEB_READER_API_KEY}"}}
}
```

При повторном запуске installer заменяет глобальный JSON: opt-in серверы должны быть в его
входных env-полях, иначе они исчезнут. Собственные правки храните в бэкапе или проектном конфиге.
Smoke-проверка installer'а касается только tool-discovery (`search_skills`/`load_skill`);
доступность опциональных серверов проверяется отдельно.

После создания сессии проверьте MCP через `/mcps` в TUI или `opencode mcp list`
в том же shared-сервере (особенность 2.2.7 описана в README). Orchestrator и read-only советники
не получают прямой web/execute доступ: web-исследование делегируется разрешённому исполнителю.
Реальную схему каждого нового tool обнаруживайте до использования.