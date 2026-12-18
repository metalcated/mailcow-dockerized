// Included only by the offline builder. No credentials or edits are sent to a backend.
(() => {
  const role = window.mailcow_cc_role || '';
  const bar = document.createElement('div');
  bar.id = 'preview-bar';
  bar.innerHTML = '<label for="preview-role">Preview</label><select class="form-select form-select-sm" id="preview-role">' +
    '<option value="admin">Admin</option><option value="domainadmin">Domain admin</option>' +
    '<option value="user">Mail user</option><option value="">Sign in</option></select>' +
    '<button type="button" title="Reset sample edits" aria-label="Reset sample edits"><i class="bi bi-arrow-counterclockwise"></i></button>';
  // Keep the role switcher outside the application's selectpicker initialization.
  $(()=>document.body.prepend(bar));
  const select = bar.querySelector('select');
  select.value = role;
  select.onchange = () => location.assign(select.value ? '/?as='+select.value : '/index');
  const storageKey = 'preview:mailbox:'+role;
  const edits = JSON.parse(sessionStorage.getItem(storageKey) || '{}');
  bar.querySelector('button').onclick = () => {
    sessionStorage.removeItem(storageKey);
    location.reload();
  };
  const notice = document.createElement('div');
  notice.id = 'preview-notice';
  notice.setAttribute('role','status');
  document.body.append(notice);
  let timer;
  function notify(message) {
    notice.textContent = message;
    clearTimeout(timer);
    timer = setTimeout(()=>notice.textContent='',4500);
  }
  function block(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
    notify('Preview only. No changes were submitted.');
  }
  document.addEventListener('submit',block,true);
  document.querySelectorAll('input[type=password],input[type=file],#login_user,#fido2-login,[data-hibp]').forEach(el=>el.disabled=true);
  const save = document.querySelector('button[data-id="editmailbox"][data-api-url="edit/mailbox"]');
  if (save) {
    const name = document.getElementById('mailbox-name');
    const quota = document.getElementById('mailbox-quota');
    const key = save.dataset.item;
    if (edits[key]) {
      name.value = edits[key].name;
      quota.value = edits[key].quota;
    }
    save.onclick = event => {
      block(event);
      if (!name.value.trim() || !quota.value || !quota.validity.valid) return notify('Check the sample name and quota.');
      edits[key] = {name:name.value.trim().slice(0,80),quota:quota.valueAsNumber};
      sessionStorage.setItem(storageKey,JSON.stringify(edits));
      notify('Sample name and quota saved in this tab.');
    };
  }
  $.ajaxPrefilter(options=>{
    if (options.url.split('?')[0] !== '/api/v1/get/mailbox/datatables') return;
    options.dataFilter = text => {
      const table = JSON.parse(text);
      for (const row of table.data) {
        const edit = edits[row.username];
        if (!edit) continue;
        row.name = edit.name;
        row.quota = edit.quota*1048576;
        row.percent_in_use = row.quota ? Math.min(100,Math.round(row.quota_used/row.quota*100)) : 0;
      }
      return JSON.stringify(table);
    };
  });
  document.addEventListener('click',event=>{
    const el = event.target.closest('a,button,[data-action]');
    if (!el) return;
    if (el.closest('.logged-in-as')) {
      event.preventDefault();
      event.stopImmediatePropagation();
      location.assign('/index');
      return;
    }
    if (el===save) return;
    if (el.matches('#super_delete')) {
      block(event);
      notice.textContent = '';
      reviewAction(el,lang.ays,()=>notify('Preview only. The queue was not changed.'));
      return;
    }
    if (el.matches('[data-action],[data-api-url],#triggerRestartContainer,#quick_release_link,#quick_delete_link,#quick_download_link,[data-review-key]')) return block(event);
    const href = el.getAttribute('href');
    if (!href || href.startsWith('#') || href.startsWith('?')) return;
    if (href.startsWith('javascript:')) return block(event);
    const url = new URL(href,location.href);
    if (url.origin!==location.origin || !/^\/(?:debug|admin|mailbox|user|quarantine|queue|index|reset-password|edit\/(domain|mailbox|alias)\/[^/]+)?$/.test(url.pathname)) return block(event);
    if (role && role!=='admin') {
      url.searchParams.set('as',role);
      el.href = url.href;
    }
  },true);
})();
