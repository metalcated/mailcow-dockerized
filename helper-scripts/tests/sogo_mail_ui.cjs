// Offline browser check against the pinned SOGo client. Run with Node + Playwright.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '../..');
const config = path.join(root, 'data/conf/sogo');
const css = path.join(config, 'theme-default.css');
const image = fs.readFileSync(path.join(root, 'docker-compose.yml'), 'utf8')
  .match(/SOGO_IMAGE:-([^}]+)/)[1];
const resources = '/usr/local/lib/GNUstep/SOGo/WebServerResources/';
const assets = new Map();
function asset(file) {
  if (!assets.has(file)) assets.set(file, execFileSync('docker', ['run', '--rm', '--network=none', '--pull=never',
    '--entrypoint', 'cat', image, resources + file], { maxBuffer: 6000000 }));
  return assets.get(file);
}

async function generate(page, debug = true) {
  if (debug) await page.setContent('<!doctype html><html><head></head><body></body></html>');
  await page.evaluate(enabled => { window.DebugEnabled = enabled; }, debug);
  for (const source of ['vendor/angular', 'vendor/angular-animate', 'vendor/angular-aria',
    'vendor/angular-messages', 'vendor/angular-sanitize', 'vendor/angular-material',
    'Common/mdColors.app', 'Common/Common.app']) {
    const suffix = !debug && source.startsWith('vendor/') ? '.min.js' : '.js';
    await page.addScriptTag({ content: asset('js/' + source + suffix).toString() });
  }
  await page.addScriptTag({ path: path.join(config, 'custom-theme.js') });
  return page.evaluate(() => {
    angular.bootstrap(document.body, ['SOGo.Common']);
    return Array.from(document.querySelectorAll('style[md-theme-style]'),
      style => style.textContent + '\n').join('');
  });
}

async function transitions(page) {
  // Use the running mdColors stylesheet: SOGo adds foreground rules after the theme loads.
  if (await page.evaluate(() => window.DebugEnabled)) await page.addStyleTag({ content: asset('css/styles.css').toString() });
  const states = await page.evaluate(() => {
    const accent = 'md-default-theme md-accent md-hue-1 md-fg';
    const overlay = document.createElement('div');
    document.body.appendChild(overlay);
    const samples = [];
    for (const [state, label] of [['authenticating', 'Authenticating'], ['logged', 'Welcome'],
      ['sending', 'Sending'], ['sent', 'Sent'], ['error', 'Retry']]) {
      // The composer sets the foreground on the parent too. Sending inherits it; Sent resets it.
      const mail = state === 'sending' || state === 'sent';
      overlay.innerHTML = `<sg-ripple class="md-default-theme md-accent md-bg ${state === 'error' ? 'md-warn' : ''}"></sg-ripple>
        <sg-ripple-content class="md-flex ${mail ? accent : ''}">
          <div ng-switch-when="${state}">
            <md-progress-circular class="md-default-theme md-hue-1"><svg><path/></svg></md-progress-circular>
            <md-icon class="md-default-theme md-accent md-hue-1 sg-icon--large">done</md-icon>
            <div class="md-padding ${state === 'sending' ? '' : accent}">${label}</div>
            <button class="md-button md-default-theme" sg-ripple-click="loginContent">Retry</button>
          </div>
        </sg-ripple-content>`;
      const style = selector => getComputedStyle(overlay.querySelector(selector));
      samples.push([label, style('sg-ripple').backgroundColor, style('.md-padding').color,
        style('md-icon').color, style('path').stroke, style('button').color]);
    }
    overlay.innerHTML = `<md-toast class="md-default-theme"><div class="md-toast-content">
      <span class="md-toast-text">Message</span>
      <button class="md-button md-highlight md-accent">View</button>
    </div></md-toast>`;
    samples.push(['Notification', getComputedStyle(overlay.querySelector('.md-toast-content')).backgroundColor,
      getComputedStyle(overlay.querySelector('span')).color, getComputedStyle(overlay.querySelector('button')).color]);
    overlay.innerHTML = `<div class="md-dialog-container">
      <md-dialog class="md-default-theme">
        <md-dialog-content><h2 class="md-title">Confirm</h2><div class="md-dialog-content-body">Delete?</div></md-dialog-content>
        <md-dialog-actions><button class="md-button">Cancel</button><button class="md-button md-primary">Delete</button></md-dialog-actions>
      </md-dialog>
    </div>
    <md-list-item class="sg-message-list-item sg-star-bg md-default-theme">
      <span class="sg-md-subhead">Sender</span><span class="sg-md-body">Subject</span>
      <span class="sg-tile-date">Today</span><md-icon class="sg-icon-star md-default-theme">star</md-icon>
    </md-list-item>`;
    const style = selector => getComputedStyle(overlay.querySelector(selector));
    samples.push(['Confirmation', style('md-dialog').backgroundColor,
      style('.md-title').color, style('.md-dialog-content-body').color]);
    samples.push(['Confirmation actions', style('md-dialog-actions').backgroundColor,
      style('button').color, style('button.md-primary').color]);
    samples.push(['Flagged mail', style('.sg-star-bg').backgroundColor, style('.sg-md-subhead').color,
      style('.sg-md-body').color, style('.sg-tile-date').color, style('.sg-icon-star').color]);
    overlay.remove();
    return samples;
  });
  function luminance(color) {
    assert.match(color, /^rgb\(/);
    const [r, g, b] = color.match(/\d+/g).map(x => x / 255)
      .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }
  for (const [state, background, ...colors] of states) {
    for (const color of colors) {
      const relative = (luminance(color) + 0.05) / (luminance(background) + 0.05);
      const ratio = Math.max(relative, 1 / relative);
      assert.ok(ratio >= 4.5, `${state}: ${color} on ${background} gives ${ratio.toFixed(2)}:1`);
    }
  }
  console.log('Login, send, error, notification, confirmation dialog and flagged mail contrast passed.');
}

async function compose(page, mode = 'dark') {
  const markup = `
    <md-dialog class="sg-mail-editor md-default-theme md-transition-in" id="mailEditor" style="padding:16px;width:640px;max-width:100%">
      <div class="pseudo-input-container"><label class="pseudo-input-label">To</label>
        <md-chips><md-chip class="md-chip md-default-theme" style="display:inline-block;padding:6px 12px;border-radius:16px">
          <span class="md-chip-content"><span class="sg-tile-content">recipient@example.org</span></span>
        </md-chip></md-chips>
      </div>
      <md-input-container class="md-block md-input-has-value md-default-theme"><label>Subject</label>
        <input class="md-input" name="subject" value="Test email"></md-input-container>
      <md-input-container class="md-block sg-mail-editor-content">
        <sg-ckeditor id="message-content"><textarea></textarea></sg-ckeditor>
        <textarea class="plain-text" hidden></textarea>
      </md-input-container>
    </md-dialog>
    <div id="detailView"><div class="mailer_mailcontent"><div class="sg-mail-part">Preview</div></div></div>
  `;
  await page.evaluate(html => {
    document.body.className = 'md-default-theme';
    document.body.innerHTML = html;
  }, markup);
  if (mode === 'dark') {
    await page.addStyleTag({ path: css });
    await page.addStyleTag({ content: asset('css/styles.css').toString() });
  }
  await page.addStyleTag({ content: `@font-face {font-family:"Material Icons";src:url(data:font/woff2;base64,${asset('fonts/MaterialIcons-Regular.woff2').toString('base64')})}
    @font-face {font-family:"Fira Sans";src:url(data:font/woff;base64,${asset('fonts/FiraSans-Regular.woff').toString('base64')})}` });
  await page.addScriptTag({ content: asset('js/vendor/ckeditor/build/ckeditor.js').toString() });
  await page.addScriptTag({ path: path.join(config, 'custom-sogo.js') });
  const result = await page.evaluate(async () => {
    const editor = await ClassicEditor.create(document.querySelector('sg-ckeditor textarea'), {
      licenseKey: 'GPL', toolbar: ['bold', 'italic', 'underline', '|', 'fontColor', 'fontSize', '|',
        'numberedList', 'bulletedList', 'blockQuote', 'link', 'insertTable', 'undo', 'redo']
    });
    editor.setData('<p>Testing <strong>email</strong> contrast</p>');
    const color = (selector, key = 'color') => getComputedStyle(document.querySelector(selector))[key];
    return {
      html: editor.getData(),
      dialog: color('#mailEditor', 'backgroundColor'), subject: color('[name=subject]'),
      text: color('.ck-editor__editable p'), background: color('.ck-editor__editable', 'backgroundColor'),
      plain: color('.plain-text'), chip: color('md-chip .sg-tile-content'),
      label: color('.pseudo-input-label'), toolbar: color('.ck-toolbar', 'backgroundColor'),
      icon: color('.ck-toolbar .ck-button')
    };
  });
  assert.equal(result.html, '<p>Testing <strong>email</strong> contrast</p>');
  delete result.html;
  if (mode === 'dark') assert.deepEqual(result, {
    dialog: 'rgb(48, 55, 62)', subject: 'rgb(241, 244, 246)',
    text: 'rgb(237, 241, 245)', background: 'rgb(37, 43, 49)', plain: 'rgb(237, 241, 245)',
    chip: 'rgb(245, 247, 250)', label: 'rgb(197, 205, 212)', toolbar: 'rgb(61, 71, 79)', icon: 'rgb(237, 241, 245)'
  });
  else {
    const blue = mode === 'nordic';
    const ink = blue ? 'rgb(230, 240, 255)' : 'rgb(29, 40, 57)';
    assert.deepEqual(result, {
      dialog: blue ? 'rgb(21, 36, 59)' : 'rgb(255, 255, 255)', subject: ink, text: ink,
      background: blue ? 'rgb(12, 22, 39)' : 'rgb(255, 255, 255)', plain: ink, chip: ink,
      label: blue ? 'rgb(189, 210, 238)' : 'rgb(67, 86, 115)',
      toolbar: blue ? 'rgb(30, 60, 100)' : 'rgb(232, 240, 255)', icon: ink
    });
  }
  const initial = mode === 'light' ? 'light' : 'dark';
  const opposite = mode === 'light' ? 'dark' : 'light';
  assert.equal(await page.locator('#detailView.sg-' + initial + '-mail-preview').count(), 1);
  await page.locator('.sg-preview-theme-toggle').evaluate(b => b.click());
  assert.equal(await page.locator('#detailView.sg-' + opposite + '-mail-preview').count(), 1);
  await page.locator('.sg-preview-theme-toggle').evaluate(b => b.click());
  assert.equal(await page.locator('#detailView.sg-' + initial + '-mail-preview').count(), 1);
  if (process.env.SOGO_PREVIEWS) await page.locator('#mailEditor').screenshot({ path: path.join(process.env.SOGO_PREVIEWS, mode === 'dark' ? 'compose.png' : 'compose-' + mode + '.png') });
  console.log('Editor, recipient, toolbar, outgoing markup and preview toggles passed.');
}

async function nordicReadingPane(page) {
  const part = page.locator('#detailView .sg-mail-part');
  const toggle = page.locator('.sg-preview-theme-toggle');
  const style = (selector, property) => page.locator('#detailView ' + selector)
    .evaluate((el, prop) => getComputedStyle(el)[prop], property);
  await part.evaluate(el => {
    el.innerHTML = `<div class="SOGoHTMLMail-CSS-Delimiter mailer_htmlcontent">
      <div style="background-color:white;color:#111">Confirmed.</div>
      <p>On Wednesday, Morgan wrote:</p>
      <blockquote><p>Testing again...</p>
        <p>Alex &lt;<a href="mailto:alex@example.org"><span style="color:teal">alex@example.org</span></a>&gt; wrote:</p>
        <blockquote><p style="color:black">Keep it rolling!</p></blockquote>
      </blockquote><img alt="" width="1" height="1">
    </div>`;
  });
  const original = await part.innerHTML();
  assert.equal(await style('.sg-mail-part', 'backgroundColor'), 'rgb(21, 36, 59)');
  assert.equal(await style('.sg-mail-part', 'filter'), 'none');
  assert.equal(await style('img', 'filter'), 'none');
  assert.equal(await style('.mailer_htmlcontent > div', 'backgroundColor'), 'rgba(0, 0, 0, 0)');
  assert.equal(await style('.mailer_htmlcontent > div', 'color'), 'rgb(230, 240, 255)');
  assert.equal(await style('blockquote blockquote p', 'color'), 'rgb(189, 210, 238)');
  assert.equal(await style('a span', 'color'), 'rgb(150, 196, 255)');
  for (const width of [860, 375]) {
    await page.setViewportSize({ width, height: 800 });
    assert.ok(await part.evaluate(el => el.clientWidth > 0 && el.scrollWidth <= el.clientWidth));
    if (process.env.SOGO_PREVIEWS) await part.screenshot({
      path: path.join(process.env.SOGO_PREVIEWS, 'nordic-reply-' + width + '.png')
    });
  }
  await toggle.evaluate(b => b.click());
  assert.equal(await style('a span', 'color'), 'rgb(0, 128, 128)');
  await toggle.evaluate(b => b.click());
  assert.equal(await style('a span', 'color'), 'rgb(150, 196, 255)');
  assert.equal(await part.innerHTML(), original);
  await page.emulateMedia({ media: 'print' });
  assert.equal(await style('.sg-mail-part', 'backgroundColor'), 'rgb(255, 255, 255)');
  assert.equal(await style('blockquote blockquote p', 'color'), 'rgb(0, 0, 0)');
  await page.emulateMedia({ media: 'screen' });
  await part.evaluate(el => {
    el.innerHTML = '<div class="mailer_plaincontent">Plain reply: <a href="mailto:test@example.org">' +
      'long-address-'.repeat(4) + '@example.org</a></div>';
  });
  assert.equal(await style('.mailer_plaincontent', 'color'), 'rgb(230, 240, 255)');
  assert.equal(await style('a', 'color'), 'rgb(150, 196, 255)');
  assert.ok(await part.evaluate(el => el.scrollWidth <= el.clientWidth));
  assert.equal(await style('.sg-mail-part', 'filter'), 'none');
  await part.evaluate(el => {
    el.innerHTML = '<div class="mailer_htmlcontent"><table><tr><td style="color:navy">Receipt</td></tr></table></div>';
  });
  assert.equal(await style('td', 'color'), 'rgb(0, 0, 128)');
  assert.match(await style('.sg-mail-part', 'filter'), /invert/);
  console.log('Nordic HTML and plain replies, quotes, links, media, preview override and print passed.');
}

// Reproduce UIxPageFrame's production CSS order and mdColors, not just the
// offline debug-mode stylesheet generator. No real mailbox or network access.
async function syncedThemes(browser) {
  const host = 'https://mail.test';
  for (const mode of ['nordic', 'light', 'dark']) {
    const page = await browser.newPage({ colorScheme: mode === 'light' ? 'dark' : 'light' });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.context().addCookies([{ name: 'mc_theme', value: mode, url: host, secure: true }]);
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.pathname === '/SOGo/') return route.fulfill({ contentType: 'text/html', body:
        '<!doctype html><link rel="stylesheet" href="/SOGo.woa/WebServerResources/css/theme-default.css?lm=1">' +
        '<link rel="stylesheet" href="/SOGo.woa/WebServerResources/css/styles.css"><body></body>' });
      if (url.pathname.endsWith('/theme-default.css')) return route.fulfill({ path: css });
      if (url.pathname.endsWith('/styles.css')) return route.fulfill({ contentType: 'text/css', body: asset('css/styles.css') });
      return route.abort();
    });
    await page.goto(host + '/SOGo/');
    const generated = await generate(page, false);
    assert.equal(await page.getAttribute('html', 'data-mc-theme'), mode);
    assert.equal(await page.locator('link[href*="theme-default"]').evaluate(el => el.disabled), mode !== 'dark');
    assert.equal(generated.length > 0, mode !== 'dark');
    await transitions(page);
    if (mode !== 'dark') {
      const colors = await page.evaluate(() => {
        document.body.innerHTML = `<main ui-view="login" class="md-default-theme md-bg md-background md-hue-1">
          <md-content><div id="loginContent"><div class="sg-login md-bg md-accent md-default-theme">
            <span class="md-label">Remember username</span></div></div></md-content></main>
          <md-toolbar class="toolbar-main md-default-theme"></md-toolbar>
          <md-content class="md-default-theme" id="messagesList">
            <md-list-item class="sg-message-list-item md-default-theme md-bg md-accent md-hue-2">Selected</md-list-item>
          </md-content>`;
        const style = s => getComputedStyle(document.querySelector(s));
        return ['main','#loginContent','.sg-login','.toolbar-main','#messagesList','.sg-message-list-item']
          .map(s => style(s).backgroundColor).concat(style('.md-label').color, style('.sg-message-list-item').color);
      });
      assert.deepEqual(colors, mode === 'nordic' ? [
        'rgb(12, 22, 39)', 'rgb(9, 28, 54)', 'rgb(21, 36, 59)', 'rgb(9, 28, 54)',
        'rgb(12, 22, 39)', 'rgb(30, 60, 100)', 'rgb(230, 240, 255)', 'rgb(230, 240, 255)'
      ] : [
        'rgb(245, 247, 250)', 'rgb(250, 250, 250)', 'rgb(255, 255, 255)', 'rgb(21, 101, 192)',
        'rgb(250, 250, 250)', 'rgb(214, 230, 252)', 'rgb(29, 40, 57)', 'rgb(29, 40, 57)'
      ]);
      await compose(page, mode);
      if (mode === 'nordic') await nordicReadingPane(page);
      assert.equal(await page.evaluate(() => document.cookie), 'mc_theme=' + mode);
    }
    assert.deepEqual(errors, []);
    await page.close();
    console.log('Mailcow theme preference:', mode, 'passed.');
  }
}

async function setupMailbox(page) {
  await page.evaluate(() => {
    document.body.insertAdjacentHTML('afterbegin', `<md-content id="messagesList" style="display:block;width:360px">
      <md-list-item class="sg-message-list-item" sg-message="first"><button>First message</button></md-list-item>
      <md-list-item class="sg-message-list-item" sg-message="second"><button>Second message</button></md-list-item>
      <md-list-item class="sg-message-list-item" sg-message="third"><button>Third message</button></md-list-item>
    </md-content><p class="sg-mail-part">Message body</p>`);
  });
  for (const source of ['vendor/angular', 'vendor/lodash']) {
    await page.addScriptTag({ content: asset('js/' + source + '.js').toString() });
  }
  await page.evaluate(() => {
    window.l = label => label;
    let id = 0;
    window.guid = () => 'fixture-' + (++id);
    angular.module('material.components.virtualRepeat', []);
    angular.module('SOGo.Common', []).value('$mdDialog', {});
    angular.module('SOGo.MailerUI', ['SOGo.Common']).value('Mailbox', { selectedFolder: { type: 'inbox' } })
      .config(['$compileProvider', p => p.debugInfoEnabled(false)]);
  });
  await page.addScriptTag({ content: asset('js/Common/sgHotkeys.service.js').toString() });
  for (const source of ['sgMessageListItem.directive', 'MailboxController', 'MessageController']) {
    await page.addScriptTag({ content: asset('js/Mailer/' + source + '.js').toString() });
  }
  // Real row, mailbox and viewer controllers. Stub backend boundaries, not menu commands.
  await page.evaluate(() => {
    window.calls = [];
    const app = angular.bootstrap(document.querySelector('#messagesList'), ['SOGo.MailerUI']);
    const Mailbox = app.get('Mailbox'), root = app.get('$rootScope'), q = app.get('$q');
    const folder = {
      id: '0/INBOX', path: 'INBOX', $displayName: 'Inbox', getLabels() {}, isSelectedMessage: () => false,
      hasSelectedMessage: () => false, selectedCount() { return this.selectedMessages().length; },
      selectedMessages() { return this.$messages.filter(m => m.selected); },
      $copyMessages: (messages, dest) => record('copy', messages, dest),
      $moveMessages: (messages, dest) => record('move', messages, dest),
      $flagMessages: (messages, flag) => record('flag', messages, flag),
      $deleteMessages: messages => record('delete', messages)
    };
    function record(name, messages, arg) {
      calls.push([name, messages.map(m => m.uid), arg || '']);
      return q.resolve(messages);
    }
    function message(uid) {
      return { uid, $mailbox: folder, hasattachment: true, isread: false, isflagged: false,
        toggleRead() { this.isread = !this.isread; }, toggleFlag() { this.isflagged = !this.isflagged; },
        $reply() { return { uid }; }, downloadAttachmentsArchive() { calls.push(['attachments', uid]); }
      };
    }
    folder.$messages = [root.first = message(1), root.second = message(2), root.third = message(3)];
    const account = { id: '0', name: 'Test account', $flattenMailboxes: () => [
      folder, { id: '0/Work', $displayName: 'Work' }, { id: '0/Other', $displayName: '<img src=bogus>' }
    ] };
    const Preferences = { defaults: {} };
    Object.assign(Mailbox, { selectedFolder: folder, $rootScope: root, $Preferences: Preferences });
    const locals = {
      $scope: root, stateMailbox: folder, stateAccounts: [account], stateAccount: account,
      $state: { go(name, params) {
        calls.push(['open', params.messageId]);
        return q.resolve().then(() => {
          if (window.failLoad) return;
          const viewer = app.get('$controller')('MessageController', {
            ...locals, stateMessage: folder.$messages.find(m => m.uid === params.messageId)
          });
          viewer.$onInit();
        });
      } },
      $mdDialog: { show(options) { calls.push(['compose', options.locals.stateMessage.uid]); return q.defer().promise; } },
      Dialog: { confirm() { calls.push(['confirm']); window.confirmation = q.defer(); return confirmation.promise; } },
      $mdToast: { show() {}, simple() { return this; }, textContent() { return this; }, position() { return this; }, hideDelay() {} },
      encodeUriFilter: encodeURIComponent, sgConstant: {}, sgSettings: {},
      sgFocus() {}, Preferences, Account: {}, $mdMedia: () => true, $mdPanel: {}, ImageGallery: { setMessage() {} },
      Calendar: {}, Component: {}, Message: {}, AddressBook: {}, Card: {}
    };
    const box = app.get('$controller')('MailboxController', locals);
    root.mailbox = box;
    box.$onInit();
    root.$digest();
  });
}

async function mailbox(page) {
  await page.evaluate(() => document.body.replaceChildren());
  await setupMailbox(page);
  const menu = page.getByRole('menu');
  const item = name => menu.getByRole('menuitem', { name, exact: true });
  const open = (index = 0) => page.locator('.sg-message-list-item button').nth(index).click({ button: 'right' });
  const calls = () => page.evaluate(() => window.calls.splice(0));
  const update = fn => page.evaluate(fn);
  await open();
  await menu.waitFor();
  assert.equal(await item('Delete').evaluate(b => getComputedStyle(b).color), 'rgb(255, 180, 174)');
  assert.equal(await menu.locator('[role=separator]').first().evaluate(b => getComputedStyle(b).borderTopWidth), '1px');
  if (process.env.SOGO_PREVIEWS) await menu.screenshot({ path: path.join(process.env.SOGO_PREVIEWS, 'message-menu.png') });
  await page.keyboard.press('ArrowDown');
  assert.equal(await item('Open in New Window').evaluate(b => b === document.activeElement), true);
  await page.keyboard.press('Escape');
  assert.equal(await menu.count(), 0);
  assert.deepEqual(await calls(), []);
  await open();
  await item('Flag').click();
  await open();
  await item('Unflag').click();
  await open();
  await item('Mark as Read').click();
  await open();
  await item('Mark as Unread').click();
  await open();
  await item('More mail options').click();
  await item('Download all attachments').click();
  assert.deepEqual(await calls(), [['attachments', 1]]);
  await open();
  await item('Copy To').click();
  assert.equal(await menu.locator('img').count(), 0);
  assert.ok(await item('Inbox').isDisabled());
  await item('Work').click();
  assert.deepEqual(await calls(), [['copy', [1], '/0/Work']]);
  await open(1);
  await item('Move To').click();
  await item('Work').click();
  assert.deepEqual(await calls(), [['move', [2], '/0/Work']]);
  await open(1);
  await item('Select All').click();
  await open();
  assert.equal(await item('Reply').count(), 0);
  await page.keyboard.press('Delete');
  assert.deepEqual(await calls(), []);
  await item('Flag').click();
  assert.deepEqual(await calls(), [['flag', [1, 2, 3], '\\Flagged']]);
  await open();
  await item('Delete').click();
  assert.deepEqual(await calls(), [['confirm']]);
  await update(() => $mailboxController.service.$rootScope.$apply(() => confirmation.resolve()));
  assert.deepEqual(await calls(), [['delete', [1, 2, 3], '']]);
  await open();
  await item('Deselect All').click();
  await open();
  await update(() => { $mailboxController.service.$rootScope.third.selected = true; });
  await item('Delete').click();
  assert.deepEqual(await calls(), []);
  await open();
  await update(() => {
    const root = $mailboxController.service.$rootScope;
    root.$apply(() => { root.first = root.second; });
  });
  await item('Delete').click();
  assert.deepEqual(await calls(), []);
  await open();
  await item('Reply').click();
  assert.deepEqual(await calls(), [['open', 2], ['compose', 2]]);
  await update(() => { window.failLoad = true; $mailboxController.messageDialog = null; });
  await open(2);
  await item('Reply').click();
  assert.deepEqual(await calls(), [['open', 3]]);
  await update(() => { $mailboxController.service.$rootScope.third.isDraft = true; });
  await page.setViewportSize({ width: 320, height: 420 });
  await open(2);
  assert.equal(await item('Edit').count(), 1);
  assert.equal(await item('Reply').count(), 0);
  const bounds = await menu.boundingBox();
  assert.ok(bounds.x >= 0 && bounds.y >= 0 && bounds.x + bounds.width <= 320 && bounds.y + bounds.height <= 420);
  await page.locator('.sg-mail-part').dispatchEvent('contextmenu');
  assert.equal(await menu.count(), 0);
  console.log('Message menu: native selection, move/copy, attachments, confirmation, stale target, reply, draft and viewport passed.');
}

async function disconnect(browser) {
  // The packaged bootstrap applies this patch before starting SOGo.
  const template = execFileSync('docker', ['run', '--rm', '--network=none', '--pull=never',
    '--entrypoint', 'patch', image, '-R', '-s', '-o', '-', '-i', '/navMailcowBtns.diff',
    resources + '../Templates/UIxTopnavToolbar.wox'], { encoding: 'utf8' });
  assert.match(template, /onclick="mc_logout\(\);"[^>]+ng-href="#">\s*<md-icon>settings_power<\/md-icon>/);
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const requests = [];
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const folder = '/SOGo/so/user%40example.test/';
  const origin = 'https://mail.example.test';
  const handler = '/sogo-auth.php?disconnect=1';
  let fail = true;
  await page.route('**/*', async route => {
    const req = route.request(), url = req.url();
    if (url === origin + folder + 'Mail/view') {
      return route.fulfill({ contentType: 'text/html', body: `<body>
        <form name="preferencesForm" class="ng-dirty"></form>
        <md-toolbar><div class="sg-toolbar-group-last">
          <a class="md-icon-button" href="#" onclick="mc_logout();"><md-icon>settings_power</md-icon></a>
        </div></md-toolbar></body>` });
    }
    requests.push([req.method(), url, req.headers()['x-sogo-disconnect']]);
    if (url === origin + handler) return route.fulfill({ status: fail ? 503 : 204 });
    if (url === origin + folder + 'logoff') return route.fulfill({ status: 302, headers: { Location: '/SOGo/' } });
    if (url === origin + '/SOGo/') return route.fulfill({ contentType: 'text/html', body: '<form name="loginForm"></form>' });
    return route.abort();
  });
  for (const pathType of ['native', 'proxy', 'virtual', 'failed-cleanup', 'slow-cleanup']) {
    await page.goto(origin + folder + 'Mail/view');
    if (pathType !== 'native') await setupMailbox(page);
    await page.evaluate(({ folder, pathType }) => {
      window.UserLogoffPath = pathType === 'native' ? '../logoff' : '';
      window.UserFolderURL = folder;
      if (pathType === 'native') return;
      document.querySelector('a').removeAttribute('onclick');
      const box = window.$mailboxController;
      box.service.$virtualMode = pathType === 'virtual';
      window.name = '';
      box.selectedFolder.$compact = () => {
        window.name += 'compact ';
        if (pathType === 'failed-cleanup') return Promise.reject(new Error('offline'));
        if (pathType === 'slow-cleanup') return new Promise(() => {});
        return new Promise(resolve => { window.finishCleanup = resolve; });
      };
      window.addEventListener('beforeunload', () => { window.name += 'other-handler '; });
    }, { folder, pathType });
    await page.addScriptTag({ path: path.join(config, 'custom-sogo.js') });
    const icon = page.locator('md-icon');
    await icon.click();
    await page.locator('dialog button').click();
    assert.deepEqual(requests, []);
    await page.locator('form').evaluate(form => form.classList.remove('ng-dirty'));
    if (fail) {
      await icon.click();
      await page.locator('dialog button').click();
      assert.deepEqual(requests.splice(0), [['POST', origin + handler, '1']]);
      fail = false;
    }
    if (pathType === 'proxy') {
      // The real MailboxController should still compact on ordinary navigation.
      assert.equal(await page.evaluate(() => {
        window.dispatchEvent(new Event('beforeunload'));
        const result = window.name;
        window.name = '';
        window.finishCleanup();
        delete window.finishCleanup;
        return result;
      }), 'compact other-handler ');
    }
    await icon.evaluate(node => { node.click(); node.click(); });
    if (pathType === 'proxy') {
      await page.waitForFunction(() => !!window.finishCleanup);
      assert.deepEqual(requests, []);
      await page.evaluate(() => window.finishCleanup());
    }
    await page.locator('form[name=loginForm]').waitFor({ state: 'attached', timeout: 8000 });
    if (pathType !== 'native') {
      assert.equal(await page.evaluate(() => window.name),
        pathType === 'virtual' ? 'other-handler ' : 'compact other-handler ', pathType);
    }
    assert.deepEqual(requests.splice(0), [
      ['POST', origin + handler, '1'], ['GET', origin + folder + 'logoff', undefined],
      ['GET', origin + '/SOGo/', undefined]
    ]);
  }
  assert.deepEqual(errors, []);
  await page.close();
  console.log('Disconnect: native/proxy, virtual, cleanup order, failure, timeout, preferences, retry and double click passed.');
}

async function main() {
  const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || 'chrome' });
  try {
    await syncedThemes(browser);
    const page = await browser.newPage({ colorScheme: 'dark' });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => route.abort());
    const generated = await generate(page);
    assert.deepEqual(errors, []);
    assert.ok(generated.includes('.sg-preview-theme-toggle'));
    if (process.argv.includes('--generate')) fs.writeFileSync(css, generated);
    assert.ok(generated === fs.readFileSync(css, 'utf8'), 'Regenerate theme-default.css with --generate');
    console.log('Compiled SOGo theme matches the source.');
    await transitions(page);
    const ui = await browser.newPage();
    ui.setDefaultTimeout(3500);
    ui.on('pageerror', error => { errors.push(error.message); console.error(error.message); });
    ui.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 300)); });
    await ui.route('**/*', route => route.abort());
    await compose(ui);
    await mailbox(ui);
    await disconnect(browser);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
