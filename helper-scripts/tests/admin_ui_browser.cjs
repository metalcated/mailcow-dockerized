// Uses Playwright and PHP CLI; all requests are intercepted.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');
const web = path.resolve(__dirname, '../../data/web');
const read = file => fs.readFileSync(path.join(web, file));
const bundle = dir => fs.readdirSync(path.join(web,dir)).sort().map(f=>read(dir+'/'+f)).join('\n');
const css = read('css/themes/lumen-bootstrap.css') + '\n' + bundle('css/build');
const js = bundle('js/build');

async function render(browser, view, role='admin', width=1360, dark=false, logo='light') {
  const html = execFileSync('php', ['-d','error_reporting=8191',path.join(__dirname,'admin_ui_fixture.php'),view,role,logo]);
  const page = await browser.newPage({viewport:{width,height:930},colorScheme:dark?'dark':'light',serviceWorkers:'block'});
  page.setDefaultTimeout(4200);
  const calls = [], errors = [];
  const site = view === 'domainadmin' ? 'user' : view;
  const asset = ext => {
    const file = ext+'/site/'+site+'.'+ext;
    return fs.existsSync(path.join(web,file)) ? '\n'+read(file) : '';
  };
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',async d=>{errors.push(d.type());await d.dismiss()});
  await page.route('**/*',async route=>{
    const url = new URL(route.request().url());
    if (url.origin !== 'https://test.invalid') return route.abort();
    const key = url.pathname;
    const reply = (contentType,body,status=200)=>route.fulfill({contentType,body,status});
    if (key === '/'+view) return reply('text/html; charset=utf-8',html);
    if (key === '/test.css') return reply('text/css',css+asset('css'));
    if (key === '/test.js') return reply('text/javascript',js+asset('js'));
    if (key === '/light.png' || key === '/dark.png') {
      if (process.env.UI_TEST_LOGO) return reply('image/png',fs.readFileSync(process.env.UI_TEST_LOGO));
      return reply('image/svg+xml','<svg xmlns="http://www.w3.org/2000/svg" width="250" height="48"><rect width="100%" height="100%" fill="#2463a8"/></svg>');
    }
    if (/^\/(css|fonts|img|webfonts)\/[\w./-]+$/.test(key) && fs.existsSync(web+key))
      return reply(key.endsWith('.css')?'text/css':key.endsWith('.svg')?'image/svg+xml':'application/octet-stream',read(key));
    if (key === '/inc/ajax/container_ctrl.php') {
      calls.push(url.searchParams.get('service'));
      return reply('text/html','<b><span class="text-danger">Error</span></b>');
    }
    if (key === '/api/v1/get/status/host') {
      if (!calls.includes('host')) {calls.push('host');return reply('text/plain','unavailable',503)}
      return route.fulfill({json:{system_time:'2026-12-17 18:34:21',cpu:{usage:12,cores:8},memory:{usage:38,total:12884901888},architecture:'x86_64',uptime:153210}});
    }
    if (key.startsWith('/api/v1/get/status/container/')) {
      if (!calls.includes(key)) {calls.push(key);return reply('text/plain','unavailable',503)}
      calls.push(key);
      return route.fulfill({json:[0,1].map(i=>({read:new Date(i*5000),networks:{},blkio_stats:{io_service_bytes_recursive:[]}}))});
    }
    if (key === '/api/v1/get/rspamd/actions') return route.fulfill({json:[['reject',42],['add header',135],['no action',1583]]});
    if (key.endsWith('/datatables')) return route.fulfill({json:{recordsTotal:0,recordsFiltered:0,data:[]}});
    return route.fulfill({json:[]});
  });
  await page.goto('https://test.invalid/'+view);
  await page.waitForFunction(()=>!!window.mailcow_alert_box);
  await page.evaluate(()=>document.fonts.ready);
  return {page,calls,errors};
}

async function test(browser) {
  const {page,calls,errors} = await render(browser,'debug');
  await page.waitForSelector('#host-sample.text-danger');
  await page.waitForFunction(()=>document.querySelector('#host_cpu_usage').textContent==='12%',null,{timeout:9000});
  const open = async service=>{
    const panel = '#'+service+'-mailcowCollapse';
    await page.click('[data-bs-target="'+panel+'"]');
    await page.waitForSelector(panel+'.show');
    await page.click(panel+' [data-bs-target="#RestartContainer"]');
    await page.waitForSelector('#RestartContainer.show');
  };
  await open('sogo');
  await page.click('#RestartContainer .btn-close');
  await page.waitForSelector('#RestartContainer',{state:'hidden'});
  await open('rspamd');
  assert.equal(await page.textContent('#containerName'),'rspamd-mailcow');
  await page.click('#triggerRestartContainer');
  await page.waitForSelector('#triggerRestartContainer:enabled');
  assert.deepEqual(calls.filter(name=>name.endsWith('-mailcow')),['rspamd-mailcow']);
  await page.click('#RestartContainer .btn-close');
  await page.waitForSelector('#rspamd-mailcow_NetIOChart:visible',{timeout:9000});
  assert.ok(calls.filter(key=>key.endsWith('/rspamd')).length>=2);
  assert.deepEqual(errors,[]);
  await page.close();
}
module.exports = {render};
if (require.main === module) (async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {await test(browser);console.log('Admin browser checks passed')} finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
