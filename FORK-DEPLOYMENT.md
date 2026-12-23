# Deploy the fork from source

This guide concerns the downstream changes. The upstream
[v6.1.6 documentation](https://github.com/fwerkor/local-shell-mcp/tree/v6.1.6/docs)
covers the controller, OAuth, worker enrollment, remote desktop and MCP management.

## Build a local controller

Use a fresh checkout, a distinct Compose project and a free loopback port. Docker Compose builds the image from this checkout; no official downstream package or container registry is required.

Generate dedicated OAuth credentials into an ignored, private environment file.
Do not reuse credentials from another installation or commit them to Git.

```bash
umask 077
test ! -e .env.fork || { echo "Environment file already exists"; exit 1; }
{
  printf 'LOCAL_SHELL_MCP_PORT=8766\n'
  printf 'LOCAL_SHELL_MCP_AUTH_MODE=oauth\n'
  printf 'LOCAL_SHELL_MCP_STATE_BACKEND=sqlite\n'
  printf 'LOCAL_SHELL_MCP_OAUTH_ADMIN_PIN=%s\n' "$(openssl rand -hex 16)"
  printf 'LOCAL_SHELL_MCP_OAUTH_JWT_SECRET=%s\n' "$(openssl rand -hex 32)"
  printf 'LOCAL_SHELL_MCP_PUBLIC_BASE_URL=\n'
  printf 'LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL=\n'
  printf 'LOCAL_SHELL_MCP_FORWARDED_ALLOW_IPS=127.0.0.1\n'
} > .env.fork
mkdir -p workspaces/default
docker compose --env-file .env.fork -p lsm-fork up --build -d
```

Open `http://127.0.0.1:8766/ui/`. Keep the credentials private. The integrated WebUI requires SQLite, which is the default for fresh fork Compose installations. The workspace bind mount is local to this checkout and contains controller state; the named credentials volume is scoped to the Compose project. Do not switch an existing controller's state backend without a separate migration. Keep the controller behind a trusted network boundary. Choose another project and port when running more than one installation. Follow the upstream OAuth and worker guides before granting any write or execution permissions.

No tunnel or terminal-only public host is required for a local test. The optional inherited tunnel profile is not started by this command.

## Terminal-only HTTPS/WSS ingress (optional)

A browser-hosted MCP App may not be able to reach the private controller origin. The fork supports an additional HTTPS origin solely for the inline terminal. This is different from the controller's authenticated MCP endpoint.

- Keep the ordinary controller endpoint on its private or appropriately authenticated connector network. Do not change the whole controller's origin to the terminal host.
- Choose a distinct public DNS hostname with valid TLS. Set `LOCAL_SHELL_MCP_TERMINAL_PUBLIC_BASE_URL=https://terminal.example.test` (replace the example hostname) in the controller environment. This only selects the origin; it does not provision infrastructure, a proxy or certificates.
- At the **dedicated** public host, permit only these path/method combinations: `GET` and `OPTIONS` on `/api/ui/terminals`; `POST` and `OPTIONS` on `/api/ui/terminals/start`; and WebSocket upgrade (`GET`) on `/ui/ws/shell`. Deny everything else. The controller also enforces this narrow allowlist for the configured hostname.
- Pass the original Host and HTTPS forwarding metadata via a trusted proxy, preserving the Authorization header and WebSocket subprotocol. Configure trusted forwarding addresses explicitly. Avoid logging authorization headers, WebSocket credentials, command data or session URLs. Do not add a blanket unauthenticated CORS proxy.
- The existing live-channel bearer and selected remote worker are required by the terminal endpoints. A normal OAuth token, a local CLI token or another worker's channel is not a substitute. Keep those permissions separate.

Illustrative Nginx configuration (in the HTTP context, on a host with a loopback-only controller listening at port 8766). Replace the DNS hostname and certificate paths, and configure the required certificate lifecycle. This is not a complete TLS or network-hardening guide.

```nginx
map $http_upgrade $lsm_terminal_connection {
    default upgrade;
    ''      close;
}

server {
    listen 443 ssl;
    server_name terminal.example.test;
    ssl_certificate /etc/ssl/example/fullchain.pem;
    ssl_certificate_key /etc/ssl/example/privkey.pem;

    access_log off;
    proxy_http_version 1.1;
    proxy_set_header Host terminal.example.test;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-Host terminal.example.test;
    proxy_set_header Authorization $http_authorization;
    proxy_set_header Cookie "";
    proxy_hide_header Set-Cookie;
    proxy_buffering off;

    location = /api/ui/terminals {
        if ($request_method !~ ^(GET|OPTIONS)$) { return 405; }
        proxy_pass http://127.0.0.1:8766;
    }
    location = /api/ui/terminals/start {
        if ($request_method !~ ^(POST|OPTIONS)$) { return 405; }
        proxy_pass http://127.0.0.1:8766;
    }
    location = /ui/ws/shell {
        if ($request_method != GET) { return 405; }
        if ($http_upgrade = "") { return 400; }
        proxy_set_header Host terminal.example.test;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-Host terminal.example.test;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header Cookie "";
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $lsm_terminal_connection;
        proxy_set_header Sec-WebSocket-Protocol $http_sec_websocket_protocol;
        proxy_read_timeout 3600s;
        proxy_pass http://127.0.0.1:8766;
    }
    location / { return 404; }
}
```

Nginx header inheritance changes if a location declares its own proxy headers; the WebSocket block therefore repeats the necessary headers. Configure any trusted forwarding peer address separately; never treat arbitrary public peer headers as proof of identity. Ensure no wildcard vhost or alternative public route reaches the full controller.

Before using the public hostname, verify unauthenticated terminal requests are denied, unrelated routes such as `/mcp`, `/api/ui/machines` and `/oauth/authorize` return 404, wrong methods return 405, and a valid widget bearer cannot access a different worker. Verify WebSocket reconnection from the actual MCP App host. Keep the private controller endpoint and authentication in place. If exposing the public origin is unnecessary, leave the option unset.

## Local read-only worker roster (optional)

For an operator-managed health check on a Unix controller, set
`LOCAL_SHELL_MCP_ROSTER_SOCKET=/tmp/lsm-roster/roster.sock` in the same controller process environment. The parent directory must be owned by the controller UID with mode 0700, and the socket is mode 0600. It has no network listener, token, or control commands. A client with filesystem permission may connect and read one bounded JSON response containing worker names, online status and heartbeat age/threshold.

Keep this socket in the controller's private filesystem; do not expose it via a web proxy or grant other users access. An operator can sample it using a Unix socket client running with the correct local identity. Treat invalid/empty responses as unavailable, not healthy.
