# Deploying Slay Search

Slay Search uses Python 3.11+ standard library only, so there are no packages to install.
By default, both servers still bind to `127.0.0.1` so `bash run-benchmark.sh` and local checks keep working unchanged.

Both servers accept `--host` / `HOST` and `--port` / `PORT`, and expose `GET /health` for platform health checks.

## Option 1: Render (recommended, free tier)

`render.yaml` defines two web services:

1. **slay-search-console** — the interactive Slay Search Console (`ui/console.py --no-browser`, offline fixture scenarios, no API keys required).
2. **slay-search-api** — the `agent-search/1` JSON API (`POST /find`, `/inspect`, `/open`).

Steps:
1. In Render, click **New → Blueprint** and select `NischaySai35/slay-search` (after merging this branch).
2. Optionally set `TAVILY_API_KEY` and `SEC_CONTACT` on `slay-search-api` (both are optional; keyless fallback works without them).
3. Click **Apply**.

## Option 2: Railway

Connect the GitHub repository and pick one start command:

- **Console UI:** `python ui/console.py --host 0.0.0.0 --port $PORT --no-browser`
- **API Server:** `python server.py --host 0.0.0.0 --port $PORT`

Health check path: `/health`.

## Option 3: Docker

Build once:

```bash
docker build -t slay-search .
```

Run the **API server** (default):

```bash
docker run --rm -p 8787:8787 slay-search
```

Run the **Slay Search Console**:

```bash
docker run --rm -p 8790:8790 -e APP=console -e PORT=8790 slay-search
```

## Notes

- **Keep `--live` off on public console deployments** unless you intend to expose outbound web searches.
- **Never commit `.env` or API keys.** Pass `TAVILY_API_KEY` and `SEC_CONTACT` via your host's environment variable settings.
- **Benchmark contract:** `run-benchmark.sh` expects the local server on `127.0.0.1:$PORT` via `python3 server.py --port $PORT`; this behavior is unchanged.
