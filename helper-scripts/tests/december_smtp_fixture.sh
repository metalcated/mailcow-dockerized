#!/bin/sh
# Disposable Postfix only. Its network namespace is shared with offline DNS and tlspol.
set -eu
test ! -e /opt/postfix/conf/main.cf
mkdir -p /opt/postfix/conf /tmp/inbox
chown nobody /tmp/inbox
cd /opt/postfix/conf
awk '/^[a-z]/ { $5="n" } {print}' /etc/postfix/master.cf > master.cf
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=IP:127.0.0.1 -keyout /tmp/key.pem -out /tmp/cert.pem 2>/dev/null
cat <<'CONF' > main.cf
compatibility_level = 3.9
myhostname = mail.one.test
mydestination = localhost
inet_interfaces = loopback-only
inet_protocols = ipv4
mynetworks = 127.0.0.1/32
smtpd_relay_restrictions = permit_mynetworks,reject
smtpd_tls_security_level = encrypt
smtpd_tls_cert_file = /tmp/cert.pem
smtpd_tls_key_file = /tmp/key.pem
smtp_tls_security_level = encrypt
smtp_tls_policy_maps = socketmap:inet:127.0.0.1:8642:QUERYwithTLSRPT
transport_maps = inline:{one.test=fixture:}
local_recipient_maps =
alias_maps =
local_transport = fixture
maillog_file = /var/log/postfix.log
CONF
printf '%s\n' 'fixture unix - n n - - pipe flags=Rq user=nobody argv=/bin/sh /tmp/deliver' >> master.cf
printf '%s\n' 'cat > /tmp/inbox/message' > /tmp/deliver
postfix -c /opt/postfix/conf start
trap 'postfix -c /opt/postfix/conf stop || true; tail -n 16 /var/log/postfix.log' EXIT
python3 - <<'PY'
import email.policy
import smtplib
import ssl
import time
from email.message import EmailMessage
from pathlib import Path

msg = EmailMessage()
msg["From"] = "sender@example.invalid"
msg["To"] = "box@one.test"
msg["Subject"] = "Attachment round trip"
msg.set_content("Local fixture")
body = bytes(range(256))
msg.add_attachment(body, maintype="application", subtype="octet-stream", filename="fixture.bin")
with smtplib.SMTP("127.0.0.1", 25, timeout=12) as smtp:
    smtp.starttls(context=ssl.create_default_context(cafile="/tmp/cert.pem"))
    assert smtp.sock.version() in ("TLSv1.2", "TLSv1.3")
    assert not smtp.send_message(msg)
path = Path("/tmp/inbox/message")
for _ in range(60):
    if path.exists() and path.stat().st_size:
        data = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
        if [p.get_content() for p in data.iter_attachments()] == [body]:
            break
    time.sleep(.2)
else:
    raise AssertionError(Path("/var/log/postfix.log").read_text()[-1400:])
PY
