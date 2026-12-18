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
const minified = new Map();

async function render(browser, view, role='admin', width=1360, dark=false, logo='light') {
  const template = name => execFileSync('php', ['-d','error_reporting=8191',path.join(__dirname,'admin_ui_fixture.php'),name,role,logo],{stdio:'pipe'});
  const html = template(view);
  const page = await browser.newPage({viewport:{width,height:930},colorScheme:dark?'dark':'light',serviceWorkers:'block'});
  page.setDefaultTimeout(4200);
  const calls = [], errors = [];
  const site = view === 'domainadmin' ? 'user' : view;
  const asset = (ext,siteName) => {
    if (process.env.UI_MINIFIED) {
      const key = siteName + '.' + ext;
      if (!minified.has(key)) minified.set(key, execFileSync('php',['-d','error_reporting=8191',
        path.join(__dirname,'admin_ui_fixture.php'),siteName,role,logo,ext],{maxBuffer:8*1024*1024}));
      return minified.get(key);
    }
    const file = ext+'/site/'+siteName+'.'+ext;
    return (ext === 'css' ? css : js) + (fs.existsSync(path.join(web,file)) ? '\n'+read(file) : '');
  };
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',async d=>{errors.push(d.type());await d.dismiss()});
  await page.route('**/*',async route=>{
    const url = new URL(route.request().url());
    if (url.origin !== 'https://test.invalid') return route.abort();
    const key = url.pathname;
    const reply = (contentType,body,status=200)=>route.fulfill({contentType,body,status});
    if (key === '/'+view) return reply('text/html; charset=utf-8',html);
    if (key === '/edit/mailbox/billing%40example.org') return reply('text/html; charset=utf-8',template('edit'));
    const source = route.request().headers().referer?.includes('/edit/mailbox/') ? 'edit' : site;
    if (key === '/test.css') return reply('text/css',asset('css',source));
    if (key === '/test.js') return reply('text/javascript',asset('js',source));
    if (key === '/favicon.png') return reply('image/png',read('favicon.png'));
    if (key === '/light.png' || key === '/dark.png') {
      if (key === '/dark.png' && process.env.UI_TEST_DARK_LOGO) return reply('image/png',fs.readFileSync(process.env.UI_TEST_DARK_LOGO));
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
    if (key === '/api/v1/get/admin/all') return route.fulfill({json:[{username:'operator',active:1,tfa_active:1}]});
    if (key === '/api/v1/get/mailq/all') return route.fulfill({json:['Billing','Sales'].map((name,i)=>({
      queue_id:'A32F106'+i,queue_name:'deferred',arrival_time:1797522560-300*i,message_size:16088+i*2342,
      sender:name.toLowerCase()+'@example.org',recipients:['team@example.net']
    }))});
    if (key.startsWith('/api/v1/get/postcat/')) return reply('text/plain','Sample queued message');
    if (key === '/api/v1/get/quarantine/all') return route.fulfill({json:['Daily offer','Product newsletter','Subscriber update'].map((subject,i)=>({
      id:30-i,qid:'FA0320'+i,sender:'news@example.net',rcpt:'sales@example.org',subject,created:1797523520-200*i,
      action:i?'add header':'reject',score:i?8:16,notified:1,virus_flag:0
    }))});
    if (key === '/inc/ajax/qitem_details.php') return route.fulfill({json:{subject:'Sample message '+url.searchParams.get('id'),
      header_from:'news@example.net',env_from:'news@example.net',text_plain:'Preview text',text_html:'',recipients:[]}});
    if (key.startsWith('/api/v1/get/last-login/')) return route.fulfill({json:{ui:{time:null},sasl:[]}});
    if (key.startsWith('/api/v1/get/logs/watchdog')) return route.fulfill({json:[{time:1797523520,service:'DNS',lvl:100,hpnow:5,hptotal:5,hpdiff:0}]});
    if (key === '/api/v1/get/mailbox/datatables') {
      const data = ['Accounts','Billing','Helpdesk','Operations','Reports','Sales','Support'].map((name,i)=>{
        const percent = [34,52,19,67,13,26,48][i];
        const login = 1797523520 - i*1234;
        return {name,username:name.toLowerCase()+'@example.org',domain:'example.org',active:1,
          messages:1048+139*i,quota:10737418240,quota_used:Math.floor(10737418240*percent/100),
          max_quota_for_mbox:21474836480,percent_in_use:percent,percent_class:'success',tags:[],
          last_imap_login:login,last_smtp_login:login-702,last_sso_login:login-1372,
          attributes:{passwd_update:'2026-11-11 13:00:00',imap_access:1,smtp_access:1,sieve_access:1,
            sogo_access:1,quarantine_notification:'daily',quarantine_category:'reject'}};
      });
      return route.fulfill({json:{draw:Number(url.searchParams.get('draw')),recordsTotal:data.length,recordsFiltered:data.length,data}});
    }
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
  await page.fill('#services input','redis');
  assert.equal(await page.locator('.mc-service:visible').count(),1);
  await page.fill('#services input','absent');
  await page.waitForSelector('#mc-no-services');
  await page.fill('#services input','');
  await page.click('.mc-menu');
  assert.equal(await page.locator('.mc-compact').count(),1);
  await page.click('.mc-menu');
  await page.click('#recent-checks summary');
  assert.equal(await page.textContent('#recent-checks strong'),'100%');
  await page.click('#recent-checks button');
  await page.waitForSelector('#tab-watchdog-logs.active');
  await page.click('[data-bs-target="#tab-containers"]');
  await page.click('#mc-filter');
  await page.waitForSelector('#tab-rspamd-history.active');
  await page.click('[data-bs-target="#tab-containers"]');
  await page.waitForSelector('#tab-containers.active');
  assert.deepEqual(errors,[]);
  await page.close();

  for (const logo of ['light','dark','both','none']) {
    const {page:p,errors} = await render(browser,'index','',375,false,logo);
    const normal = ['light','both'].includes(logo) ? '/light.png' : '/img/cow_mailcow.svg';
    const night = ['dark','both'].includes(logo) ? '/dark.png' : normal;
    assert.equal(await p.getAttribute('.main-logo:visible','src'),normal);
    await p.click('#dark-mode-toggle');
    assert.equal(await p.getAttribute('.main-logo-dark:visible','src'),night);
    assert.equal(await p.locator('.brand-backed').count(),logo === 'light' ? 1 : 0);
    await p.reload();
    await p.waitForSelector('.main-logo-dark:visible');
    await p.click('#dark-mode-toggle');
    await p.waitForSelector('.main-logo:visible');
    assert.deepEqual(errors,[]);
    await p.close();
  }
  const views=[['admin','admin',1250],['mailbox','admin',1280],['mailbox','domainadmin',390],
    ['queue','admin',390],['quarantine','user',375],['user','user',390],['domainadmin','domainadmin',390],
    ['reset-password','',375],['debug','admin',390]];
  for (const [view,role,width] of views) {
    const {page:p,errors} = await render(browser,view,role,width,true);
    if (role) {
      assert.equal(await p.locator('#mc-nav [href="/admin"]').count(),role === 'admin' ? 1 : 0);
      assert.equal(await p.locator('#mc-nav [href="/mailbox"]').count(),role === 'user' ? 0 : 1);
      assert.equal(await p.locator('#RestartContainer').count(),role === 'admin' ? 1 : 0);
      if (width < 900) {
        await p.click('.mc-menu');
        await p.waitForSelector('#mc-nav');
        await p.keyboard.press('Escape');
        await p.waitForSelector('#mc-nav',{state:'hidden'});
      }
    }
    if (view === 'mailbox') {
      assert.equal(await p.locator('#tab-tls-policy').count(),role === 'admin' ? 1 : 0);
      assert.equal(await p.locator('#tab-mailboxes').count(),1);
      if (role === 'admin') {
        const showMailboxes = async()=>{
          if (!await p.locator('#tab-mailboxes').isVisible()) {
            await p.click('#mail-content .nav-tabs .dropdown:nth-child(2) > a');
            await p.click('[data-bs-target="#tab-mailboxes"]');
          }
          await p.waitForSelector('#mailbox_table tbody [data-id="mailbox"]');
        };
        await showMailboxes();
        for (let i=0;i<2;i++) {
          await p.locator('[data-bs-target="#addMailboxModal"]:visible').first().click();
          await p.waitForSelector('#addMailboxModal.show');
          await p.click('#addMailboxModal .btn-close');
          await p.waitForSelector('#addMailboxModal',{state:'hidden'});
        }
        for (let i=0;i<2;i++) {
          const edit = p.locator('#mailbox_table a[href="/edit/mailbox/billing%40example.org"]:visible');
          if (!await edit.count()) await p.locator('#mailbox_table tbody tr').filter({hasText:'billing@example.org'}).first().locator('td').first().click();
          await edit.first().click();
          const name = p.locator('[data-id="editmailbox"] input[name=name]');
          assert.equal(await name.inputValue(),'Billing');
          await name.fill('Unsaved edit');
          await p.click('[data-bs-target="#mpushover"]');
          await p.fill('#mpushover input[name=title]', 'Preview');
          await p.click('#pushover_delete');
          await p.click('#action-review .btn-secondary');
          assert.equal(await p.inputValue('#mpushover input[name=title]'),'Preview');
          await p.click('[data-bs-target="#medit"]');
          assert.equal(await name.inputValue(),'Unsaved edit');
          await p.locator('a[href="/mailbox"]:visible').filter({hasText:'←'}).first().click();
          await showMailboxes();
        }
      }
    }
    if (view === 'admin') {
      await p.evaluate(()=>{
        window.keyForms = [];
        document.addEventListener('submit', e=>{
          if (!e.target.querySelector('[data-review-key]')) return;
          e.preventDefault();
          e.stopImmediatePropagation();
          window.keyForms.push(Object.fromEntries(new FormData(e.target)));
        }, true);
      });
      await p.click('#tfa_keys [data-review-key]');
      await p.keyboard.press('Escape');
      assert.deepEqual(await p.evaluate(()=>window.keyForms),[]);
      await p.click('form:has(input[name=unset_fido2_key]) [data-review-key]');
      await p.click('#action-review .btn-danger');
      assert.deepEqual(await p.evaluate(()=>window.keyForms),[{unset_fido2_key:'fixture',csrf_token:'fixture-csrf'}]);
      await p.click('#admin-content .nav-tabs .dropdown:nth-child(2) > a');
      await p.click('[data-bs-target="#tab-config-customize"]');
      await p.waitForSelector('#main_logo_preview');
      await p.waitForFunction(()=>document.querySelector('#site_icon_preview').naturalWidth > 0);
      await p.setInputFiles('#main_logo_input',{name:'brand.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64')});
      assert.match(await p.getAttribute('#main_logo_dark_preview','src'),/^blob:/);
      await p.setInputFiles('#main_logo_input',[]);
      assert.equal(await p.getAttribute('#main_logo_dark_preview','src'),'https://test.invalid/light.png');
      await p.evaluate(()=>document.querySelector('#brand-settings').addEventListener('submit',e=>{
        e.preventDefault(); window.confirmed = e.submitter.value;
      }));
      await p.click('[name=reset_brand]');
      await p.keyboard.press('Escape');
      assert.equal(await p.evaluate(()=>window.confirmed),undefined);
      await p.click('[name=reset_brand]');
      await p.click('#action-review .btn-danger');
      assert.equal(await p.evaluate(()=>window.confirmed),'main_logo');
    }
    if (view === 'quarantine') {
      await p.waitForSelector('#quarantinetable tbody td.dtr-control');
      for (const id of [30,29]) {
        const row = p.locator('#quarantinetable tbody tr').filter({has:p.locator('[data-id="qitems"][value="'+id+'"]')});
        assert.match(await row.innerText(),/Daily offer|Product newsletter/);
        await row.locator('td.dtr-control').click();
        await p.click('.show_qid_info[data-item="'+id+'"]:visible');
        await p.waitForFunction(n=>document.getElementById('qid_detail_subj').textContent==='Sample message '+n,id);
        await p.click('#qidDetailModal .btn-close');
        await p.waitForSelector('#qidDetailModal',{state:'hidden'});
      }
    }
    if (view === 'queue') {
      await p.click('#super_delete');
      await p.click('#action-review .btn-secondary');
      assert.equal(await p.locator('#action-review:visible').count(),0);
    }
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth > innerWidth),false,view);
    assert.deepEqual(errors,[],view + ': ' + errors.join(', '));
    await p.close();
  }
}
module.exports = {render};
if (require.main === module) (async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {await test(browser);console.log('Admin browser checks passed')} finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
