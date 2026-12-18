// Custom SOGo JS

// Change the visible font-size in the editor, this does not change the font of a html message by default
if (window.CKEDITOR && typeof window.CKEDITOR.addCss === 'function') {
  window.CKEDITOR.addCss("body {font-size: 16px !important}");
}

// Enable scayt by default
//CKEDITOR.config.scayt_autoStartup = true;

// The Mailcow toolbar replaces SOGo's logoff link with mc_logout() and href="#".
(function() {
  'use strict';

  let pending = false;
  function notice(message) {
    const dialog = window.angular?.element(document.body).injector()?.get('Dialog');
    if (dialog) {
      dialog.alert('Disconnect', message);
      return;
    }
    const modal = document.createElement('dialog');
    const close = document.createElement('button');
    modal.textContent = message + ' ';
    close.textContent = 'OK';
    close.onclick = () => modal.close();
    modal.appendChild(close);
    modal.onclose = () => modal.remove();
    document.body.appendChild(modal);
    modal.showModal();
  }

  // MailboxController normally calls $compact on beforeunload. At logoff
  // that is too late: the proxy grant and native session are already closing.
  async function compactBeforeDisconnect() {
    const box = window.$mailboxController;
    const folder = box?.selectedFolder;
    if (!folder || box.service?.$virtualMode || box.service?.selectedFolder !== folder ||
        typeof folder.$compact !== 'function') return;

    // A slow or failing cleanup must not prevent sign-out.
    let timer;
    try {
      await Promise.race([
        folder.$compact(),
        new Promise(resolve => { timer = setTimeout(resolve, 4000); })
      ]);
    } catch {
      console.warn('SOGo folder cleanup failed before disconnect.');
    } finally {
      clearTimeout(timer);
    }
  }

  function logoff(path) {
    const folder = window.$mailboxController?.selectedFolder;
    if (typeof folder?.$compact !== 'function') {
      window.location.replace(path);
      return;
    }
    // Only suppress the already handled cleanup during this navigation.
    // Leave other beforeunload listeners (e.g. draft guards) in place.
    const own = Object.hasOwn(folder, '$compact');
    const compact = folder.$compact;
    folder.$compact = () => Promise.resolve(true);
    function restore() {
      if (own) folder.$compact = compact;
      else delete folder.$compact;
      pending = false;
    }
    const onUnload = () => setTimeout(restore, 0); // Navigation may be cancelled.
    window.addEventListener('beforeunload', onUnload, { once: true });
    try {
      window.location.replace(path);
    } catch (error) {
      window.removeEventListener('beforeunload', onUnload);
      restore();
      throw error;
    }
  }

  window.mc_logout = async function() {
    if (pending) return;
    if (document.querySelector('form[name="preferencesForm"].ng-dirty')) {
      notice('Save or discard your preference changes before disconnecting.');
      return;
    }
    pending = true;
    try {
      // Proxy logins may have an empty UserLogoffPath. Use the same user folder
      // as the native logoff action, never the Mailcow-wide POST / logout.
      const path = window.UserLogoffPath || window.UserFolderURL + 'logoff';
      const url = new URL(path, window.location.href);
      if (url.origin !== window.location.origin || !/^\/SOGo\/so\/[^/]+\/logoff$/.test(url.pathname)) {
        throw new Error('Invalid SOGo logoff path');
      }
      await compactBeforeDisconnect();
      const response = await fetch('/sogo-auth.php?disconnect=1', {
        method: 'POST', mode: 'same-origin', credentials: 'same-origin', redirect: 'error',
        headers: { 'X-SOGo-Disconnect': '1' }, signal: AbortSignal.timeout(15000)
      });
      if (response.status !== 204) throw new Error('Disconnect failed');
      logoff(url.pathname);
    } catch {
      pending = false;
      notice('Could not disconnect from SOGo. Please try again.');
    }
  };

  // Angular Material can replace the element, and CSP can block inline onclick.
  document.addEventListener('click', event => {
    const button = event.target.closest('.sg-toolbar-group-last .md-icon-button');
    if (!button || button.querySelector('md-icon')?.textContent.trim() !== 'settings_power') return;
    event.preventDefault();
    event.stopImmediatePropagation();
    window.mc_logout();
  }, true);
})();

// Start with the console palette, but keep the preview override local to this tab.
(function() {
  'use strict';

  var darkPreview = document.documentElement.dataset.mcTheme !== 'light';
  var refreshQueued = false;

  function updateToggle(button) {
    var icon = button.querySelector('md-icon');
    var label = darkPreview ? 'Use light message preview' : 'Use dark message preview';

    button.setAttribute('aria-label', label);
    button.setAttribute('aria-pressed', darkPreview ? 'true' : 'false');
    button.setAttribute('title', label);
    var nextIcon = darkPreview ? 'brightness_7' : 'brightness_4';
    if (icon.textContent !== nextIcon) icon.textContent = nextIcon;
  }

  function createToggle(detailView) {
    var button = document.createElement('button');
    var icon = document.createElement('md-icon');

    button.type = 'button';
    button.className = 'md-button md-icon-button sg-preview-theme-toggle';
    icon.className = 'material-icons';
    button.appendChild(icon);
    button.addEventListener('click', function(event) {
      event.preventDefault();
      event.stopPropagation();
      darkPreview = !darkPreview;
      refreshPreviews();
    });
    detailView.insertBefore(button, detailView.firstChild);

    return button;
  }

  function findToggle(detailView) {
    var children = detailView.children;
    var i;

    for (i = 0; i < children.length; i++) {
      if (children[i].classList.contains('sg-preview-theme-toggle')) {
        return children[i];
      }
    }

    return null;
  }

  function refreshPreview(detailView) {
    var button = findToggle(detailView);
    var hasMessage = !!detailView.querySelector('.mailer_mailcontent .sg-mail-part');

    if (!button) {
      button = createToggle(detailView);
    }

    button.hidden = !hasMessage;
    detailView.classList.toggle('sg-dark-mail-preview', darkPreview && hasMessage);
    detailView.classList.toggle('sg-light-mail-preview', !darkPreview && hasMessage);
    updateToggle(button);
  }

  function refreshPreviews() {
    Array.prototype.forEach.call(
      document.querySelectorAll('#detailView'),
      refreshPreview
    );
  }

  function queueRefresh() {
    if (refreshQueued) {
      return;
    }

    refreshQueued = true;
    window.requestAnimationFrame(function() {
      refreshQueued = false;
      refreshPreviews();
    });
  }

  function startPreviewObserver() {
    refreshPreviews();
    new MutationObserver(queueRefresh).observe(document.body, {
      childList: true,
      subtree: true
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', startPreviewObserver, { once: true });
  }
  else {
    startPreviewObserver();
  }
})();

// Use the mailer's controllers: opening a menu must not fetch or mark a message read.
(function() {
  'use strict';

  const translate = key => typeof window.l === 'function' ? window.l(key) : key;
  let active;

  function close(restoreFocus) {
    if (!active) return;
    const { menu, row, focus } = active;
    active = null;
    menu.remove();
    row.classList.remove('sg-context-target');
    if (restoreFocus && focus && focus.isConnected) focus.focus({ preventScroll: true });
  }

  function openMenu(event, row, box, message) {
    const folder = box.selectedFolder;
    const uid = message.uid;
    const mailbox = message.$mailbox;
    const root = box.service.$rootScope;
    // Virtual search results group the selection by mailbox.
    const selection = () => folder.selectedMessages().flat();
    const selected = selection();
    const batch = selected.includes(message) && selected.length > 1;
    const menu = document.createElement('div');
    const rect = row.getBoundingClientRect();
    const x = event.clientX || rect.left + 10;
    const y = event.clientY || rect.top + 10;
    active = { menu, row, focus: document.activeElement, onKey };
    row.classList.add('sg-context-target');
    menu.className = 'sg-mail-actions';
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', translate('More mail options'));
    document.body.appendChild(menu);

    function current() {
      return window.$mailboxController === box && box.service.selectedFolder === folder &&
        box.selectedFolder === folder && message.$mailbox === mailbox && message.uid === uid;
    }

    function validTarget() {
      if (!current() || !row.isConnected || message.loading || box.isLoadingMessage ||
          angular.element(row).controller('sgMessageListItem')?.message !== message) return false;
      const now = selection();
      return now.length === selected.length && now.every((item, i) => item === selected[i]);
    }

    function node(tag, className, text) {
      const el = document.createElement(tag);
      el.className = className;
      if (text != null) el.textContent = text;
      return el;
    }

    function item(icon, label, action, options = {}) {
      const button = node('button', options.danger ? 'sg-action-danger' : '');
      button.type = 'button';
      button.tabIndex = -1;
      button.disabled = !!options.disabled;
      button.setAttribute('role', 'menuitem');
      button.append(node('span', 'material-icons', icon), node('span', 'sg-action-label', label));
      if (options.submenu) {
        button.setAttribute('aria-haspopup', 'menu');
        button.append(node('span', 'material-icons', 'chevron_right'));
      }
      button.querySelectorAll('.material-icons').forEach(el => el.setAttribute('aria-hidden', 'true'));
      button.addEventListener('click', e => {
        e.stopPropagation();
        if (!validTarget()) return close(true);
        if (options.submenu || options.back) return show(action);
        close(true);
        root.$apply(() => action(e));
      });
      menu.appendChild(button);
      return button;
    }

    function divider() {
      const line = document.createElement('div');
      line.setAttribute('role', 'separator');
      menu.appendChild(line);
    }

    let currentPage;
    function show(page) {
      currentPage = page;
      menu.replaceChildren();
      if (page !== main) {
        item('arrow_back', translate('Back'), main, { back: true });
        divider();
      }
      page();
      menu.style.left = Math.max(8, Math.min(x, innerWidth - menu.offsetWidth - 8)) + 'px';
      menu.style.top = Math.max(8, Math.min(y, innerHeight - menu.offsetHeight - 8)) + 'px';
      menu.scrollTop = 0;
      menu.querySelector('button:not(:disabled)').focus({ preventScroll: true });
    }

    // Only selection-based commands change the selection. Never add a new target
    // to an unrelated batch, especially when deleting or moving messages.
    function onSelection(action) {
      return e => {
        if (!selected.includes(message)) {
          if (selected.length) box.unselectMessages();
          box.allSelected = false;
          box.toggleMessageSelection(new MouseEvent('click'), message);
          const now = selection();
          if (now.length !== 1 || now[0] !== message) return;
        }
        action(e);
      };
    }

    function viewerAction(name, popup) {
      return e => {
        if (popup && box.service.$Preferences.defaults.SOGoMailComposeWindow === 'popup') {
          return box.openInPopup(message, popup);
        }
        function run() {
          const viewer = window.$messageController;
          if (current() && viewer?.message === message) viewer[name](e);
        }
        if (window.$messageController?.message === message) return run();
        // selectMessage finishes asynchronously, including on a failed transition.
        box.selectMessage(message);
        const stop = root.$watch(() => box.isLoadingMessage && current(), busy => {
          if (busy) return;
          stop();
          run();
        });
      };
    }

    function destinations(move) {
      for (const account of box.accounts) {
        menu.appendChild(node('div', 'sg-action-caption', account.name));
        for (const dest of account.$flattenMailboxes({ all: true })) {
          const button = item('folder', dest.$displayName, onSelection(() => {
            if (move) box.moveSelectedMessages(dest.id, null);
            else box.copySelectedMessages(dest.id);
          }), { disabled: dest.id === folder.id || (!batch && dest.id === mailbox.id) });
          button.style.paddingInlineStart = (9 + Math.min(dest.level || 0, 6) * 12) + 'px';
        }
      }
    }

    function more() {
      item('file_download', translate('Download message'), () => message.download());
      item('archive', translate('Download message (zip)'), () => message.downloadArchive());
      if (message.hasattachment || (message.parts && message.hasAttachments())) {
        item('attachment', translate('Download all attachments'), () => message.downloadAttachmentsArchive());
      }
      item('print', translate('Print...'), viewerAction('print'));
      divider();
      item('code', translate('View Message Source'), viewerAction('toggleRawSource'));
      item('description', translate('View raw message'), () => box.openInPopup(message, 'viewRaw'));
      item('event', translate('Convert To Event'), viewerAction('convertToEvent'));
      item('assignment', translate('Convert To Task'), viewerAction('convertToTask'));
    }

    function main() {
      const draft = message.isDraft || mailbox.isDraftsFolder || mailbox.type === 'draft';
      if (batch) {
        menu.appendChild(node('div', 'sg-action-caption', translate('Selected') + ': ' + selected.length));
        if (folder.forwardMessages) item('forward', translate('Forward'), e => box.forwardSelectedMessages(e));
        if (folder.saveSelectedMessages) item('save', translate('Save As...'), () => folder.saveSelectedMessages());
        item('drafts', translate('Mark as Read'), () => box.markSelectedMessagesAsRead());
        item('email', translate('Mark as Unread'), () => box.markSelectedMessagesAsUnread());
        item('star', translate('Flag'), () => box.markSelectedMessagesAsFlagged());
      } else {
        item('mail_outline', translate('Open'), () => box.selectMessage(message));
        item('open_in_new', translate('Open in New Window'), () => box.openInPopup(message));
        if (message.first) {
          item(message.collapsed ? 'expand_more' : 'expand_less',
            translate(message.collapsed ? 'Expand thread' : 'Collapse thread'), () => {
              const mainRow = row.querySelector('.sg-message-list-item-main');
              const ctrl = mainRow && angular.element(mainRow).controller('sgMessageListItemMain');
              if (ctrl?.message === message) ctrl.toggleThread();
              else message.toggleThread();
            });
        }
        if (message.isTemplate || mailbox.type === 'templates') {
          item('note_add', translate('Create new draft with this template'), viewerAction('compose', 'compose'));
        }
        if (draft) {
          item('create', translate('Edit'), viewerAction('edit', 'edit'));
        } else {
          item('reply', translate('Reply'), viewerAction('reply', 'reply'));
          if (!message.parts || message.allowReplyAll()) {
            item('reply_all', translate('Reply All'), viewerAction('replyAll', 'replyall'));
          }
          item('forward', translate('Forward'), viewerAction('forward', 'forward'));
        }
        divider();
        item(message.isread ? 'email' : 'drafts', translate(message.isread ? 'Mark as Unread' : 'Mark as Read'),
          () => message.toggleRead());
        item(message.isflagged ? 'star_border' : 'star', translate(message.isflagged ? 'Unflag' : 'Flag'),
          () => message.toggleFlag());
        item('label', translate('Add a tag'), viewerAction('addFlags'));
      }
      divider();
      item('folder', translate('Move To'), () => destinations(true), { submenu: true });
      item('content_copy', translate('Copy To'), () => destinations(false), { submenu: true });
      if (!batch) item('more_horiz', translate('More mail options'), more, { submenu: true });
      if (!box.allSelected) item('select_all', translate('Select All'), () => box.selectAll());
      if (selected.length) item('clear', translate('Deselect All'), () => {
        box.unselectMessages();
        box.allSelected = false;
      });
      divider();
      if (!draft) {
        item('report', translate(folder.type === 'junk' ? 'Not junk' : 'Junk'),
          onSelection(() => box.markOrUnMarkMessagesAsJunk()));
      }
      item('delete', translate('Delete'), onSelection(e => box.confirmDeleteSelectedMessages(e)), { danger: true });
    }

    function onKey(e) {
      const buttons = Array.from(menu.querySelectorAll('button:not(:disabled)'));
      const index = buttons.indexOf(document.activeElement);
      if (e.key === 'Escape' || e.key === 'Tab') return close(true);
      if (e.key === 'ArrowLeft' && currentPage !== main) return show(main);
      if (e.key === 'ArrowRight' && buttons[index]?.hasAttribute('aria-haspopup')) {
        return buttons[index].click();
      }
      const next = { Home: 0, End: buttons.length - 1, ArrowDown: index + 1, ArrowUp: index - 1 }[e.key];
      if (next !== undefined) {
        e.preventDefault();
        buttons[(next + buttons.length) % buttons.length].focus();
      }
    }
    show(main);
  }

  // SOGo registers its global mailbox shortcuts on window in the capture phase
  // during Angular bootstrap. Keep them off the menu, including Delete and Space.
  function menuKey(event) {
    if (!active || !active.menu.contains(event.target)) return;
    event.stopImmediatePropagation();
    if (event.type === 'keydown') active.onKey(event);
  }
  for (const type of ['keydown', 'keypress', 'keyup']) window.addEventListener(type, menuKey, true);

  document.addEventListener('contextmenu', event => {
    close(false);
    const row = event.target.closest('#messagesList .sg-message-list-item[sg-message]');
    const box = window.$mailboxController;
    if (!row || !box || !window.angular || event.defaultPrevented || box.isLoadingMessage ||
        event.target.closest('a,input,textarea,[contenteditable],.sg-mail-part')) return;
    const ctrl = angular.element(row).controller('sgMessageListItem');
    const message = ctrl?.message;
    if (!message?.uid || !message.$mailbox || message.loading || ctrl.MailboxService !== box.service ||
        !box.selectedFolder || box.service.selectedFolder !== box.selectedFolder) return;
    event.preventDefault();
    openMenu(event, row, box, message);
  });
  function dismissOutside(event) {
    if (active && !active.menu.contains(event.target)) close(false);
  }
  document.addEventListener('pointerdown', dismissOutside, true);
  document.addEventListener('focusin', dismissOutside, true);
  document.addEventListener('scroll', dismissOutside, true);
  window.addEventListener('resize', () => close(false));
  window.addEventListener('hashchange', () => close(false));
})();
