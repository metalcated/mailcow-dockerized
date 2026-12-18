<?php
// Render the real templates offline. Never bootstrap sessions or services.
if (PHP_SAPI !== 'cli') exit(1);
$web = realpath(__DIR__.'/../../data/web');
require $web.'/inc/lib/vendor/autoload.php';
$page = $argv[1] ?? 'debug';
$role = $argv[2] ?? 'admin';
if (!in_array($page, ['debug','index','reset-password','admin','mailbox','queue','quarantine','user','domainadmin'], true)) exit(2);
$_SERVER['DOCUMENT_ROOT'] = $web;
$_SERVER['REQUEST_URI'] = '/'.$page;
$DEV_MODE = false;
require $web.'/inc/twig.inc.php';
$twig->setCache(false);
$lang = json_decode(file_get_contents($web.'/lang/lang.en-gb.json'), true, 512, JSON_THROW_ON_ERROR);
$data = [
  'lang' => $lang, 'hostname' => 'mail.example.org', 'timezone' => 'America/New_York',
  'mailcow_cc_role' => $role, 'role' => $role, 'mailcow_cc_username' => $role ? 'operator' : '',
  'mailcow_info' => ['mailcow_branch'=>'legacy', 'version_tag'=>'example'], 'session_lifetime'=>3600,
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
echo $twig->render($page.'.twig', $data);
