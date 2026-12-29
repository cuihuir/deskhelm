#!/bin/bash
# 仅通过已验证的管理 SSH 运行。参数是本地模板生成的公开配置。
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
ssh_port=$1 route_port=$2 config=$3 authorized=$4 service=$5
base=/etc/deskhelm-relay
key=$base/ssh_host_ed25519_key
unit=deskhelm-relay.service
file=/etc/systemd/system/$unit
login=deskhelm-relay
fail() { printf 'DeskHelm: %s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 && -d /run/systemd/system && -x /usr/sbin/sshd && -x /usr/sbin/nologin ]] ||
  fail '需要 root、systemd 和 OpenSSH Server / Needs root, systemd and OpenSSH Server'
for tool in ss ssh-keygen useradd systemctl flock cmp; do command -v "$tool" >/dev/null || fail "缺少 $tool / Missing $tool"; done
exec 9>/run/deskhelm-relay-setup.lock
flock -n 9 || fail '另一个部署正在运行 / Another deployment is running'
stage=$(mktemp -d /etc/.deskhelm-relay.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
printf '%s' "$config" > "$stage/sshd_config"
printf '%s' "$authorized" > "$stage/authorized_keys"
printf '%s' "$service" > "$stage/unit"
if [[ -e $base || -L $base || -e $file || -L $file ]]; then
  [[ ! -L $base && ! -L $file && -f $base/setup-v1 && -f $key ]] &&
    cmp -s "$stage/unit" "$file" && cmp -s "$stage/sshd_config" "$base/sshd_config" &&
    grep -Fxq -- "$(cat "$stage/authorized_keys")" "$base/authorized_keys" || fail '已有其他安装或配置有变化，不覆盖 / Another installation exists or its configuration changed; nothing was overwritten'
else
  [[ $(systemctl show -p LoadState --value "$unit") == not-found ]] || fail '已有同名服务 / A service with this name exists'
  if getent passwd "$login" >/dev/null || getent group "$login" >/dev/null; then fail '已有同名用户或组 / A user or group with this name exists'; fi
  for port in "$ssh_port" "$route_port"; do
    listeners=$(ss -H -ltn "sport = :$port")
    [[ -z $listeners ]] || fail "TCP $port 已占用 / TCP $port is in use"
  done
  ssh-keygen -q -t ed25519 -N '' -f "$stage/ssh_host_ed25519_key"
  printf '%s' "${config//$base/$stage}" > "$stage/check"
  /usr/sbin/sshd -t -f "$stage/check"
  rm "$stage/check"
  chmod 644 "$stage/authorized_keys" "$stage/ssh_host_ed25519_key.pub"
  touch "$stage/setup-v1"
  useradd --system --no-create-home --user-group --password '*' --home-dir "$base/no-home" --shell /usr/sbin/nologin "$login"
  installed= moved=
  rollback() {
    if [[ -n ${installed:-} ]]; then
      systemctl disable --now "$unit" || true
      rm -f "$file"
      systemctl daemon-reload || true
    fi
    if [[ -n ${moved:-} ]]; then rm -rf -- "$base"; fi
    userdel "$login" || true
  }
  trap 'rollback; rm -rf -- "$stage"' EXIT
  mv -Tn "$stage" "$base"
  [[ ! -d $stage ]] || fail '目录已存在 / The directory exists'
  moved=1
  chmod 755 "$base"
  ln -T "$base/unit" "$file"
  installed=1
  rm "$base/unit"
  chmod 644 "$file"
  systemctl daemon-reload
fi
[[ $(systemctl show -p FragmentPath --value "$unit") == "$file" && -z $(systemctl show -p DropInPaths --value "$unit") ]] || fail '检测到其他服务配置 / Found other configuration for this service'
/usr/sbin/sshd -t -f "$base/sshd_config"
systemctl enable --now "$unit"
systemctl is-enabled --quiet "$unit"
systemctl is-active --quiet "$unit"
for i in {1..30}; do
  pid=$(systemctl show -p MainPID --value "$unit")
  sockets=$(ss -H -ltnp "sport = :$ssh_port")
  if [[ $pid != 0 && $sockets == *"pid=$pid,"* ]]; then
    [[ $(ssh-keygen -y -f "$key" | cut -d" " -f1,2) == "$(cut -d" " -f1,2 "$key.pub")" ]] || fail '网关公钥不匹配 / The gateway public key does not match'
    trap 'rm -rf -- "$stage"' EXIT
    exit 0
  fi
  sleep 0.1
done
fail "专用 sshd 未监听 TCP $ssh_port / The gateway sshd is not listening on TCP $ssh_port"
