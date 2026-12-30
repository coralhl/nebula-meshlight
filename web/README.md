# Nebula Meshlight Web UI

React + TypeScript + Vite панель управления Nebula Meshlight поверх `/api/v1`.

## Разработка

```sh
cd web
npm install
npm run dev
```

Dev-сервер: `http://127.0.0.1:5173`, запросы `/api` проксируются на `http://127.0.0.1:8300`.

## Сборка

```sh
cd web
npm run build
```

Результат в `web/dist`; FastAPI раздаёт его как SPA на `/` (если `web/dist` существует).
