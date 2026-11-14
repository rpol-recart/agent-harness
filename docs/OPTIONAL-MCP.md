# Опциональные MCP

Основной шаблон подключает только tool-discovery. Exa, zread и web-reader можно подключить
отдельно, если есть свои учётные записи и ключи. Получите актуальные URL/схемы у провайдера;
ключи сервиса tool-discovery для них не подходят. Не копируйте чужие credentials.

Пример выключенных entries для ручного слияния в `mcp.servers` вашего конфига
(включайте по одному после настройки env; реальные URL предоставляет провайдер):

```json
{
  "exa": {"type":"remote", "url":"{env:EXA_MCP_URL}", "disabled":true},
  "zread": {"type":"remote", "url":"{env:ZREAD_MCP_URL}", "disabled":true,
    "headers":{"Authorization":"Bearer {env:ZREAD_API_KEY}"}},
  "web-reader": {"type":"remote", "url":"{env:WEB_READER_MCP_URL}", "disabled":true,
    "headers":{"Authorization":"Bearer {env:WEB_READER_API_KEY}"}}
}
```

Installer не читает эти env-поля и при повторном запуске заменяет глобальный JSON: добавляйте
опциональные entries после установки или храните их в своём отдельном проектном конфиге.
После создания сессии проверьте MCP через `/mcps` в TUI или `opencode mcp list`
в том же shared-сервере (особенность 2.2.7 описана в README). Orchestrator и read-only советники
не получают прямой web/execute доступ: web-исследование делегируется разрешённому исполнителю.
Реальную схему каждого нового tool обнаруживайте до использования.
