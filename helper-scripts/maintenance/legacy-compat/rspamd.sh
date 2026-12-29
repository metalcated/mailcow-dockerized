#!/bin/bash
set -eu
# Keep generated credentials on tmpfs, never in the bind-mounted Git template.
dir=/run/mailcow-redis
module=/etc/rspamd/modules.d/redis.conf
test "$(stat -f -c %T "$dir")" = tmpfs
test "$(sha256sum /docker-entrypoint.sh | cut -d' ' -f1)" = e27dcf82e69af6c796a19117d6bf0ab2f14036b61d6e36f57458476bc64083f6
case "$(sha256sum "$module" | cut -d' ' -f1)" in
  570c582aa918837307bde3da022d40830137ddc3308b9a85e9746a77401e0eec)
    sed -i 's|\$LOCAL_CONFDIR/local.d/redis.conf|/run/mailcow-redis/redis.conf|' "$module" ;;
  eb3a684732c3d6beb4456f84176a38b8138f6607e69b9188e3ac480ad55c9f74) ;;
  *) echo 'Review updated Rspamd Redis module before startup' >&2; exit 1 ;;
esac
chown root:_rspamd "$dir"
chmod 750 "$dir"
install -m 640 -o root -g _rspamd /dev/null "$dir/redis.conf"
sed -e 's|/etc/rspamd/local.d/redis.conf|/run/mailcow-redis/redis.conf|g' \
    -e 's/redis-cli /REDISCLI_AUTH="$REDISPASS" redis-cli /g' \
    -e 's/ -a ${REDISPASS} --no-auth-warning//g' \
    /docker-entrypoint.sh > "$dir/entry.sh"
exec /bin/bash "$dir/entry.sh" "$@"
