# Control Lab

A private browser-testing dashboard for websites you own or are authorized to test. It starts independent Chromium sessions, displays them as cards, lets you interact with a selected session, and optionally mirrors navigation and safe pointer clicks to selected test sessions.

Default test site: `https://agentcode.freesrv.com`

## Features

- Dark web dashboard with one card per configured browser (10 are configured by default).
- Add sites and browser environments from the dashboard.
- Independent Chromium sessions and screenshots per browser.
- Macro toggle with a selected source and target browsers. It mirrors navigation and safe pointer clicks, but not typing or form submissions.
- Per-site `tailscale: true|false` routing. `true` uses the Tailscale userspace SOCKS5 proxy; `false` uses the runner's direct network.
- Bearer-token API protection.
- GitHub Actions session workflow with GitHub Secrets, Cloudflare Tunnel, optional Tailscale Exit Node, and a six-hour job timeout.

## Run through GitHub Actions (recommended for this setup)

This project includes `.github/workflows/control-lab.yml`. It is manually started from **GitHub → Actions → Control Lab Session → Run workflow**. The job runs on an Ubuntu GitHub-hosted runner and stops automatically when its six-hour timeout is reached or the job is cancelled.

### 1. Add GitHub repository secrets

Open **Repository → Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret | Required? | Purpose |
|---|---:|---|
| `DASHBOARD_TOKEN` | Yes | Bearer token used by the dashboard API. Generate a long random value. |
| `CLOUDFLARE_TUNNEL_TOKEN` | Yes | Token for an already-created Cloudflare Tunnel. |
| `TAILSCALE_AUTHKEY` | Only if a configured site has `tailscale: true` | Tailscale authentication key. Prefer a short-lived/ephemeral key with minimal permissions. |
| `TAILSCALE_EXIT_NODE` | Only if a configured site has `tailscale: true` | Name or IP address of your approved Tailscale Exit Node. |

No `.env` file is read by the GitHub Actions workflow. The secrets are exposed to the workflow process as environment variables and are not written into the repository or configuration JSON.

### 2. Configure Cloudflare Tunnel

Create a Cloudflare Tunnel in your Cloudflare Zero Trust dashboard and configure its public hostname to forward to:

`http://localhost:8000`

Add a Cloudflare Access application/policy for that hostname and restrict it to your own identity. Keep the `DASHBOARD_TOKEN` protection enabled as a second layer. The tunnel token is read from `CLOUDFLARE_TUNNEL_TOKEN`.

### 3. Configure Tailscale only if needed

For any site whose `tailscale` field is `true`, add both `TAILSCALE_AUTHKEY` and `TAILSCALE_EXIT_NODE`. The workflow starts Tailscale in userspace networking mode with a SOCKS5 listener at `127.0.0.1:1055`, authenticates the runner, and selects the configured Exit Node. Browser sessions for sites with `tailscale: false` do not use that proxy.

The Exit Node must already be approved and available to the Tailscale account. If all sites use `tailscale: false`, the Tailscale secrets are not needed.

### 4. Start the six-hour session

1. Push the project to your GitHub repository.
2. Add the required repository secrets.
3. Open the **Actions** tab.
4. Select **Control Lab Session**.
5. Click **Run workflow**.
6. Open the Cloudflare hostname configured for the tunnel and enter the `DASHBOARD_TOKEN` when prompted.

The workflow is configured with `timeout-minutes: 360`. GitHub-hosted runners are temporary: all browser sessions and the dashboard stop when the job ends. Starting another run cancels the previous Control Lab session.

## Local development (optional)

For local testing only, a `.env` file can still be used:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install '.[dev]'
playwright install --with-deps chromium
cp .env.example .env
# Set DASHBOARD_TOKEN in .env, then:
set -a; . ./.env; set +a
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The GitHub Actions workflow does not use `.env`.

## Browser and site configuration

Edit `config/sites.json` before running the workflow:

```json
{
  "settings": {
    "max_browsers": 10,
    "default_timeout_ms": 20000,
    "headless": true,
    "default_site_id": "agent-code"
  },
  "sites": [
    {
      "id": "agent-code",
      "name": "Agent Code",
      "url": "https://agentcode.freesrv.com",
      "tailscale": false,
      "enabled": true
    }
  ],
  "browsers": [
    {"id": "browser-01", "name": "Browser 01", "site_id": "agent-code", "enabled": true}
  ]
}
```

A browser is assigned to one site, so per-site network routing is selected when that browser starts. Use separate browser environments for sites that require different routing policies.

## Security and intended use

- Use this tool only with websites you own or are authorized to test.
- Keep Cloudflare Access enabled; a tunnel by itself is not an access policy.
- Never commit `.env`, Tailscale auth keys, Cloudflare tunnel tokens, or dashboard tokens.
- Use dedicated test accounts and test data. The macro intentionally does not replicate form typing or submission clicks.

## API overview

- `GET /api/health` — health check.
- `GET /api/state` — sites, browsers and macro state (token required).
- `POST /api/browsers/start` — start all configured browsers.
- `POST /api/browsers/{id}/start|stop` — manage one browser.
- `GET /api/browsers/{id}/screenshot` — JPEG screenshot as base64.
- `POST /api/browsers/{id}/navigate` — navigate within the configured site's host.
- `POST /api/browsers/{id}/click` — click a coordinate in the browser viewport.
- `PUT /api/macro` — enable/disable macro and select source/targets.
- `POST /api/sites` — add a site.
- `POST /api/browsers` — add a browser.

All API endpoints except `/api/health` require `Authorization: Bearer <DASHBOARD_TOKEN>`.
