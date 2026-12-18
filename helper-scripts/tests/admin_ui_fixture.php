<?php
// Render the real templates offline. Never bootstrap sessions or services.
if (PHP_SAPI !== 'cli') exit(1);
$web = realpath(__DIR__.'/../../data/web');
require $web.'/inc/lib/vendor/autoload.php';
require $web.'/inc/functions.inc.php';
$page = $argv[1] ?? 'debug';
$role = $argv[2] ?? 'admin';
if (!in_array($page, ['debug','index','reset-password','admin','mailbox','edit','queue','quarantine','user','domainadmin'], true)) exit(2);
if (isset($argv[4])) {
  $type = $argv[4];
  if (!in_array($type, ['js','css'], true)) exit(2);
  $class = strtoupper($type).'minifierExtended';
  require $web.'/inc/lib/'.$class.'.php';
  $bundle = new $class();
  if ($type === 'css') $bundle->add($web.'/css/themes/lumen-bootstrap.css');
  foreach (glob("$web/$type/build/*.$type") as $file) $bundle->add($file);
  $site = $page === 'domainadmin' ? 'user' : $page;
  $file = "$web/$type/site/$site.$type";
  if (is_file($file)) $bundle->add($file);
  if ($type === 'js') {
    if ($site === 'mailbox') $bundle->add($web.'/js/presets/sieveMailbox.js');
    if ($site === 'admin') $bundle->add($web.'/js/presets/rspamd.js');
    if (in_array($site, ['mailbox','admin','user','edit'], true)) $bundle->add($web.'/js/site/pwgen.js');
  }
  echo $bundle->minify();
  exit;
}
$_SERVER['DOCUMENT_ROOT'] = $web;
$_SERVER['REQUEST_URI'] = '/'.$page;
$DEV_MODE = false;
require $web.'/inc/twig.inc.php';
$twig->setCache(false);
$lang = json_decode(file_get_contents($web.'/lang/lang.en-gb.json'), true, 512, JSON_THROW_ON_ERROR);
$data = [
  'acl_json'=>'{}', 'dkim_blind_domains'=>[], 'csrf_token'=>'fixture-csrf',
  'quarantine_settings'=>['retention_size'=>1000,'max_size'=>25],
  'is_dual'=>'false', 'allow_admin_email_login'=>'false', 'lang_rl'=>json_encode($lang['ratelimit']),
  'mailboxdata'=>['quota_used'=>5368709120,'quota'=>10737418240,'percent_in_use'=>50,'percent_class'=>'info','messages'=>1048,
    'attributes'=>['imap_access'=>1,'smtp_access'=>1,'sieve_access'=>1,'sogo_access'=>1,'pop3_access'=>0]],
  'tfa_data'=>['additional'=>[['id'=>7,'key_id'=>'Authenticator']]],
  'fido2_data'=>[['cid'=>'fixture','fn'=>'Security key','subject'=>'Example device']],
  'uri'=>$_SERVER['REQUEST_URI'], 'lang' => $lang, 'hostname' => 'mail.example.org', 'timezone' => 'America/New_York',
  'mailcow_cc_role' => $role, 'role' => $role, 'mailcow_cc_username' => $role ? 'operator' : '',
  'mailcow_info' => ['mailcow_branch'=>'legacy', 'version_tag'=>'example', 'git_commit_date'=>'2026-12-17 12:00:00'], 'session_lifetime'=>3600,
  'ui_texts' => ['title_name'=>'Mail administration', 'main_name'=>'Mail administration', 'apps_name'=>'Apps'],
  'mailcow_locale'=>'en-gb','available_languages'=>['en-gb'=>'English', 'de'=>'Deutsch'],
  'is_master'=>true, 'ip_check'=>1, 'log_lines'=>100,'pagination_size'=>25,'log_pagination_size'=>25,
  'docker_timeout'=>2, 'js_path'=>'/test.js', 'css_path'=>'/test.css',
  'vmail_df'=>['/dev/vda','200 GB','82 GB','118 GB','41%'],
  'mailcow_apps'=>[['link'=>'/SOGo/','name'=>'SOGo']], 'app_links'=>[],
  'logo'=>in_array($argv[3] ?? '', ['light','both']) ? '/light.png' : '',
  'logo_dark'=>in_array($argv[3] ?? '', ['dark','both']) ? '/dark.png' : ''
];
foreach ($lang as $key=>$group) $data['lang_'.$key] = json_encode($group);
foreach (['clamd','dockerapi','dovecot','mysql','nginx','postfix','redis','rspamd','sogo','unbound','watchdog'] as $name) {
  $data['containers'][$name.'-mailcow'] = [
    'Id'=>$name, 'Config'=>['Image'=>'ghcr.io/mailcow/'.$name.':example@sha256:'.str_repeat('a',64)],
    'State'=>['Running'=>$name !== 'clamd', 'StartedAtHR'=>'2026-12-17T12:00:00Z']
  ];
}
if (getenv('MC_UI_PREVIEW') === '1') {
  $data['ui_texts']['title_name'] = $data['ui_texts']['main_name'] = 'Mail console';
  $data['logo'] = $data['logo_dark'] = $data['site_icon'] = '/gn.png';
  $data['mailcow_info']['mailcow_branch'] = 'Preview';
  $data['available_languages'] = ['en-gb'=>'English'];
  $data['quarantine_notification'] = 'daily';
  $data['quarantine_category'] = 'reject';
  if ($role === 'user') $data['mailcow_cc_username'] = 'sales@example.org';
  if ($role === 'domainadmin') $data['mailcow_cc_username'] = 'manager';
}
if ($page === 'quarantine') {
  $data['acl'] = ['quarantine'=>1, 'quarantine_attachments'=>1];
  $data['acl_json'] = json_encode($data['acl']);
}
if ($page === 'edit') {
  $data['acl'] = ['pushover'=>1];
  $data['mailbox'] = 'billing@example.org';
  $data['return_to'] = '/mailbox';
  $data['result'] = $data['mailbox_details'] = [
    'username'=>$data['mailbox'], 'name'=>'Billing', 'domain'=>'example.org', 'active'=>1,
    'quota'=>10737418240, 'max_new_quota'=>21474836480, 'tags'=>[], 'attributes'=>[]
  ];
  $page = 'edit/mailbox';
  if (getenv('MC_UI_PREVIEW') === '1') {
    $record = json_decode(getenv('MC_UI_RECORD'), true, 512, JSON_THROW_ON_ERROR);
    $type = $record['type'];
    if (!in_array($type, ['domain','mailbox','alias'], true)) exit(2);
    $page = 'edit/'.$type;
    $data['uri'] = '/'.$page.'/'.rawurlencode($record['key']);
    $data[$type] = $record['key'];
    $data['result'] = $record['row'];
    if ($type === 'mailbox') {
      $data['result']['max_new_quota'] = $data['result']['max_quota_for_mbox'];
      $data['mailbox_details'] = $data['result'];
    }
    if ($type === 'alias') $data['goto'] = $data['result']['goto'];
  }
}
echo $twig->render($page.'.twig', $data);
