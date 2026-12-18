// Uses Playwright and PHP CLI; all requests are intercepted.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright');
const {sample} = require('./admin-preview/samples.cjs');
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
    const json = sample(url);
    return typeof json === 'string' ? reply('text/plain',json) : route.fulfill({json});
  });
  await page.goto('https://test.invalid/'+view);
  await page.waitForFunction(()=>!!window.mailcow_alert_box);
  await page.evaluate(()=>document.fonts.ready);
  return {page,calls,errors};
}

async function stableHover(page,selector,anchor) {
  const target = page.locator(selector).first();
  await page.mouse.move(0,0);
  await target.scrollIntoViewIfNeeded();
  const bounds = async()=>[await target.boundingBox(),await page.locator(anchor).boundingBox()];
  const resting = await bounds();
  await target.hover();
  await page.waitForTimeout(250);
  assert.deepEqual(await bounds(),resting,selector+' changed layout on hover');
  await page.mouse.move(0,0);
  await page.waitForTimeout(250);
  assert.deepEqual(await bounds(),resting,selector+' changed layout on mouseout');
}

async function testMailboxTable(p) {
  const table = p.locator('#mailbox_table');
  const search = p.locator('#mailbox_table_filter input[type=search]');
  assert.equal(await search.getAttribute('aria-label'),'Search');
  assert.equal(await table.locator('a.login_as').count(),0);
  assert.deepEqual(await table.locator('.mc-status').allTextContents(),
    ['Active','Active','Active','Active','Inactive','No login','Active']);
  assert.equal(await table.locator('.mc-usage-high progress').getAttribute('value'),'94');
  assert.equal(await table.locator('.mc-usage-warning progress').getAttribute('value'),'78');
  assert.equal(await table.locator('progress[value="0"]').count(),1);
  await stableHover(p,'#mailbox_table_filter input','#mailbox_table');
  await search.fill('no-such-sample');
  await table.locator('.dataTables_empty').waitFor();
  await search.fill('billing');
  const edit = table.locator('a[href="/edit/mailbox/billing%40example.org"]');
  await edit.waitFor();
  assert.equal(await edit.getAttribute('title'),'Edit');
  assert.equal(await table.locator('tbody tr').count(),1);
  const box = table.locator('input[name=multi_select]');
  await box.check();
  await stableHover(p,'#mailbox_table a.mc-row-action','#mailbox_table');
  await box.uncheck();
  await search.fill('');
  await table.locator('tbody tr').nth(6).waitFor();
  await table.getByRole('columnheader',{name:/Username/}).click();
  await p.waitForFunction(()=>document.querySelector('#mailbox_table th.sorting_asc')?.textContent==='Username');
  assert.equal(await p.locator('#mailbox_table_filter .mc-search').count(),1);
  assert.deepEqual(await p.evaluate(()=>{
    const saved = lang.active;
    lang.active = 'Sales & Support <team>';
    const badge = mcActiveStatus(1,'display');
    lang.active = saved;
    return [mcActiveStatus('1','sort'),mcActiveStatus(0,'filter'),badge.includes('Sales &amp; Support &lt;team&gt;')];
  }),['1',0,true]);
}

async function testRowConfirmation(p) {
  // Only the offline test.invalid fixture issues this request, never the preview.
  const writes = [];
  await p.route('https://test.invalid/api/v1/delete/mailbox',async route=>{
    const req = route.request();
    writes.push([req.method(),Object.fromEntries(new URLSearchParams(req.postData()))]);
    await route.fulfill({json:[]});
  });
  for (const [i,recipient] of ['accounts','accounts','accounts','billing'].entries()) {
    const remove = p.locator('#mailbox_table [data-id="single-mailbox"][data-item="'+recipient+'%40example.org"]');
    await remove.click();
    await p.waitForSelector('#ConfirmDeleteModal.show');
    await p.waitForFunction(()=>document.activeElement.closest('#ConfirmDeleteModal') !== null);
    assert.equal(await p.innerText('#ItemsToDelete'),recipient+'@example.org');
    assert.deepEqual(writes,[]);
    if (recipient==='accounts') {
      if (i === 2) await p.keyboard.press('Escape');
      else await p.click(i === 0 ? '#isCanceled' : '#ConfirmDeleteModal .btn-close');
      await p.waitForSelector('#ConfirmDeleteModal',{state:'hidden'});
    }
  }
  await Promise.all([p.waitForEvent('load'),p.click('#IsConfirmed')]);
  assert.deepEqual(writes,[['POST',{items:'["billing@example.org"]',csrf_token:'fixture-csrf'}]]);
}

async function assertTheme(page, mode) {
  const group = page.getByRole('radiogroup',{name:'Appearance'});
  assert.deepEqual(await group.getByRole('radio').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('aria-label'))),
    ['Light','Dark mode','Nordic Blue']);
  assert.equal(await group.locator('input:checked').inputValue(),mode);
  assert.equal(await page.getAttribute('html','data-mc-theme'),mode);
  assert.equal(await page.locator('#dark-mode-theme').count(),mode==='light' ? 0 : 1);
  const bounds = await group.boundingBox();
  assert.ok(bounds.x>=0 && bounds.x+bounds.width<=page.viewportSize().width);
  const colors = {light:'rgb(245, 247, 250)',dark:'rgb(28, 32, 37)',nordic:'rgb(12, 22, 39)'};
  assert.equal(await page.evaluate(()=>getComputedStyle(document.body).backgroundColor),colors[mode]);
}

async function test(browser) {
  const {page,calls,errors} = await render(browser,'debug');
  await page.waitForSelector('#host-sample.text-danger');
  await page.waitForFunction(()=>document.querySelector('#host_cpu_usage').textContent==='12%',null,{timeout:9000});
  await assertTheme(page,'light');
  await stableHover(page,'.mc-theme input[value=nordic]','.mc-tools');
  await page.getByRole('radio',{name:'Nordic Blue'}).check();
  await assertTheme(page,'nordic');
  assert.equal(await page.locator('.mc-top').evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(9, 28, 54)');
  assert.equal(await page.locator('.mc-metric').first().evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(21, 36, 59)');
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
  assert.ok(await page.isVisible('#tab-logs #tab-watchdog-logs'));
  await page.click('[data-bs-target="#tab-containers"]');
  await page.click('#mc-filter');
  await page.waitForSelector('#tab-rspamd-history.active');
  assert.ok(await page.isVisible('#tab-logs #tab-rspamd-history'));
  await page.click('#nav-tab-dovecot-logs');
  await page.selectOption('#dovecot_log_filter select.mc-log-filter',{label:'err'});
  assert.equal(await page.locator('#dovecot_log tbody tr').count(),1);
  await page.click('#dovecot_log details > summary');
  assert.match(await page.innerText('#dovecot_log tbody'),/<details> Retrying/);
  await page.selectOption('#dovecot_log_filter select.mc-log-filter','');
  assert.equal(await page.locator('#dovecot_log tbody tr').count(),2);
  await page.evaluate(()=>mailcow_alert_box('Saved <billing>','warning'));
  assert.equal(await page.innerText('.mc-notice-warning span'),'Saved <billing>');
  await page.click('.mc-notice .btn-close');
  await page.reload();
  await page.waitForSelector('#tab-logs.active #tab-dovecot-logs.active');
  await assertTheme(page,'nordic');
  await page.click('[data-bs-target="#tab-containers"]');
  await page.waitForSelector('#tab-containers.active');
  assert.deepEqual(errors,[]);
  await page.close();

  for (const logo of ['light','dark','both','none']) {
    const {page:p,errors} = await render(browser,'index','',375,false,logo);
    const normal = ['light','both'].includes(logo) ? '/light.png' : '/img/cow_mailcow.svg';
    const night = ['dark','both'].includes(logo) ? '/dark.png' : normal;
    assert.equal(await p.getAttribute('.main-logo:visible','src'),normal);
    await p.getByRole('radio',{name:'Dark mode'}).check();
    await assertTheme(p,'dark');
    assert.equal(await p.getAttribute('.main-logo-dark:visible','src'),night);
    assert.equal(await p.locator('.brand-backed').count(),logo === 'light' ? 1 : 0);
    await p.reload();
    await p.waitForSelector('.main-logo-dark:visible');
    await p.getByRole('radio',{name:'Dark mode'}).press('ArrowRight');
    await assertTheme(p,'nordic');
    assert.equal(await p.getAttribute('.main-logo-dark:visible','src'),night);
    await p.reload();
    await p.waitForSelector('.main-logo-dark:visible');
    await assertTheme(p,'nordic');
    await p.getByRole('radio',{name:'Nordic Blue'}).press('ArrowRight');
    await assertTheme(p,'light');
    await p.waitForSelector('.main-logo:visible');
    assert.deepEqual(errors,[]);
    await p.close();
  }
  for (const old of ['dark','light']) {
    const {page:p,errors} = await render(browser,'index','',375,old==='light');
    assert.equal((await p.context().cookies()).some(c=>c.name==='mc_theme'),false);
    await p.evaluate(value=>localStorage.setItem('theme',value),old);
    await p.reload();
    await p.waitForSelector('.mc-theme input:checked');
    await assertTheme(p,old);
    const saved = (await p.context().cookies()).find(c=>c.name==='mc_theme');
    assert.deepEqual([saved.value,saved.secure,saved.sameSite,saved.path],[old,true,'Lax','/']);
    assert.equal(await p.evaluate(()=>localStorage.getItem('theme')),null);
    await p.reload();
    await p.waitForSelector('.mc-theme input:checked');
    await assertTheme(p,old);
    assert.deepEqual(errors,[]);
    await p.close();
  }
  const views=[['admin','admin',1250],['mailbox','admin',1280],['mailbox','domainadmin',390],['user','user',1200],
    ['queue','admin',390],['quarantine','user',375],['user','user',390],['domainadmin','domainadmin',390],
    ['reset-password','',320],['debug','admin',320]];
  for (const [view,role,width] of views) {
    const {page:p,errors} = await render(browser,view,role,width,true);
    await assertTheme(p,'dark');
    if (view==='reset-password' || view==='debug' || role==='admin') {
      await p.getByRole('radio',{name:'Nordic Blue'}).check();
      await assertTheme(p,'nordic');
    }
    assert.equal(await p.locator('.nav-tabs .dropdown-toggle').count(),0);
    if (view==='user' && width>=768) {
      assert.equal(await p.locator('#user-content .mc-usage progress').getAttribute('value'),'50');
      const tabs = p.locator('#user-content > .nav-tabs [role=tab]');
      assert.deepEqual(await tabs.allTextContents(),['General','Details','Settings']);
      for (const id of ['tab-user-details','tab-user-settings','tab-user-auth']) {
        await p.click('#nav-'+id);
        await p.waitForSelector('#'+id+'.show.active');
        assert.equal(await p.getAttribute('#user-content > .nav-tabs .active','aria-controls'),id);
      }
    }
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
      if (role === 'domainadmin') {
        assert.equal(await p.locator('#mail-content > .nav-tabs [aria-controls^=tab-templates]').count(),0);
        assert.equal(await p.locator('[data-bs-target="#collapse-tab-bcc-filters"]:visible').count(),0);
        await p.click('[data-bs-target="#collapse-tab-mailboxes"]');
        await p.waitForSelector('#collapse-tab-mailboxes.show');
        await p.waitForSelector('#mailbox_table tbody [data-id=mailbox]');
        await p.click('#mailbox_table tbody tr:first-child td.dtr-control');
        await p.waitForSelector('#mailbox_table td.child .mc-status');
        assert.equal(await p.locator('#mailbox_table td.child a[href*="/edit/"]').innerText(),'Edit');
        assert.equal(await p.locator('#mailbox_table td.child a.login_as').count(),0);
      }
      if (role === 'admin') {
        await p.waitForSelector('#domain_table tbody [data-id=domain]');
        for (const selector of ['#nav-tab-syncjobs','#tab-domains .refresh_table:visible',
          '#tab-domains .mass-actions-mailbox .dropdown-toggle:visible','#domain_table_wrapper .page-item.active .page-link']) {
          await stableHover(p,selector,'#domain_table');
        }
        const tabStyle = await p.locator('#nav-tab-domains').evaluate(el=>{
          const s=getComputedStyle(el);
          return [s.textDecorationLine,s.borderBottomWidth,parseFloat(s.borderRadius)>0];
        });
        assert.deepEqual(tabStyle,['none','0px',true]);
        assert.equal(await p.locator('#domain_table .mc-usage progress').getAttribute('value'),'70');
        await p.click('#nav-tab-mbox-aliases');
        await p.selectOption('#alias_table_filter select','example.org');
        await p.fill('#alias_table_filter input','invoices');
        await p.waitForFunction(()=>document.querySelectorAll('#alias_table tbody .mc-status').length===1);
        assert.match(await p.innerText('#alias_table tbody'),/invoices@example.org/);
        const showMailboxes = async()=>{
          if (!await p.locator('#tab-mailboxes').isVisible()) {
            await p.click('[data-bs-target="#tab-mailboxes"]');
          }
          await p.waitForSelector('#mailbox_table tbody [data-id="mailbox"]');
        };
        await showMailboxes();
        await testMailboxTable(p);
        for (let i=0;i<2;i++) {
          await p.locator('[data-bs-target="#addMailboxModal"]:visible').first().click();
          await p.waitForSelector('#addMailboxModal.show');
          const password = p.locator('#addMailboxModal input[name=password]');
          assert.equal(await password.getAttribute('type'),'password');
          if (!i) {
            await p.click('#addMailboxModal button[data-action=add_item]');
            await p.waitForSelector('#addMailboxModal .mc-error');
            await p.locator('#addMailboxModal .mc-reveal').first().click();
            assert.equal(await password.getAttribute('type'),'text');
            await password.fill('fixture input');
            assert.equal(await password.evaluate(el=>el.nextElementSibling.classList.contains('haveibeenpwned')),true);
            assert.equal(await p.evaluate(()=>Array.from(document.querySelectorAll('[data-cached-form=true]')).every(form=>{
              const cache=$(form).data('formcache');
              return !cache || !cache.$controls.is('[data-pwgen-field],input[type=password],input[type=hidden]');
            })),true);
          }
          await p.click(i ? '#addMailboxModal .btn-close' : '#addMailboxModal .mc-return');
          await p.waitForSelector('#addMailboxModal',{state:'hidden'});
        }
        for (let i=0;i<2;i++) {
          const edit = p.locator('#mailbox_table a[href="/edit/mailbox/billing%40example.org"]:visible');
          if (!await edit.count()) await p.locator('#mailbox_table tbody tr').filter({hasText:'billing@example.org'}).first().locator('td').first().click();
          await edit.first().click();
          const name = p.locator('[data-id="editmailbox"] input[name=name]');
          assert.equal(await p.locator('.mc-identity').textContent(),'billing@example.org');
          assert.equal(await name.getAttribute('id'),await p.locator('label[for=mailbox-name]').getAttribute('for'));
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
        await testRowConfirmation(p);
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
      const choice = '#quarantinetable_filter select.mc-log-filter';
      await p.selectOption(choice,{index:1});
      assert.ok(await p.locator('#quarantinetable tbody tr').count()<3);
      await p.selectOption(choice,'');
      for (const id of [30,29]) {
        const row = p.locator('#quarantinetable tbody tr').filter({has:p.locator('[data-id="qitems"][value="'+id+'"]')});
        assert.match(await row.innerText(),/Daily offer|Product newsletter/);
        await row.locator('td.dtr-control').click();
        await p.click('.show_qid_info[data-item="'+id+'"]:visible');
        await p.waitForFunction(n=>document.getElementById('qid_detail_subj').textContent==='Sample message '+n,id);
        await p.waitForSelector('#qidDetailModal [data-acl="1"].dropup:visible');
        assert.equal(await p.locator('#quick_download_link').getAttribute('href'),'/inc/ajax/qitem_details.php?id='+id+'&eml');
        assert.equal(await p.evaluate(()=>String($('#quick_delete_link').data('item'))),String(id));
        await p.click('#qidDetailModal .btn-close');
        await p.waitForSelector('#qidDetailModal',{state:'hidden'});
      }
      await p.route('**/inc/ajax/qitem_details.php?*',route=>route.fulfill({json:{error:'Unavailable'}}));
      await p.click('.show_qid_info:visible');
      await p.waitForSelector('#qid_error:visible');
      assert.equal(await p.textContent('#qid_detail_subj'),'');
      assert.equal(await p.locator('#qidDetailModal .dropup:visible').count(),0);
      await p.click('#qidDetailModal .btn-close');
    }
    if (view === 'queue') {
      await p.waitForSelector('#queuetable tbody [name="multi_select"]:visible');
      assert.equal(await p.locator('#queuetable .mc-status.mc-restricted').first().textContent(),'deferred');
      assert.equal(await p.locator('.mc-queue-tools .btn-group #super_delete').count(),0);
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
