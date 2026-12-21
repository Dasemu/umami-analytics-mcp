# umami-analytics-mcp

MCP server that exposes Umami analytics data (websites, pageviews, metrics, active
visitors) as tools, over streamable-HTTP.

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in your Umami credentials
python server.py
```

See `docs/` for architecture notes and `CLAUDE.md` for conventions and commands.

## Deploying with remote-mcp-manager

This server is meant to run behind [remote-mcp-manager](https://github.com/Dasemu/remote-mcp-manager),
which builds it with Nixpacks (`nixpacks.toml`), runs it in a container and exposes it at an
authenticated `https://<your-domain>/mcp/<slug>` URL guarded by a bearer token.

1. In the manager, install from this repo's URL. It reads the variables from `.env.example`.
2. Fill in the required variables (`UMAMI_HOST`, `UMAMI_USERNAME` and `UMAMI_PASSWORD`). Leave `HOST`/`PORT` alone: the manager injects them.
3. Build, deploy, then point your MCP client at the manager's `/mcp/<slug>` URL with its token.

The server has **no authentication of its own**; never expose its port directly.
