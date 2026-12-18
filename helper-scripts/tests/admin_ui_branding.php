<?php
// Offline CLI check. No live Redis connection, users or credentials.
if (PHP_SAPI !== 'cli') exit(1);
require __DIR__.'/../../data/web/inc/functions.customize.inc.php';
$redis = new class {
  public array $values = [];
  function get($k) {return $this->values[$k] ?? false;}
  function set($k, $v) {$this->values[$k] = $v;}
  function del($k) {unset($this->values[$k]);return true;}
};
function check($ok, $message) {
  if (!$ok) throw new RuntimeException($message);
}
function uploadSlot($slot, $file) {
  customize('add', $slot, [$slot=>['tmp_name'=>$file, 'type'=>'image/png','size'=>filesize($file)]]);
}
$LOGO_LIMITS = ['max_size'=>15*1024*1024,'max_width'=>1920,'max_height'=>1920];
$DEMO_MODE = false;
$_SESSION = ['mailcow_cc_role'=>'admin'];
$mark = $argv[1] ?? __DIR__.'/../../data/web/api/favicon-32x32.png';
$normal = $argv[2] ?? __DIR__.'/../../data/web/img/rspamd_logo_dark.png';
$dark = $argv[3] ?? __DIR__.'/../../data/web/img/rspamd_logo_light.png';
foreach (['main_logo'=>$normal, 'main_logo_dark'=>$dark, 'site_icon'=>$mark] as $slot=>$file) {
  uploadSlot($slot,$file);
  check(customize('get',$slot) === 'data:image/png;base64,'.base64_encode(file_get_contents($file)), $slot);
}
$before = $redis->values;
uploadSlot('site_icon',$normal);
check(end($_SESSION['return'])['type'] === 'danger' && $before === $redis->values, 'Non-square icon');
foreach (['domainadmin','user','admin'] as $role) {
  $_SESSION['mailcow_cc_role']=$role;
  $DEMO_MODE = $role === 'admin';
  customize('delete','main_logo');
  uploadSlot('main_logo',$dark);
  check($redis->values === $before, 'Restricted write: '.$role);
}
$DEMO_MODE = false;
uploadSlot('main_logo',$dark);
check(customize('get','main_logo') === $before['MAIN_LOGO_DARK'], 'Replacement');
customize('delete','main_logo_dark');
check(!customize('get','main_logo_dark') && customize('get','site_icon') === $before['SITE_ICON'], 'Isolated reset');
check(customize('get','main_logo_dark_specs') === false, 'Missing image');
check(customize('get','main_logo_specs')['geometry']['width'] > 0, 'Image metadata');
echo 'Branding checks passed on PHP '.PHP_VERSION.PHP_EOL;
