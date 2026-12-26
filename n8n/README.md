# Expert review with n8n and Telegram (optional)

When an expert shares something in the app, it is saved as *pending*. This
workflow sends it to a reviewer on Telegram with **Approve** and **Reject**
buttons. The assistant only uses approved notes.

```text
expert's note → backend → n8n → Telegram card → reviewer taps → backend
```

The rest of Nahrain AI works without this.

## Set it up

1. Create a bot with [@BotFather](https://t.me/BotFather) and send it a message.
2. Start n8n: `docker compose up -d`, then open http://localhost:5678.
3. Import `expert-review.workflow.json`.
4. In the Telegram nodes, add a credential with your bot token.
5. In **Notify reviewer**, replace `YOUR_TELEGRAM_CHAT_ID` with your chat ID.
6. If n8n runs in Docker, change `127.0.0.1` to `host.docker.internal` in
   **Apply decision**.
7. Publish the workflow, then add this to `nahrain-backend/.env`:

```env
N8N_PENDING_WEBHOOK_URL=http://localhost:5678/webhook/expert-review
```

Telegram must be able to reach n8n for the buttons to work, so n8n needs a public
address. For a local setup, set `TELEGRAM_BOT_TOKEN` in `nahrain-backend/.env`
instead: the backend then reads the button taps itself. Use one or the other, not
both, and disable the workflow's **On Approve/Reject tap** node if you choose the
backend.

## Before putting it online

Approving notes needs no login by default. Set `AI_REQUIRE_ADMIN_AUTH=true` and
`AI_ADMIN_TOKEN`, and send that token as an `X-Admin-Token` header from
**Apply decision**.
