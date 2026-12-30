# Nebula Meshlight Web UI

React + TypeScript + Vite панель управления Nebula Meshlight поверх `/api/v1`.

## Разработка

```sh
cd frontend
npm install
npm run dev
```

Dev-сервер: `http://127.0.0.1:5173`, запросы `/api` проксируются на `http://127.0.0.1:8300`.

## Сборка

```sh
cd frontend
npm run build
```

Результат в `frontend/dist`; FastAPI раздаёт его как SPA на `/` (если `frontend/dist` существует).
