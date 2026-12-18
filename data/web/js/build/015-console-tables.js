// Keep raw status values for DataTables sorting, filtering and type detection.
function mcActiveStatus(data, type) {
  if (type !== 'display') return data;
  var badge = document.createElement('span');
  badge.className = 'mc-status';
  if (data === 1 || data === '1') {
    badge.classList.add('mc-active');
    badge.textContent = lang.active;
  } else if (data === 0 || data === '0') {
    badge.textContent = lang.inactive;
  } else if ((data === 2 || data === '2') && lang.login_disabled) {
    badge.classList.add('mc-restricted');
    badge.textContent = lang.login_disabled;
    badge.title = lang.disable_login;
  } else {
    return '&#8212;';
  }
  return badge.outerHTML;
}

$(document).on('init.dt', '.mc-ui table.dataTable', function () {
  var wrapper = this.closest('.dataTables_wrapper');
  var filter = wrapper && wrapper.querySelector('.dataTables_filter');
  if (!filter) return;
  var input = filter.querySelector('input[type=search]');
  if (!input || !input.closest('label')) return;
  var label = input.closest('label');
  // Mailbox filters insert a second control before the input during initComplete.
  var domain = label.querySelector('select');
  if (domain) {
    domain.setAttribute('aria-label', domain.options[0].text);
    filter.insertBefore(domain, label);
  }
  var name = label.textContent.trim().replace(/[:：]\s*$/, '');
  if (!name) return;
  label.classList.add('mc-search');
  input.setAttribute('aria-label', name);
  if (!input.placeholder) input.placeholder = name;
});

// Leave the original labels visible on the separate responsive details rows.
$(document).on('draw.dt', '.mc-ui table.dataTable', function () {
  this.querySelectorAll('tbody tr:not(.child) .btn-group > a.btn:not(.mc-row-action)').forEach(function (link) {
    if (!link.querySelector('i.bi-pencil-fill, i.bi-trash, i.bi-globe2')) return;
    var name = link.textContent.trim();
    if (!name) return;
    if (!link.title) link.title = name;
    if (!link.hasAttribute('aria-label')) link.setAttribute('aria-label', name);
    link.classList.add('mc-row-action');
  });
});
