// No application runtime, credentials, upstream connections or write handlers.
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const views = require('./views.json');
const {sample} = require('./samples.cjs');
const port = Number(process.env.PREVIEW_PORT || 18763);
const types = {'.css':'text/css','.js':'text/javascript','.png':'image/png','.ico':'image/x-icon','.woff':'font/woff','.woff2':'font/woff2'};
const files = new Map();
function index(dir) {
  for (const file of fs.readdirSync(path.join(__dirname,'public',dir),{withFileTypes:true})) {
    const name = dir+'/'+file.name;
    if (file.isDirectory()) index(name);
    else if (file.isFile() && types[path.extname(name)]) files.set(name,path.join(__dirname,'public',name));
  }
}
index('');

function getSample(url) {
  if (url.pathname==='/api/v1/get/status/host') return {
    system_time:new Date().toISOString(),cpu:{usage:12,cores:8},memory:{usage:38,total:12884901888},
    architecture:'x86_64',uptime:153210
  };
  if (url.pathname.startsWith('/api/v1/get/status/container/')) {
    return [0,1].map(i=>({read:new Date(Date.now()-5000+i*5000),
      networks:{eth0:{rx_bytes:100000*i,tx_bytes:75000*i}},blkio_stats:{io_service_bytes_recursive:[]}}));
  }
  if (url.pathname==='/api/v1/get/passwordpolicy/html') return '';
  return sample(url);
}

http.createServer((req,res)=>{
  res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'");
  res.setHeader('Permissions-Policy','publickey-credentials-get=(), publickey-credentials-create=()');
  res.setHeader('X-Content-Type-Options','nosniff');
  res.setHeader('Referrer-Policy','no-referrer');
  res.setHeader('Cache-Control','no-store');
  function send(code,type,body) {
    res.writeHead(code,{'Content-Type':type});
    res.end(body);
  }
  if (!['127.0.0.1:'+port,'localhost:'+port].includes(req.headers.host)) return send(403,'text/plain','Local preview only');
  if (!['GET','HEAD'].includes(req.method)) return send(405,'text/plain','Read-only preview');
  let url, key;
  try {
    url = new URL(req.url,'http://127.0.0.1');
    key = decodeURIComponent(url.pathname);
  } catch { return send(400,'text/plain','Invalid request'); }
  if (files.has(key)) {
    res.setHeader('Content-Type',types[path.extname(key)]);
    return fs.createReadStream(files.get(key)).on('error',()=>res.destroy()).pipe(res);
  }
  if (key.startsWith('/api/v1/get/') || key==='/inc/ajax/qitem_details.php') {
    const data = getSample(url);
    return typeof data==='string' ? send(200,'text/plain',data) : send(200,'application/json',JSON.stringify(data));
  }
  const role = ['/index','/reset-password'].includes(key) ? '' : (url.searchParams.get('as') || 'admin');
  const route = key==='/' ? (role==='admin'?'/debug':'/user') : key;
  const view = views[role+':'+route];
  if (!view) return send(404,'text/plain','Not available in the UI preview');
  send(200,'text/html; charset=utf-8',fs.readFileSync(path.join(__dirname,'views',view)));
}).listen(port,'127.0.0.1');
