// 只做一件事：定時叫 GitHub Actions 開工。GH_TOKEN 設在 Cloudflare 的 Secrets。
export default {
  async scheduled(event, env, ctx) {
    const r = await fetch(`https://api.github.com/repos/${env.REPO}/actions/workflows/update.yml/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "weather-zhudong-cron",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    if (!r.ok) throw new Error(`GitHub 回應 ${r.status}`);
  },
};
