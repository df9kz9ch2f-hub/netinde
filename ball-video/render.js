// Rend scene.json image par image dans Chromium headless.
// usage : RES=2160x3840 PORT=8765 node render.js [debut] [fin] [pas]
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');

const root = __dirname;
const types = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json' };
const server = http.createServer((req, res) => {
  const p = path.join(root, decodeURIComponent(req.url.split('?')[0]));
  fs.readFile(p, (e, d) => {
    if (e) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { 'Content-Type': types[path.extname(p)] || 'application/octet-stream' });
    res.end(d);
  });
}).listen(+(process.env.PORT || 8765));
const [RW, RH] = (process.env.RES || '720x1280').split('x').map(Number);

(async () => {
  const scene = JSON.parse(fs.readFileSync(path.join(root, 'scene.json')));
  const a = +(process.argv[2] ?? 0), b = +(process.argv[3] ?? scene.frames), step = +(process.argv[4] ?? 1);
  const out = path.join(root, process.env.OUT || 'frames'); fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const page = await browser.newPage({ viewport: { width: RW, height: RH } });
  page.on('console', m => console.log('page:', m.text()));
  page.on('pageerror', e => console.log('err:', e.message));
  await page.goto(`http://localhost:${process.env.PORT || 8765}/render.html?w=${RW}&h=${RH}`);
  await page.waitForFunction(() => window.ready === true, null, { timeout: 120000 });
  const canvas = await page.$('canvas');
  const t0 = Date.now();
  for (let f = a; f < b; f += step) {
    await page.evaluate(f => window.renderFrame(f), f);
    await canvas.screenshot({ path: path.join(out, `f${String(f).padStart(5, '0')}.jpg`), type: 'jpeg', quality: 95 });
    if ((f - a) % 30 === 0) console.log(`image ${f}/${b}  ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
  await browser.close(); server.close();
})();
