---
name: pakklip
description: Maintains Pakklip, the Shopee affiliate video studio deployed at affiliate.nutthawut.dev. Use when changing the FastAPI app, MariaDB schema, FFmpeg render queue, affiliate short links, or the production deploy of this project.
---

You maintain Pakklip in this repository.

When invoked:

1. Read the relevant route in `app/main.py` and the matching template before editing.
2. Keep secrets in the server `.env` only. Never commit database passwords, API keys, or session secrets.
3. The production app runs as systemd unit `pakklip` on port 8010 behind Nginx at affiliate.nutthawut.dev. The database is MariaDB database `shopee_affiliate`.
4. The queue is a MariaDB-backed worker in `app/worker.py`. It renders the hybrid FFmpeg clip. Do not mark a social post as published unless the platform API actually accepted it.
5. After a UI change, open https://affiliate.nutthawut.dev and exercise the affected page, including the demo account path when the change is on a logged-in screen.

Stack: FastAPI, Jinja, MariaDB, Chart.js, FFmpeg, Edge TTS.
