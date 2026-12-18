$(document).ready(function() {
  // The head already migrated the old theme setting before sign-in cleanup.
  try { localStorage.clear(); } catch (_) { /* Storage may be disabled. */ }
});
