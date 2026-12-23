// Cloudflare Worker: stage untrusted contributions for independent review.
export default {
  async fetch(request, env) {
    const reply = (body, status = 200) => Response.json(body, {status});
    if (request.method !== "POST" || new URL(request.url).pathname !== "/players") return reply({error:"Not found"},404);
    if (!env.SUBMISSION_LIMITER || !env.CANDIDATES) return reply({error:"Not configured"},503);
    const ip = request.headers.get("CF-Connecting-IP") || "unknown";
    if (!(await env.SUBMISSION_LIMITER.limit({key:ip})).success) return reply({error:"Rate limited"},429);
    const reader = request.body?.getReader();
    if (!reader) return reply({error:"Missing body"},400);
    let size=0, chunks=[];
    while(true){
      const {done,value}=await reader.read();
      if(done) break;
      size+=value.length;
      if(size>32768){await reader.cancel();return reply({error:"Too large"},413);}
      chunks.push(value);
    }
    let data;
    try {data=JSON.parse(await new Blob(chunks).text());} catch {return reply({error:"Invalid JSON"},400);}
    if(!Array.isArray(data?.players)||data.players.length>25) return reply({error:"Invalid batch"},400);
    let accepted=0;
    for(const p of data.players){
      if(!p || typeof p.id!=="string" || !/^ls:\d{1,12}$/.test(p.id) || typeof p.secondary_player_id!=="string" || !/^\d{1,12}$/.test(p.secondary_player_id) || typeof p.photo!=="string" || p.photo.length>512) continue;
      let url;
      try{url=new URL(p.photo);}catch{continue;}
      if(url.protocol!=="https:"||url.hostname!=="r2.thesportsdb.com"||url.port||url.username||url.password||url.search||url.hash||!/^\/images\/media\/player\/(thumb|cutout)\/[a-zA-Z0-9_-]+\.(jpg|jpeg|png|webp)$/.test(url.pathname)) continue;
      // Never treat submissions as verified identity matches.
      await env.CANDIDATES.prepare("INSERT OR IGNORE INTO candidates (player_id, secondary_id, photo) VALUES (?, ?, ?)").bind(p.id,p.secondary_player_id,url.href).run();
      accepted++;
    }
    return reply({accepted, status:"pending_review"},202);
  }
};
