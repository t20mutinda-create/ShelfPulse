# ShelfPulse frontend

The ShelfPulse frontend is a React application built with Vite.

## Development

From this directory, install dependencies and start Vite:

```powershell
npm install
npm run dev
```

By default, the app connects to `http://127.0.0.1:8000/api`. Start the Django API separately; setup instructions are in the [project README](../README.md).

To point to a different API, create a `.env` file in this directory:

```dotenv
VITE_API_URL=http://127.0.0.1:8000/api
```

Restart Vite after changing environment variables.

## Checks

```powershell
npm run lint
npm run build
```
