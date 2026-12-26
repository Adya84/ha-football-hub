// Run with node tests/test_panel_security_browser.cjs after installing Playwright and Chromium.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const http = require("node:http");
const directory = path.join(__dirname, "../custom_components/football_hub/frontend");
(async () => {
  const server = http.createServer((req, res) => {
    const filename = ["/football-hub-panel.js", "/football-hub-dompurify-3.5.1.js"].includes(req.url) ? path.join(directory, req.url.slice(1)) : null;
    if (filename) { res.setHeader("Content-Type", "application/javascript"); res.end(fs.readFileSync(filename)); }
    else { res.setHeader("Content-Type", "text/html"); res.end("<!doctype html><html><body></body></html>"); }
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  let browser;
  try {
    browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto("http://127.0.0.1:" + server.address().port);
    const result = await page.evaluate(async () => {
      await import("/football-hub-panel.js");
      const panel = document.createElement("football-hub-panel");
      const fragment = panel._safeMarkup(`<section><ha-icon icon="mdi:soccer"></ha-icon>
        <ha-icon icon="javascript:alert(1)"></ha-icon><span icon="mdi:soccer"></span><unknown-widget></unknown-widget>
        <svg viewBox="0 0 60 36"><rect width="60" height="36" fill="#fff"/></svg>
        <input type="checkbox" checked data-live-filter-index="0">
        <select><option selected>League One</option></select>
        <a href="https://example.com" target="_blank">Legitimate link</a>
        <img class="team-logo" src="/football_hub/logo.png" style="width:54px;height:54px">
        <img src="x" onerror="window.__unsafe=true">
        <a href="javascript:window.__unsafe=true">Bad link</a>
        <svg onload="window.__unsafe=true"></svg><script>window.__unsafe=true</script>
        <style>body { background: red }</style>
        <span style="width:12px;background-image:url(https://example.com/bad)">Safe text</span>
        &lt;img src=x onerror=alert(1)&gt;</section>`);
      const host = document.createElement("div");
      host.append(fragment);
      document.body.append(host);
      const link = host.querySelector('a[target="_blank"]');
      return {
        icon: host.querySelector("ha-icon")?.getAttribute("icon"),
        invalidIcon: host.querySelectorAll("ha-icon")[1]?.hasAttribute("icon"),
        iconOnOtherTag: !!host.querySelector("span[icon]"),
        unknownWidget: !!host.querySelector("unknown-widget"),
        flag: host.querySelector("svg rect")?.getAttribute("fill"),
        checkbox: host.querySelector("input").checked,
        index: host.querySelector("input").dataset.liveFilterIndex,
        selection: host.querySelector("select").value,
        link: link?.getAttribute("href"),
        rel: link?.getAttribute("rel"),
        width: host.querySelector("img.team-logo").style.width,
        badNodes: host.querySelectorAll("script, style, [onerror], [onload], [href^='javascript:']").length,
        badCss: host.querySelector("span[style]").style.backgroundImage,
        escaped: host.textContent.includes("<img src=x onerror=alert(1)>"),
        executed: !!window.__unsafe,
      };
    });
    assert.deepEqual(result, {icon:"mdi:soccer", invalidIcon:false, iconOnOtherTag:false, unknownWidget:false, flag:"#fff", checkbox:true, index:"0", selection:"League One",
      link:"https://example.com", rel:"noopener noreferrer", width:"54px", badNodes:0, badCss:"", escaped:true, executed:false});
    console.log("Browser sanitizer regression passed.");
  } finally {
    if (browser) await browser.close();
    server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
