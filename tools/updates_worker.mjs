// Der Dienst tauscht nur OAuth-Codes des Update-Clients aus. Keine Protokollierung oder Speicherung.
const id = "616770753889-kidpk4fb5t3p5e85coobsf4cri6q2lmg.apps.googleusercontent.com";
const scope = "https://www.googleapis.com/auth/drive.file";
const headers = {"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer"};
const fail = status => new Response(null,{status,headers});
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/updates/token") return env.ASSETS.fetch(request);
    if (url.hostname !== "studyhub-mannheim.pages.dev" || request.method !== "POST"
        || request.headers.has("origin") || request.headers.get("content-type") !== "application/json"
        || !(Number(request.headers.get("content-length")) > 0)
        || Number(request.headers.get("content-length")) > 8192) return fail(400);
    try {
      const raw = env.STUDYHUB_UPDATES; if (!raw) return fail(424);
      const secrets = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (!secrets.client || !secrets.picker) return fail(412);
      const q = await request.json();
      const p = {client_id:id,client_secret:secrets.client};
      if (typeof q.refresh === "string" && q.refresh.length > 10) {
        Object.assign(p,{grant_type:"refresh_token",refresh_token:q.refresh});
      } else if (typeof q.code === "string" && /^[A-Za-z0-9_-]{43,128}$/.test(q.verifier)
          && Number.isInteger(q.port) && q.port>1023 && q.port<=65535) {
        Object.assign(p,{grant_type:"authorization_code",code:q.code,code_verifier:q.verifier,
          redirect_uri:"http://127.0.0.1:"+q.port+"/"});
      } else return fail(400);
      const res = await fetch("https://oauth2.googleapis.com/token",{
        method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},
        body:new URLSearchParams(p).toString(),redirect:"manual"
      });
      if (!res.ok) return fail(res.status === 400 ? 401 : 502);
      const t = await res.json();
      if (t.scope !== scope || !t.access_token) return fail(403);
      return new Response(JSON.stringify({access:t.access_token,refresh:t.refresh_token,
        picker:p.grant_type==="authorization_code" ? secrets.picker : undefined}),{headers:{...headers,"content-type":"application/json"}});
    } catch {return fail(503)}
  }
}
