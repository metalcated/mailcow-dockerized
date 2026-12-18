$(function () {
  const scope = '.mc-editor form, .modal form, #admin-content form, #user-content form';
  let sequence = 0;
  document.querySelectorAll(scope).forEach(form => {
    form.classList.add('mc-form');
    form.querySelectorAll('label.control-label[for]').forEach(label => {
      const row = label.closest('.row');
      if (!row) return;
      const fields = Array.from(row.querySelectorAll('input:not([type=hidden]),textarea,select'))
        .filter(field => field.name === label.htmlFor || field.id === label.htmlFor);
      if (fields.length !== 1) return;
      const field = fields[0];
      if (!field.id) field.id = 'mc-field-' + (++sequence);
      label.htmlFor = field.id;
      if (field.required) label.classList.add('mc-required');
    });

    form.querySelectorAll('input.form-control[type=password]').forEach(field => {
      if (field.disabled || field.readOnly || field.closest('[data-acl="0"], .input-group')) return;
      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'mc-reveal';
      const icon = document.createElement('i');
      icon.setAttribute('aria-hidden', 'true');
      toggle.append(icon);
      function sync() {
        const hidden = field.type === 'password';
        toggle.disabled = field.disabled || field.readOnly;
        toggle.title = hidden ? lang_footer.show_password : lang_footer.hide_password;
        toggle.setAttribute('aria-label', toggle.title);
        icon.className = hidden ? 'bi bi-eye' : 'bi bi-eye-slash';
      }
      toggle.addEventListener('click', () => {
        if (field.disabled || field.readOnly) return;
        field.type = field.type === 'password' ? 'text' : 'password';
        sync();
      });
      new MutationObserver(sync).observe(field, {attributes:true, attributeFilter:['type','disabled','readonly']});
      $(field.closest('.modal')).on('hidden.bs.modal', () => { field.type = 'password'; });
      // Preserve the password-policy and HIBP nodes immediately after the input.
      field.before(toggle);
      sync();
    });

    const save = Array.from(form.querySelectorAll('button.btn-success[data-action]')).find(button =>
      button.dataset.id === form.dataset.id && ['add_item', 'edit_selected'].includes(button.dataset.action));
    if (!save || save.closest('.btn-group, [data-acl="0"]')) return;
    const modal = form.closest('.modal');
    const back = document.querySelector('a.mc-back');
    let cancel;
    if (modal && !form.querySelector('[data-bs-dismiss="modal"]')) {
      cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.dataset.bsDismiss = 'modal';
      cancel.textContent = lang_footer.cancel;
    } else if (!modal && form.closest('.mc-editor') && back && back.origin === location.origin) {
      cancel = document.createElement('a');
      cancel.href = back.href;
      cancel.textContent = back.textContent;
    }
    if (cancel) {
      cancel.className = 'btn btn-secondary mc-return';
      save.classList.add('mc-save');
      save.after(cancel);
    }
  });

  // Reflect the existing API validation after its delegated click handler has run.
  $(document).on('click', '.mc-form [data-action="add_item"], .mc-form [data-action="edit_selected"]', function () {
    const form = this.closest('form');
    if (this.dataset.id !== form.dataset.id) return;
    let first;
    form.querySelectorAll('.inputMissingAttr').forEach(field => {
      const host = field.closest('.bootstrap-select, .input-group') || field;
      const control = host.querySelector('button.dropdown-toggle') || field;
      if (!control.getClientRects().length || field.disabled) return;
      if (!first) first = control;
      if (control.hasAttribute('aria-errormessage')) return;
      const error = document.createElement('div');
      error.id = 'mc-error-' + (++sequence);
      error.className = 'mc-error';
      error.setAttribute('role', 'alert');
      error.textContent = field.validationMessage || lang_footer.check_field;
      const hint = field.nextElementSibling;
      const policy = hint && hint.classList.contains('haveibeenpwned') && hint.nextElementSibling;
      (policy || host).after(error);
      control.setAttribute('aria-invalid', 'true');
      control.setAttribute('aria-errormessage', error.id);
      $(field).on('input.mcError change.mcError', function () {
        $(this).off('.mcError').removeClass('inputMissingAttr');
        control.classList.remove('btn-input-missing');
        control.removeAttribute('aria-invalid');
        control.removeAttribute('aria-errormessage');
        error.remove();
      });
    });
    if (first) first.focus();
  });

  document.querySelectorAll('.mc-ui legend[data-bs-toggle="collapse"][data-bs-target]').forEach(legend => {
    const panel = document.getElementById(legend.dataset.bsTarget.slice(1));
    if (!panel) return;
    legend.tabIndex = 0;
    legend.setAttribute('role','button');
    legend.setAttribute('aria-controls',panel.id);
    legend.setAttribute('aria-expanded',String(panel.classList.contains('show')));
    legend.addEventListener('keydown', event => {
      if (event.target === legend && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        legend.click();
      }
    });
  });
});
