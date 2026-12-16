[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ipaddress] $Address,
    [Parameter(Mandatory)] [string] $Identity,
    [ipaddress] $BindAddress
)

$ErrorActionPreference = 'Stop'
if ($Address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
    throw 'Specify the IPv4 address of the HTTPS server.'
}
if (-not (Test-Path -LiteralPath $Identity -PathType Leaf)) {
    throw 'The SSH identity file is missing.'
}
$target = "root@$Address"
$sshOptions = @(
    '-o', 'BatchMode=yes',
    '-o', 'IdentitiesOnly=yes',
    '-o', 'StrictHostKeyChecking=yes',
    '-o', 'ConnectTimeout=15',
    '-o', 'ServerAliveInterval=10',
    '-i', $Identity
)
$curlOptions = @('--silent', '--show-error', '--fail', '--max-time', '15')
if ($BindAddress) {
    if ($BindAddress.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        throw 'Specify an IPv4 address for the local network interface.'
    }
    $sshOptions += @('-o', "BindAddress=$BindAddress")
    $curlOptions += @('--interface', $BindAddress.ToString())
}
$archive = Join-Path ([IO.Path]::GetTempPath()) ("dormfix-web-" + [Guid]::NewGuid().ToString('N') + '.tar.gz')

try {
    & tar.exe -czf $archive -C $PSScriptRoot -- commandant worker student superadmin cabinet-assets
    if ($LASTEXITCODE -ne 0) { throw 'Could not package the cabinet files.' }

    $stage = & ssh.exe @sshOptions $target 'mktemp -d /var/tmp/dormfix-upload.XXXXXXXX'
    if ($LASTEXITCODE -ne 0 -or $stage -cnotmatch '^/var/tmp/dormfix-upload\.[A-Za-z0-9]{8}$') {
        throw 'Could not open the deployment folder on the VPS.'
    }
    & scp.exe @sshOptions $archive "${target}:$stage/cabinets.tar.gz"
    if ($LASTEXITCODE -ne 0) { throw 'Could not upload the static files to the VPS.' }

    $deployment = @'
set -euo pipefail
stage=$1
address=$2
case "$stage" in /var/tmp/dormfix-upload.*) ;; *) exit 2 ;; esac
test -f "$stage/cabinets.tar.gz"
cleanup_stage() {
    rm -f -- "$stage/nginx.original" "$stage/snippet.original" "$stage/cabinets.tar.gz"
    rmdir -- "$stage"
}
trap cleanup_stage EXIT
curl -fsS --max-time 10 http://127.0.0.1:8000/health >/dev/null

base=/var/www/dormfix
config=/etc/nginx/sites-available/serviceproject
snippet=/etc/nginx/snippets/dormfix-cabinets.conf
test -f "$config"
install -d -m 0755 "$base" "$base/releases"
exec 9>"$base/.publish.lock"
flock 9
release=$(mktemp -d "$base/releases/web.XXXXXXXX")
chmod 0755 "$release"

backup="$stage/nginx.original"
cp -p "$config" "$backup"
if [ -f "$snippet" ]; then
    cp -p "$snippet" "$stage/snippet.original"
fi
previous_link=
if [ -L "$base/current" ]; then
    previous_link=$(readlink "$base/current")
else
    test ! -e "$base/current"
fi
promoted=0
snippet_modified=0

cleanup() {
    local status=$?
    if [ "$status" -ne 0 ]; then
        if [ "$snippet_modified" -eq 1 ]; then
            if [ -f "$stage/snippet.original" ]; then
                cp -p "$stage/snippet.original" "$snippet"
            else
                rm -f -- "$snippet"
            fi
        fi
        if [ "$promoted" -eq 1 ]; then
            if [ -n "$previous_link" ]; then
                ln -sfn "$previous_link" "$base/current"
            else
                unlink "$base/current"
            fi
            cp -p "$backup" "$config"
            nginx -t -q && systemctl reload nginx
        fi
    fi
    if [ "$status" -ne 0 ] && [[ "$release" == "$base"/releases/web.* ]]; then
        rm -rf -- "$release"
    fi
    cleanup_stage
}
trap cleanup EXIT

tar -xzf "$stage/cabinets.tar.gz" --no-same-owner -C "$release"
find "$release" -type d -exec chmod 0755 {} +
find "$release" -type f -exec chmod 0644 {} +
test -s "$release/commandant/index.html"
test -s "$release/worker/index.html"
test -s "$release/student/index.html"
test -s "$release/superadmin/index.html"
test -s "$release/cabinet-assets/app.js"
test -s "$release/cabinet-assets/student.js"
test -s "$release/cabinet-assets/photos.js"
test -s "$release/cabinet-assets/superadmin.js"
test -s "$release/cabinet-assets/vendor/qrcode.js"
test -s "$release/cabinet-assets/styles.css"

snippet_modified=1
cat >"$snippet" <<'NGINX'
location = /commandant { return 308 /commandant/; }
location = /worker { return 308 /worker/; }
location = /student { return 308 /student/; }
location = /superadmin { return 308 /superadmin/; }
location ~ ^/(commandant|worker|student|superadmin)/$ {
    root /var/www/dormfix/current;
    try_files /$1/index.html =404;
    add_header Cache-Control "no-cache";
    add_header Content-Security-Policy "default-src 'self'; img-src 'self' blob:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'self'";
}
location ~ ^/(telegram/)?requests/with-photos$ {
    client_max_body_size 25m;
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
}
location ^~ /cabinet-assets/ {
    root /var/www/dormfix/current;
    try_files $uri =404;
    add_header Cache-Control "no-cache";
}
NGINX
pending_link="$base/.next-${release##*/}"
ln -s "$release" "$pending_link"
mv -Tf "$pending_link" "$base/current"
promoted=1
python3 - "$config" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
config = path.read_text(encoding="utf-8")
include = "    include /etc/nginx/snippets/dormfix-cabinets.conf;\n"
if include not in config:
    proxy = r"(?m)^([ \t]*)location / \{\n[ \t]*proxy_pass http://127\.0\.0\.1:8000;"
    matches = list(re.finditer(proxy, config))
    if len(matches) != 1:
        raise SystemExit("Could not identify the FastAPI location in the HTTPS server.")
    offset = matches[0].start()
    path.write_text(config[:offset] + include + "\n" + config[offset:], encoding="utf-8")
PY
nginx -t -q
systemctl reload nginx

call_https() {
    local path=$1 result attempt
    for attempt in 1 2 3 4 5 6; do
        if result=$(curl --noproxy '*' --connect-to "$address:443:127.0.0.1:443" \
            --max-time 5 -fs "https://$address$path"); then
            printf '%s\n' "$result"
            return 0
        fi
        sleep 1
    done
    printf 'HTTPS verification did not succeed for %s\n' "$path" >&2
    return 1
}
call_https /commandant/ | grep -F 'data-role="commandant"'
call_https /worker/ | grep -F 'data-role="worker"'
call_https /student/ | grep -F 'data-role="resident"'
call_https /superadmin/ | grep -F 'data-role="superadmin"'
call_https /cabinet-assets/app.js >/dev/null
call_https /cabinet-assets/student.js >/dev/null
call_https /cabinet-assets/photos.js >/dev/null
call_https /cabinet-assets/vendor/qrcode.js >/dev/null
call_https /health
echo
'@

    $lf = [string][char]10
    $payload = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($deployment -replace '\r\n', $lf) + $lf))
    & ssh.exe @sshOptions $target "printf %s $payload | base64 -d | bash -s -- $stage $Address"
    if ($LASTEXITCODE -ne 0) { throw 'The VPS could not finish publishing the cabinets.' }

    foreach ($path in '/commandant/', '/worker/', '/student/', '/superadmin/', '/cabinet-assets/superadmin.js', '/cabinet-assets/styles.css', '/health') {
        & curl.exe @curlOptions --output NUL --write-out '%{http_code} %{url_effective}\n' "https://$Address$path"
        if ($LASTEXITCODE -ne 0) { throw "Public HTTPS verification failed for $path." }
    }
} finally {
    if (Test-Path -LiteralPath $archive -PathType Leaf) { Remove-Item -LiteralPath $archive }
}
