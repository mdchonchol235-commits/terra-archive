// Terra Archive — 24/7 Serverless Cloudflare Worker Status Bot (/check & /chack)
// Zero hardcoded secrets: bind TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GH_REPO, GH_TOKEN, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY as secrets.

export default {
  async fetch(request, env) {
    if (request.method === "GET") {
      return new Response("Terra Archive Status Bot OK", { status: 200 });
    }
    if (request.method !== "POST") {
      return new Response("Method Not Allowed", { status: 405 });
    }

    let update;
    try {
      update = await request.json();
    } catch {
      return new Response("Bad Request", { status: 400 });
    }

    const msg = update?.message;
    const chatId = msg?.chat?.id ? String(msg.chat.id) : "";
    const text = (msg?.text || "").trim().toLowerCase();

    if (!chatId || (env.TELEGRAM_CHAT_ID && chatId !== String(env.TELEGRAM_CHAT_ID))) {
      return new Response("OK", { status: 200 });
    }

    if (text === "/check" || text === "/chack" || text === "/status" || text === "/start") {
      const report = await buildStatusReport(env);
      await sendTelegram(env.TELEGRAM_BOT_TOKEN, chatId, report);
    }

    return new Response("OK", { status: 200 });
  },
};

async function buildStatusReport(env) {
  const lines = ["<b>Terra Archive — Live Status</b>", ""];

  // 1. Check latest GitHub Actions runs
  if (env.GH_REPO && env.GH_TOKEN) {
    try {
      const r = await fetch(
        `https://api.github.com/repos/${env.GH_REPO}/actions/runs?per_page=5`,
        {
          headers: {
            Authorization: `Bearer ${env.GH_TOKEN}`,
            "User-Agent": "terra-archive-status-worker",
            Accept: "application/vnd.github+json",
          },
        }
      );
      if (r.ok) {
        const data = await r.json();
        const runs = (data.workflow_runs || []).slice(0, 5);
        lines.push("<b>GitHub Actions (Recent):</b>");
        if (runs.length === 0) {
          lines.push("• No runs yet (ready to dispatch)");
        } else {
          for (const run of runs) {
            const st = run.conclusion || run.status;
            const icon = st === "success" ? "✅" : st === "in_progress" ? "⏳" : "ℹ️";
            lines.push(`• ${icon} ${escapeHtml(run.name)} — <code>${escapeHtml(st)}</code>`);
          }
        }
      } else {
        lines.push(`• GitHub API: HTTP ${r.status}`);
      }
    } catch (err) {
      lines.push(`• GitHub API Error: ${escapeHtml(String(err))}`);
    }
  }

  // 2. Check Supabase connectivity
  if (env.SUPABASE_URL && env.SUPABASE_SERVICE_ROLE_KEY) {
    try {
      const sr = await fetch(`${env.SUPABASE_URL}/rest/v1/videos?select=id&limit=1`, {
        headers: {
          apikey: env.SUPABASE_SERVICE_ROLE_KEY,
          Authorization: `Bearer ${env.SUPABASE_SERVICE_ROLE_KEY}`,
        },
      });
      lines.push("", `<b>Supabase DB:</b> ${sr.ok ? "✅ Connected" : `❌ HTTP ${sr.status}`}`);
    } catch (err) {
      lines.push("", `<b>Supabase DB:</b> ❌ ${escapeHtml(String(err))}`);
    }
  }

  // 3. Summary timestamp in Asia/Dhaka
  const nowDhaka = new Date().toLocaleString("en-GB", {
    timeZone: "Asia/Dhaka",
    hour12: true,
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
  lines.push("", `<b>Checked:</b> ${nowDhaka} (BST)`);
  lines.push("<b>Platforms:</b> 7 YouTube + 7 Facebook (Terra Archive)");
  return lines.join("\n");
}

async function sendTelegram(botToken, chatId, htmlText) {
  await fetch(`https://api.telegram.org/bot${botToken}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      chat_id: chatId,
      text: htmlText,
      parse_mode: "HTML",
      disable_web_page_preview: true,
    }),
  });
}

function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
