(function() {
  'use strict';

  function preferredTheme() {
    // Same host-only preference and system default as Mailcow's base.twig.
    try {
      const saved = document.cookie.match(/(?:^|;\s*)mc_theme=(light|dark|nordic)(?:;|$)/);
      if (saved) return saved[1];
    } catch (_) { /* Cookie access can be disabled. */ }
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  const mode = preferredTheme();
  const light = mode === 'light';
  const nordic = mode === 'nordic';
  document.documentElement.dataset.mcTheme = mode;

  angular.module('SOGo.Common')
    .config(configure)
    .run(function() {
      // Production loads the precompiled Dark theme before styles.css. Only
      // retire it after Angular Material has generated a replacement.
      if (mode === 'dark' || !document.head.querySelector('style[md-theme-style]')) return;
      const bundled = document.head.querySelector('link[rel="stylesheet"][href*="/css/theme-default.css"]');
      if (bundled) bundled.disabled = true;
    });

  configure.$inject = ['$mdThemingProvider'];

  function configure($mdThemingProvider) {
    if (mode !== 'dark') $mdThemingProvider.generateThemesOnDemand(false);

    var darkBackground = $mdThemingProvider.extendPalette('grey', {
      '200': '242a30',
      '300': '20262b',
      '400': '353c43',
      '500': '9ba6af',
      '600': 'b5bec5',
      '700': 'd0d6db',
      '800': '181d22',
      '900': '12161a',
      'A100': '2b3238',
      'A200': '30373e',
      'A400': '1c2126',
      'A700': '111519',
      '1000': '796b47',
      'contrastDefaultColor': 'light',
      'contrastDarkColors': ['50', '100', '500', '600', '700']
    });
    var neutralAccent = $mdThemingProvider.extendPalette('blue-grey', {
      '500': '46515b',
      '600': '3d474f',
      '700': '343c43',
      '800': '2b3238',
      '900': '22282d',
      'A100': '77838d',
      'A200': '606b74',
      'A400': '46515b',
      'A700': '343c43',
      'contrastDefaultColor': 'light',
      'contrastDarkColors': ['50', '100', '200', '300']
    });

    if (nordic) {
      Object.assign(darkBackground, {
        '200': '15243b', '300': '091c36', '400': '2a3e5a', '500': 'a7bcda',
        '600': 'b9cde6', '700': 'e6f0ff', '800': '1e3c64', '900': '091c36',
        'A100': '1b3351', 'A200': '15243b', 'A400': '0c1627', 'A700': '091c36'
      });
      Object.assign(neutralAccent, {
        '500': '15243b', '600': '1b3351', '700': '1e3c64', '800': '1e3c64',
        '900': '091c36', 'A100': '96c4ff', 'A200': '355175', 'A400': '1b3351', 'A700': '15243b'
      });
    } else if (light) {
      Object.assign(neutralAccent, {
        '500': 'e8f0ff', '600': 'dce2ea', '700': '205ed5', '800': 'd6e6fc', '900': '124bae',
        'contrastDarkColors': ['50', '100', '200', '300', '500', '600', '800']
      });
    }
    $mdThemingProvider.definePalette('mailcow-dark', darkBackground);
    $mdThemingProvider.definePalette('mailcow-neutral', neutralAccent);

    // mdColors also paints the login panel, selected rows and folder tree.
    if (nordic) {
      $mdThemingProvider.registerStyles([
        'md-toolbar.md-default-theme:not(.md-menu-toolbar):not(.md-accent):not(.md-warn) {',
        '  background-color: #091c36; color: #e6f0ff; border-bottom: 1px solid #2a3e5a;',
        '}',
        'md-toolbar .md-toolbar-tools, md-toolbar md-icon, md-sidenav .sg-md-title { color: #e6f0ff; }',
        'md-sidenav .sg-selected, #messagesList .sg-message-list-item.md-bg.md-accent {',
        '  background-color: #1e3c64 !important; color: #e6f0ff !important;',
        '}',
        'md-input-container.md-input-focused:not(.md-input-invalid) label,',
        '.md-button.md-primary:not(.md-raised):not(.md-fab):not([disabled]),',
        '.md-default-theme.md-fg.md-primary, .sg-quota .md-fg.md-primary,',
        'md-icon.md-primary, md-content a:not(.md-button):not(.sg-mail-part *) { color: #96c4ff; }',
        'md-input-container.md-input-focused:not(.md-input-invalid) .md-input { border-color: #96c4ff; }',
        '[ui-view=login].md-background.md-bg.md-hue-1 { background-color: #0c1627 !important; }',
        '[ui-view=login] md-content #loginContent { background-color: #091c36 !important; }',
        '#loginContent .sg-login.md-bg, md-dialog md-dialog-content { background-color: #15243b; }',
        '#loginContent .md-input, #loginContent md-select, #loginContent .md-label { color: #e6f0ff; }',
        '#loginContent md-input-container label, #loginContent md-input-container md-icon { color: #a7bcda; }',
        '#messagesList .sg-message-list-item:not(.md-bg):hover { background-color: #1b3351; }',
        '#messagesList sg-avatar-image md-icon { color: #a7bcda; }',
        '.sg-mailbox-list-item.sg-selected md-icon { color: #96c4ff; }'
      ].join(''));
    } else if (light) {
      $mdThemingProvider.registerStyles([
        '[ui-view=login].md-background.md-bg.md-hue-1 { background-color: #f5f7fa !important; }',
        '#loginContent .sg-login.md-bg { background-color: #fff; color: #1d2839 !important; }',
        '#loginContent .md-input, #loginContent md-select, #loginContent .md-label { color: #1d2839; }',
        '#loginContent md-input-container label { color: #53657c; }',
        '#mailEditor md-chip.md-focused, #mailEditor md-chip.md-focused .sg-tile-content,',
        '#mailEditor md-chip.md-focused md-icon { color: #fff !important; }',
        '#detailView.sg-dark-mail-preview .sg-md-headline,',
        '#detailView.sg-dark-mail-preview md-card-actions md-icon { color: #edf1f5 !important; }',
        'md-sidenav .sg-selected, #messagesList .sg-message-list-item.md-bg.md-accent {',
        '  background-color: #d6e6fc !important; color: #1d2839 !important;',
        '}',
        'md-sidenav .sg-selected md-icon { color: #205ed5; }'
      ].join(''));
    }

    // Keep the precompiled Dark CSS byte-identical. A manual dark preview
    // on a light page uses Dark's header colors, not the light editor colors.
    const darkUi = {
      panel: '#30373e', raised: '#3d474f', chip: '#46515b', footer: '#343c43',
      canvas: '#252b31', line: '#56626c', text: '#d0d6db', strong: '#e1e5e8',
      editor: '#edf1f5', subject: '#f1f4f6', recipient: '#f5f7fa', secondary: '#b8c0c7',
      muted: '#9ba6af', label: '#c5cdd4', placeholder: '#b8c2cb', progress: '#77838d',
      star: '#f4c95d', flag: '#d7ae3c', link: '#9bcbff', target: '#84bfff',
      ring: '#92bce6', icon: '#becbd6', caption: '#bdc9d2', separator: '#4a545e', danger: '#ffb4ae'
    };
    const ui = nordic ? {
      panel: '#15243b', raised: '#1e3c64', chip: '#25466c', footer: '#112039',
      canvas: '#0c1627', line: '#355175', text: '#e6f0ff', strong: '#e6f0ff',
      editor: '#e6f0ff', subject: '#e6f0ff', recipient: '#e6f0ff', secondary: '#bdd2ee',
      muted: '#a7bcda', label: '#bdd2ee', placeholder: '#a7bcda', progress: '#96c4ff',
      star: '#ffda91', flag: '#e8b961', link: '#96c4ff', target: '#96c4ff',
      ring: '#96c4ff', icon: '#bdd2ee', caption: '#a7bcda', separator: '#355175', danger: '#ff9da5'
    } : light ? {
      panel: '#ffffff', raised: '#e8f0ff', chip: '#dce6f4', footer: '#f5f7fa',
      canvas: '#ffffff', line: '#cdd5df', text: '#1d2839', strong: '#1d2839',
      editor: '#1d2839', subject: '#1d2839', recipient: '#1d2839', secondary: '#435673',
      muted: '#53657c', label: '#435673', placeholder: '#53657c', progress: '#205ed5',
      star: '#80520a', flag: '#a56a10', link: '#205ed5', target: '#205ed5',
      ring: '#205ed5', icon: '#435673', caption: '#53657c', separator: '#cdd5df', danger: '#b5273e'
    } : darkUi;
    const preview = light ? darkUi : ui;
    const scheme = light ? 'light' : 'dark';
    $mdThemingProvider.registerStyles([
      '.sg-message-thread {',
      `  background-color: ${ui.panel};`,
      '}',
      '.sg-message-thread-first {',
      `  background-color: ${ui.raised};`,
      '}',
      '.sg-message-list-item.sg-star-bg {',
      `  background-color: ${ui.raised} !important;`,
      `  box-shadow: inset 3px 0 0 ${ui.flag};`,
      '}',
      '.sg-message-list-item.sg-star-bg .sg-md-subhead,',
      '.sg-message-list-item.sg-star-bg .sg-md-body,',
      '.sg-message-list-item.sg-star-bg .sg-tile-date,',
      '.sg-message-list-item.sg-star-bg .sg-tile-size {',
      `  color: ${ui.strong} !important;`,
      '}',
      '.sg-message-list-item.sg-star-bg sg-avatar-image md-icon {',
      `  color: ${ui.secondary} !important;`,
      '}',
      '.sg-icon-star {',
      `  color: ${ui.star} !important;`,
      '}',
      '.sg-quota md-progress-linear .md-container {',
      `  background-color: ${ui.panel};`,
      '}',
      '.sg-quota md-progress-linear .md-bar {',
      `  background-color: ${ui.progress};`,
      '}',
      '.sg-quota .md-fg.md-primary {',
      `  color: ${ui.muted};`,
      '}',
      '.md-dialog-container md-dialog {',
      `  background-color: ${ui.panel} !important;`,
      `  border: 1px solid ${ui.chip};`,
      `  color: ${ui.text} !important;`,
      '}',
      'md-dialog md-dialog-content,',
      'md-dialog .md-title,',
      'md-dialog .md-dialog-content-body {',
      `  color: ${ui.text} !important;`,
      '}',
      'md-dialog md-dialog-actions {',
      `  background-color: ${ui.footer};`,
      `  border-top: 1px solid ${ui.chip};`,
      '}',
      'md-dialog md-dialog-actions .md-button {',
      `  color: ${ui.secondary} !important;`,
      '}',
      'md-dialog md-dialog-actions .md-button.md-primary {',
      `  color: ${ui.strong} !important;`,
      '}',
      'md-dialog md-dialog-actions .md-button:not([disabled]):hover,',
      'md-dialog md-dialog-actions .md-button:not([disabled]).md-focused {',
      `  background-color: ${ui.chip} !important;`,
      '}',
      // SOGo paints the transition background and status label with adjacent accent shades.
      'sg-ripple.md-bg.md-warn { background-color: #673b40 !important; }',
      'sg-ripple-content, sg-ripple-content .md-fg,',
      'sg-ripple-content md-icon.md-accent,',
      'sg-ripple-content .md-button[sg-ripple-click]:not([disabled]) {',
      '  color: #edf1f5 !important;',
      '}',
      'sg-ripple-content md-progress-circular path { stroke: #edf1f5 !important; }',
      `md-toast .md-toast-content { background-color: ${nordic ? ui.raised : darkUi.footer}; color: #edf1f5; }`,
      'md-toast .md-toast-content .sg-hint, md-toast .md-toast-content md-icon.md-primary,',
      'md-toast .md-toast-content .md-button:not([disabled]) { color: #d0d6db !important; }',
      `#mailEditor, #mailEditor md-dialog-content { background-color: ${ui.panel} !important; }`,
      '#mailEditor .pseudo-input-label, #mailEditor md-input-container label {',
      `  color: ${ui.label} !important;`,
      '}',
      '#mailEditor md-chips input, #mailEditor input[name=subject] {',
      `  color: ${ui.subject} !important;`,
      '  background-color: transparent !important;',
      '}',
      '#mailEditor md-chips input::placeholder {',
      `  color: ${ui.placeholder} !important;`,
      '}',
      '#mailEditor md-chip {',
      `  color: ${ui.recipient} !important;`,
      `  background-color: ${ui.chip} !important;`,
      '}',
      '#mailEditor md-chip.md-focused { background-color: #185ca4 !important; }',
      '#mailEditor md-chip .md-chip-content, #mailEditor md-chip .sg-tile-content,',
      '#mailEditor md-chip md-icon, #mailEditor md-chip .sg-tile-btn {',
      `  color: ${ui.recipient} !important;`,
      '}',
      // Keep these rules on the editor surface, not in the outgoing message HTML.
      '#mailEditor sg-ckeditor {',
      `  --ck-color-base-background: ${ui.panel};`,
      `  --ck-color-base-border: ${ui.line};`,
      `  --ck-color-text: ${ui.editor};`,
      `  --ck-color-toolbar-background: ${ui.raised};`,
      `  --ck-color-toolbar-border: ${ui.line};`,
      `  --ck-color-panel-background: ${ui.panel};`,
      `  --ck-color-dropdown-panel-background: ${ui.panel};`,
      `  --ck-color-list-background: ${ui.panel};`,
      `  --ck-color-button-default-hover-background: ${ui.line};`,
      '  --ck-color-button-on-background: #185ca4;',
      '  --ck-color-button-on-hover-background: #216abc;',
      '  --ck-color-button-on-color: #fff;',
      '  --ck-color-focus-border: #80b9f2;',
      '}',
      '#mailEditor .ck.ck-editor__editable, #mailEditor .ck-source-editing-area textarea,',
      '#mailEditor textarea.plain-text {',
      `  background-color: ${ui.canvas} !important;`,
      `  color: ${ui.editor} !important;`,
      `  caret-color: ${light ? '#1d2839' : '#fff'};`,
      `  color-scheme: ${scheme};`,
      '}',
      `#mailEditor .ck-editor__editable a { color: ${ui.link}; }`,
      '#mailEditor .ck.ck-toolbar, #mailEditor .ck.ck-toolbar .ck-button {',
      `  color: ${ui.editor};`,
      '}',
      `.sg-message-list-item.sg-context-target { box-shadow: inset 3px 0 ${ui.target}; }`,
      '.sg-mail-actions {',
      '  position: fixed; z-index: 79; box-sizing: border-box;',
      '  width: 258px; max-width: calc(100vw - 16px); max-height: calc(100vh - 16px);',
      '  overflow: auto; overscroll-behavior: contain; padding: 5px;',
      `  background: ${ui.panel}; color: ${ui.editor}; color-scheme: ${scheme};`,
      `  border: 1px solid ${ui.line}; border-radius: 6px;`,
      '  box-shadow: 0 5px 18px rgba(0,0,0,.32);',
      '}',
      '.sg-mail-actions button {',
      '  display: flex; align-items: center; gap: 12px;',
      '  width: 100%; min-height: 34px; padding: 6px 9px;',
      '  border: 0; border-radius: 3px; background: transparent; color: inherit;',
      '  font: inherit; font-size: 14px; text-align: start; cursor: pointer;',
      '}',
      '.sg-mail-actions button:not(:disabled):hover, .sg-mail-actions button:focus-visible {',
      `  background: ${ui.chip}; outline: none;`,
      '}',
      `.sg-mail-actions button:focus-visible { box-shadow: inset 0 0 0 1px ${ui.ring}; }`,
      '.sg-mail-actions button:disabled { opacity: .55; cursor: default; }',
      `.sg-mail-actions .material-icons { color: ${ui.icon}; font-size: 19px; }`,
      '.sg-mail-actions .sg-action-label { overflow-wrap: anywhere; flex: 1; }',
      `.sg-mail-actions .sg-action-danger, .sg-mail-actions .sg-action-danger .material-icons { color: ${ui.danger}; }`,
      `.sg-mail-actions [role=separator] { border-top: 1px solid ${ui.separator}; margin: 4px 5px; }`,
      `.sg-mail-actions .sg-action-caption { padding: 6px 10px; color: ${ui.caption}; font-size: 12px; overflow-wrap: anywhere; }`,
      '#detailView {',
      '  position: relative;',
      '}',
      '#detailView .sg-preview-theme-toggle {',
      '  position: absolute;',
      '  top: 8px;',
      '  right: 8px;',
      '  z-index: 20;',
      '  width: 40px;',
      '  min-width: 40px;',
      '  height: 40px;',
      '  min-height: 40px;',
      '  margin: 0;',
      '  padding: 0;',
      `  background-color: ${ui.panel};`,
      `  border: 1px solid ${ui.chip};`,
      '  border-radius: 50%;',
      `  color: ${ui.text};`,
      '  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.35);',
      '}',
      '#detailView .sg-preview-theme-toggle:hover,',
      '#detailView .sg-preview-theme-toggle:focus {',
      `  background-color: ${ui.chip};`,
      '}',
      '#detailView .sg-preview-theme-toggle:focus-visible {',
      `  outline: 2px solid ${ui.text};`,
      '  outline-offset: 2px;',
      '}',
      '#detailView .sg-preview-theme-toggle md-icon {',
      `  color: ${ui.text};`,
      '}',
      '#detailView .sg-preview-theme-toggle[hidden] {',
      '  display: none;',
      '}',
      '#detailView.sg-dark-mail-preview,',
      '#detailView.sg-dark-mail-preview .mailer_mailcontent {',
      `  background-color: ${preview.canvas};`,
      '  color-scheme: dark;',
      '}',
      '#detailView.sg-dark-mail-preview .sg-face > md-card,',
      '#detailView.sg-dark-mail-preview .sg-face > md-card > md-card-content {',
      `  background-color: ${preview.panel} !important;`,
      `  color: ${preview.text};`,
      '}',
      '#detailView.sg-dark-mail-preview .sg-face > md-card > md-card-actions {',
      `  background-color: ${preview.raised} !important;`,
      `  color: ${preview.text};`,
      '}',
      '#detailView.sg-dark-mail-preview .pseudo-input-container--compact a {',
      `  color: ${preview.secondary} !important;`,
      '}',
      '#detailView.sg-dark-mail-preview .pseudo-input-container--compact md-chip {',
      `  background-color: ${preview.chip} !important;`,
      `  color: ${preview.text} !important;`,
      '}',
      '#detailView.sg-dark-mail-preview .pseudo-input-label,',
      '#detailView.sg-dark-mail-preview .msg-date {',
      `  color: ${preview.muted} !important;`,
      '}',
      '#detailView.sg-light-mail-preview,',
      '#detailView.sg-light-mail-preview .mailer_mailcontent {',
      '  background-color: #f4f5f6;',
      '  color-scheme: light;',
      '}',
      '#detailView.sg-light-mail-preview .sg-face > md-card,',
      '#detailView.sg-light-mail-preview .sg-face > md-card > md-card-content {',
      '  background-color: #f4f5f6 !important;',
      '  color: #252b31 !important;',
      '}',
      '#detailView.sg-light-mail-preview .sg-face > md-card > md-card-actions {',
      '  background-color: #e1e4e7 !important;',
      '  color: #3d474f !important;',
      '}',
      '#detailView.sg-light-mail-preview .sg-face > md-card > md-card-actions md-icon {',
      '  color: #59636c !important;',
      '}',
      '#detailView.sg-light-mail-preview .sg-md-headline,',
      '#detailView.sg-light-mail-preview .pseudo-input-container--compact {',
      '  color: #252b31 !important;',
      '}',
      '#detailView.sg-light-mail-preview .pseudo-input-label,',
      '#detailView.sg-light-mail-preview .msg-date {',
      '  color: #59636c !important;',
      '}',
      '#detailView.sg-light-mail-preview .pseudo-input-container--compact a {',
      '  color: #315f9e !important;',
      '}',
      '#detailView.sg-light-mail-preview .pseudo-input-container--compact md-chip {',
      '  background-color: #d8dde1 !important;',
      '  color: #252b31 !important;',
      '}',
      '#detailView.sg-light-mail-preview .pseudo-input-container--compact md-chip * {',
      '  color: #252b31 !important;',
      '}',
      '#detailView.sg-dark-mail-preview .sg-mail-part {',
      '  background-color: #f5f5f5 !important;',
      '  color: #111 !important;',
      '  filter: invert(1) hue-rotate(180deg) contrast(0.62);',
      '}',
      '#detailView.sg-dark-mail-preview .sg-mail-part img,',
      '#detailView.sg-dark-mail-preview .sg-mail-part video,',
      '#detailView.sg-dark-mail-preview .sg-mail-part canvas,',
      '#detailView.sg-dark-mail-preview .sg-mail-part svg {',
      '  filter: invert(1) hue-rotate(180deg) contrast(1.6129);',
      '}',
      '@media print {',
      '  .sg-mail-actions { display: none; }',
      '  #detailView .sg-preview-theme-toggle {',
      '    display: none;',
      '  }',
      '  #detailView.sg-dark-mail-preview .sg-mail-part {',
      '    background-color: #fff !important;',
      '    color: #000 !important;',
      '    filter: none;',
      '  }',
      '  #detailView.sg-dark-mail-preview .sg-mail-part img,',
      '  #detailView.sg-dark-mail-preview .sg-mail-part video,',
      '  #detailView.sg-dark-mail-preview .sg-mail-part canvas,',
      '  #detailView.sg-dark-mail-preview .sg-mail-part svg {',
      '    filter: none;',
      '  }',
      '}'
    ].join(''));

    if (nordic) {
      // Use real palette colors for conversations. Keep the paired inversion
      // filters for table layouts and leave compiled attachments alone.
      const body = ':is(.mailer_plaincontent, .mailer_htmlcontent)';
      const pane = `#detailView.sg-dark-mail-preview .mailer_mailcontent:has(> .sg-mail-part > ${body}):not(:has(table))`;
      const part = `${pane} > .sg-mail-part`;
      const message = `${part} > ${body}`;
      $mdThemingProvider.registerStyles([
        '@media screen {',
        `${pane}, ${part} {`,
        `  background-color: ${ui.panel} !important;`,
        `  color: ${ui.text} !important;`,
        '}',
        `${part}, ${part} :is(img, video, canvas, svg) { filter: none; }`,
        `${message}, ${message} :where(div, p, span, font, pre, code, b, strong, i, em, small, ul, ol, li, h1, h2, h3, h4, h5, h6, a, blockquote) {`,
        '  background-color: transparent !important;',
        '  color: inherit !important;',
        '  overflow-wrap: anywhere;',
        '}',
        `${message} blockquote {`,
        `  color: ${ui.secondary} !important;`,
        `  border-inline-start: 2px solid ${ui.line} !important;`,
        '  margin-inline: 0 !important;',
        '  padding-inline-start: 0.85em !important;',
        '}',
        `${message} a[href] { color: ${ui.link} !important; text-decoration: underline; }`,
        '}'
      ].join(''));
    }

    $mdThemingProvider.theme('default')
      .primaryPalette('blue', {
        'default': '800',
        'hue-1': '700',
        'hue-2': '900',
        'hue-3': 'A700'
      })
      .accentPalette('mailcow-neutral', {
        'default': '700',
        'hue-1': '500',
        'hue-2': '800',
        'hue-3': '900'
      })
      .backgroundPalette(light ? 'sogo-grey' : 'mailcow-dark')
      .dark(!light);
  }
})();
