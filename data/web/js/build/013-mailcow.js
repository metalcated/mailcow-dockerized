const LOCALE = undefined;
const DATETIME_FORMAT = {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit"
};

// Keep a single pending intent; closing or pressing Escape never submits it.
function reviewAction(target, message, callback) {
  const dialog = document.getElementById('action-review');
  if (dialog.open) return;
  dialog.querySelector('h2').textContent = target.getAttribute('aria-label') || target.textContent.trim();
  dialog.querySelector('p').textContent = message;
  dialog.querySelector('.btn-secondary').onclick = () => dialog.close();
  dialog.querySelector('.btn-danger').onclick = () => {
    dialog.close();
    if (target.isConnected && !target.disabled) callback();
  };
  dialog.showModal();
}

function requireReview(selector, message) {
  document.querySelectorAll(selector).forEach(target => {
    let approved = false;
    target.addEventListener('click', event => {
      if (approved) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      reviewAction(target, message, () => {
        approved = true;
        try { target.click(); } finally { approved = false; }
      });
    }, true);
  });
}

$(document).ready(function() {
  $('[data-review-key]').on('click', function() {
    reviewAction(this, this.dataset.reviewKey, () => this.form.requestSubmit());
  });
  // mailcow alert box generator
  window.mailcow_alert_box = function(message, type) {
    const level = ['success', 'danger', 'warning', 'info'].includes(type) ? type : 'info';
    if (level === 'danger' || level === 'info') {
      try {
        const modal = document.getElementById(sessionStorage.getItem('add_modal'));
        sessionStorage.removeItem('add_modal');
        if (modal && modal.matches('.modal') && modal.querySelector('[data-action="add_item"]')) {
          $(modal).modal('show');
        }
      } catch (_) { /* Storage may be unavailable. Still show the notice. */ }
    }
    let stack = document.querySelector('body > .mc-notices');
    if (!stack) {
      stack = document.createElement('div');
      stack.className = 'mc-notices';
      document.body.append(stack);
    }
    const notice = document.createElement('div');
    notice.className = 'mc-notice mc-notice-' + level;
    notice.setAttribute('role', level === 'danger' ? 'alert' : 'status');
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'btn-close';
    close.setAttribute('aria-label', lang_footer.dismiss);
    close.addEventListener('click', () => notice.remove());
    const content = document.createElement('span');
    content.textContent = message;
    notice.append(content, close);
    stack.append(notice);
    if (level === 'success') setTimeout(() => notice.remove(), 6000);
  }

  $(".generate_password").click(async function( event ) {   
    try { 
      var password_policy = await window.fetch("/api/v1/get/passwordpolicy", { method:'GET', cache:'no-cache' });
      var password_policy = await password_policy.json();
      random_passwd_length = password_policy.length;
    } catch(err) {
      var random_passwd_length = 8;
    }

    event.preventDefault();
    $('[data-hibp]').trigger('input');
    if (typeof($(this).closest("form").data('pwgen-length')) == "number") {
      var random_passwd = GPW.pronounceable($(this).closest("form").data('pwgen-length'))
    }
    else {
      var random_passwd = GPW.pronounceable(random_passwd_length)
    }
    $(this).closest("form").find('[data-pwgen-field]').attr('type', 'text');
    $(this).closest("form").find('[data-pwgen-field]').val(random_passwd).trigger('input');
  });
  function str_rot13(str) {
    return (str + '').replace(/[a-z]/gi, function(s){
      return String.fromCharCode(s.charCodeAt(0) + (s.toLowerCase() < 'n' ? 13 : -13))
    })
  }
  $(".rot-enc").html(function(){
    return str_rot13($(this).html())
  });
  // https://stackoverflow.com/questions/4399005/implementing-jquerys-shake-effect-with-animate
  function shake(div,interval,distance,times) {
      if(typeof interval === 'undefined') {
        interval = 100;
      }
      if(typeof distance === 'undefined') {
        distance = 10;
      }
      if(typeof times === 'undefined') {
        times = 4;
      }
    $(div).css('position','relative');
    for(var iter=0;iter<(times+1);iter++){
      $(div).animate({ left: ((iter%2==0 ? distance : distance*-1))}, interval);
    }
    $(div).animate({ left: 0},interval);
  }

  // form cache
  // A generated password can change input type. Only cache non-text choices.
  $.fn.formcache.setDefaults({controls: ['select', 'input[type=checkbox]', 'input[type=radio]']});
  $('[data-cached-form="true"][data-id]').each(function() {
    $(this).formcache({key: this.dataset.id});
  });

  //  tooltips
  $(function () {
    $('[data-bs-toggle="tooltip"]').tooltip()
  });

  // remember last navigation pill
  (function () {
    'use strict';
      // remember desktop tabs
      $('button[data-bs-toggle="tab"]').on('click', function (e) {
        if ($(this).data('dont-remember') == 1) {
          return true;
        }
        var id = $(this).parents('[role="tablist"]').attr('id');
        var key = 'lastTag';
        if (id) {
          key += ':' + id;
        }

        if (!this.dataset.bsTarget) return;
        var tab_id = this.dataset.bsTarget.substring(1);
        localStorage.setItem(key, tab_id);
      });
      // remember mobile tabs
      $('button[data-bs-target^="#collapse-tab-"]').on('click', function (e) {
        // only remember tab if its being opened
        if ($(this).hasClass('collapsed')) return false;
        var tab_id = $(this).closest('div[role="tabpanel"]').attr('id');

        if ($(this).data('dont-remember') == 1) {
          return true;
        }
        var id = $(this).parents('[role="tablist"]').attr('id');;
        var key = 'lastTag';
        if (id) {
          key += ':' + id;
        }

        localStorage.setItem(key, tab_id);
      });
      // open last tab
      $('[role="tablist"]').each(function (idx, elem) {
        var id = $(elem).attr('id');
        var key = 'lastTag';
        if (id) {
          key += ':' + id;
        }
        var lastTab = localStorage.getItem(key);
        if (!lastTab) return;
        const trigger = Array.from(elem.querySelectorAll('button[data-bs-toggle="tab"]'))
          .find(button => button.dataset.bsTarget === '#' + lastTab);
        if (trigger) {
          const parent = elem.closest('.tab-pane');
          if (parent) {
            const outer = document.getElementById('nav-' + parent.id);
            if (outer) bootstrap.Tab.getOrCreateInstance(outer).show();
          }
          trigger.click();
          $(document.getElementById(lastTab)).find('.card-body.collapse:first').collapse('show');
        }
      });
  })();
  
  // responsive tabs, scroll to opened tab
  $(document).on("shown.bs.collapse shown.bs.tab", function (e) {
	  var target = $(e.target);
	  if($(window).width() <= 767) {
		  var panel = target.closest('.responsive-tabs .card');
		  var offset = (panel.length ? panel : target).offset().top - ($('.mc-top').outerHeight() || 0) - 10;
		  $("html, body").stop().animate({
		    scrollTop: offset
		  }, 100);
	  }
  });

  // IE fix to hide scrollbars when table body is empty
  $('tbody').filter(function (index) {
    return $(this).children().length < 1;
  }).remove();

  // selectpicker
  $('select').selectpicker({
    'styleBase': 'btn btn-xs-lg',
    'noneSelectedText': lang_footer.nothing_selected
  });

  // haveibeenpwned and passwd policy
  $.ajax({
    url: '/api/v1/get/passwordpolicy/html',
    type: 'GET',
    success: function(res) {
      $(".hibp-out").after(res);
    }
  });
  $('[data-hibp]').after('<p class="small haveibeenpwned"><i class="bi bi-shield-fill-exclamation"></i> ' + lang_footer.hibp_check + '</p><span class="hibp-out"></span>');
  $('[data-hibp]').on('input', function() {
    out_field = $(this).next('.haveibeenpwned').next('.hibp-out').text('').attr('class', 'hibp-out');
  });
  $('.haveibeenpwned:not(.task-running)').on('click', function() {
    var hibp_field = $(this)
    $(hibp_field).addClass('task-running');
    var hibp_result = $(hibp_field).next('.hibp-out')
    var password_field = $(this).prev('[data-hibp]')
    if ($(password_field).val() == '') {
      shake(password_field);
    }
    else {
      $(hibp_result).attr('class', 'hibp-out badge fs-5 bg-info');
      $(hibp_result).text(lang_footer.loading);
      var password_digest = $.sha1($(password_field).val())
      var digest_five = password_digest.substring(0, 5).toUpperCase();
      var queryURL = "https://api.pwnedpasswords.com/range/" + digest_five;
      var compl_digest = password_digest.substring(5, 41).toUpperCase();
      $.ajax({
        url: queryURL,
        type: 'GET',
        success: function(res) {
          if (res.search(compl_digest) > -1){
            $(hibp_result).removeClass('badge fs-5 bg-info').addClass('badge fs-5 bg-danger');
            $(hibp_result).text(lang_footer.hibp_nok)
          } else {
            $(hibp_result).removeClass('badge fs-5 bg-info').addClass('badge fs-5 bg-success');
            $(hibp_result).text(lang_footer.hibp_ok)
          }
          $(hibp_field).removeClass('task-running');
        },
        error: function(xhr, status, error) {
          $(hibp_result).removeClass('badge fs-5 bg-info').addClass('badge fs-5 bg-warning');
          $(hibp_result).text('API error: ' + xhr.responseText)
          $(hibp_field).removeClass('task-running');
        }
      });
    }
  });

  // Disable disallowed inputs
  $('[data-acl="0"]').each(function(event){
    if ($(this).is("a")) {
      $(this).removeAttr("data-bs-toggle");
      $(this).removeAttr("data-bs-target");
      $(this).removeAttr("data-action");
      $(this).click(function(event) {
        event.preventDefault();
      });
    }
    if ($(this).is("select")) {
      $(this).selectpicker('destroy');
      $(this).replaceWith(function() {
        return '<label class="control-label"><b>' + this.innerText + '</b></label>';
      });
    }
    if ($(this).hasClass('btn-group')) {
      $(this).find('a').each(function(){
        $(this).removeClass('dropdown-toggle')
          .removeAttr('data-bs-toggle')
          .removeAttr('data-bs-target')
          .removeAttr('data-action')
          .removeAttr('id')
          .attr("disabled", true);
        $(this).click(function(event) {
          event.preventDefault();
          return;
        });
      });
      $(this).find('button').each(function() {
        $(this).attr("disabled", true);
      });
    } else if ($(this).hasClass('input-group')) {
      $(this).find('input').each(function() {
        $(this).removeClass('dropdown-toggle')
          .removeAttr('data-bs-toggle')
          .attr("disabled", true);
        $(this).click(function(event) {
          event.preventDefault();
        });
      });
      $(this).find('button').each(function() {
        $(this).attr("disabled", true);
      });
    } else if ($(this).hasClass('form-group')) {
      $(this).find('input').each(function() {
        $(this).attr("disabled", true);
      });
    } else if ($(this).hasClass('btn')) {
      $(this).attr("disabled", true);
    } else if ($(this).attr('data-provide') == 'slider') {
      $(this).attr('disabled', true);
    } else if ($(this).is(':checkbox')) {
      $(this).attr("disabled", true);
    }
    $(this).data("toggle", "tooltip");
    $(this).attr("title", lang_acl.prohibited);
    $(this).tooltip();
  });

  // disable submit after submitting form (not API driven buttons)
  $('form').submit(function() {
    if ($('form button[type="submit"]').data('submitted') == '1') {
      return false;
    } else {
      $(this).find('button[type="submit"]').first().text(lang_footer.loading);
      $('form button[type="submit"]').attr('data-submitted', '1');
      function disableF5(e) { if ((e.which || e.keyCode) == 116 || (e.which || e.keyCode) == 82) e.preventDefault(); };
      $(document).on("keydown", disableF5);
    }
  });
  // Textarea line numbers
  $(".textarea-code").numberedtextarea({allowTabChar: true});
  // Both the navigation shortcut and container rows share this dialog.
  const restart = $('#RestartContainer');
  const submit = $('#triggerRestartContainer');
  const status = $('#statusTriggerRestartContainer');
  let service = null;
  let pending = false;
  function setPending(value) {
    pending = value;
    submit.prop('disabled', pending || !service);
    restart.find('[data-bs-dismiss]').prop('disabled', pending);
  }
  restart.on('show.bs.modal', function(e) {
    service = $(e.relatedTarget).data('container');
    $('#containerName').text(service || '');
    status.empty();
    setPending(false);
  }).on('hide.bs.modal', function(e) {
    if (pending) return e.preventDefault();
    service = null;
    setPending(false);
  });
  submit.on('click', function() {
    if (pending || !service) return;
    setPending(true);
    status.text(lang_footer.restarting_container);
    $.ajax({
      url: '/inc/ajax/container_ctrl.php',
      cache: false,
      timeout: docker_timeout,
      dataType: 'html',
      data: {service, action: 'restart'}
    }).done(function(html) {
      const result = $('<div>').append($.parseHTML(html));
      const success = result.find('span.text-success').length > 0;
      status.text(result.find('span').first().text() || lang_footer.restart_unknown);
      if (success) {
        setTimeout(() => window.location.reload(), 1200);
      } else {
        setPending(false);
      }
    }).fail(function() {
      status.text(lang_footer.restart_unknown);
      setPending(false);
    });
  });

  // Jquery Datatables, enable responsive plugin
  $.extend($.fn.dataTable.defaults, {
    responsive: true
  });
  // disable default datatable click listener
  $(document).off('click', 'tbody>tr');

  // tag boxes
  $('.tag-box .tag-add').click(function(){
    addTag(this);
  });
  $(".tag-box .tag-input").keydown(function (e) {
    if (e.which == 13){
      e.preventDefault();
      addTag(this);
    }
  });

  // Dark Mode Loader
  $('#dark-mode-toggle').click(toggleDarkMode);
  if ($('#dark-mode-theme').length) {
    $('#dark-mode-toggle').prop('checked', true);
    $('.main-logo').addClass('d-none');
    $('.main-logo-dark').removeClass('d-none');
    if ($('#rspamd_logo').length) $('#rspamd_logo').attr('src', '/img/rspamd_logo_light.png');
    if ($('#rspamd_logo_sm').length) $('#rspamd_logo_sm').attr('src', '/img/rspamd_logo_light.png');
  } else {
    $('.main-logo').removeClass('d-none');
    $('.main-logo-dark').addClass('d-none');
  }
  function toggleDarkMode(){
    if($('#dark-mode-theme').length){
      $('#dark-mode-theme').remove();
      $('#dark-mode-toggle').prop('checked', false);
      $('.main-logo').removeClass('d-none');
      $('.main-logo-dark').addClass('d-none');
      if ($('#rspamd_logo').length) $('#rspamd_logo').attr('src', '/img/rspamd_logo_dark.png');
      if ($('#rspamd_logo_sm').length) $('#rspamd_logo_sm').attr('src', '/img/rspamd_logo_dark.png');
      localStorage.setItem('theme', 'light');
    }else{
      $('head').append('<link id="dark-mode-theme" rel="stylesheet" type="text/css" href="/css/themes/mailcow-darkmode.css">');
      $('#dark-mode-toggle').prop('checked', true);
      $('.main-logo').addClass('d-none');
      $('.main-logo-dark').removeClass('d-none');
      if ($('#rspamd_logo').length) $('#rspamd_logo').attr('src', '/img/rspamd_logo_light.png');
      if ($('#rspamd_logo_sm').length) $('#rspamd_logo_sm').attr('src', '/img/rspamd_logo_light.png');
      localStorage.setItem('theme', 'dark');
    }
  }
});


// https://stackoverflow.com/questions/24816/escaping-html-strings-with-jquery
function escapeHtml(n){var entityMap={"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;","/":"&#x2F;","`":"&#x60;","=":"&#x3D;"}; return String(n).replace(/[&<>"'`=\/]/g,function(n){return entityMap[n]})}
function unescapeHtml(t){var n={"&amp;":"&","&lt;":"<","&gt;":">","&quot;":'"',"&#39;":"'","&#x2F;":"/","&#x60;":"`","&#x3D;":"="};return String(t).replace(/&amp;|&lt;|&gt;|&quot;|&#39;|&#x2F|&#x60|&#x3D;/g,function(t){return n[t]})}

function addTag(tagAddElem, tag = null){
  var tagboxElem = $(tagAddElem).parent();
  var tagInputElem = $(tagboxElem).find(".tag-input")[0];
  var tagValuesElem = $(tagboxElem).find(".tag-values")[0];

  if (!tag)
    tag = $(tagInputElem).val();
  if (!tag) return;
  var value_tags = [];
  try {
    value_tags = JSON.parse($(tagValuesElem).val());
  } catch {}
  if (!Array.isArray(value_tags)) value_tags = [];
  if (value_tags.includes(tag)) return;

  $('<span class="badge bg-primary tag-badge btn-badge"><i class="bi bi-tag-fill"></i> ' + escapeHtml(tag) + '</span>').insertBefore('.tag-input').click(function(){
    var del_tag = unescapeHtml($(this).text());
    var del_tags = [];
    try {
      del_tags = JSON.parse($(tagValuesElem).val());
    } catch {}
    if (Array.isArray(del_tags)){
      del_tags.splice(del_tags.indexOf(del_tag), 1);
      $(tagValuesElem).val(JSON.stringify(del_tags));
    }
    $(this).remove();
  });

  value_tags.push(tag);
  $(tagValuesElem).val(JSON.stringify(value_tags));
  $(tagInputElem).val('');
}
function copyToClipboard(id) {
  var copyText = document.getElementById(id);
  copyText.select();
  copyText.setSelectionRange(0, 99999);
  // only works with https connections
  navigator.clipboard.writeText(copyText.value);
  mailcow_alert_box(lang.copy_to_clipboard, "success");
}
