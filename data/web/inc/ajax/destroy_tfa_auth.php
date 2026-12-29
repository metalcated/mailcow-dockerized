<?php
session_start(['use_strict_mode' => true, 'cookie_httponly' => true, 'cookie_samesite' => 'Lax']);
unset($_SESSION['password_reset'], $_SESSION['pending_pw_reset_token'], $_SESSION['pending_pw_new_password']);
unset($_SESSION['pending_mailcow_cc_username']);
unset($_SESSION['pending_mailcow_cc_role'], $_SESSION['pending_mailcow_cc_stamp']);
unset($_SESSION['pending_tfa_methods']);
?>
