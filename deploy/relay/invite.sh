#!/bin/bash
# 仅通过已验证的管理 SSH 运行：给已有网关加一把只能开放一个端口的公钥。
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
ssh_port=$1 route_port=$2 authorized=$3
base=/etc/deskhelm-relay
keys=$base/authorized_keys
fail() { printf 'DeskHelm: %s\n' "$*" >&2; exit 1; }
[[ $EUID == 0 ]] || fail '需要 root'
[[ ! -L $base && -f $keys && ! -L $keys && -f $base/sshd_config ]] || fail '这台服务器上没有 DeskHelm 网关'
grep -Fxq "Port $ssh_port" "$base/sshd_config" || fail "网关不使用 TCP $ssh_port，请用 --ssh-port 指定"
exec 9>/run/deskhelm-relay-setup.lock
flock -n 9 || fail '另一个部署正在运行'
if grep -Fq "permitlisten=\"0.0.0.0:$route_port\"" "$keys"; then fail "TCP $route_port 已分配给另一台电脑"; fi
[[ -z $(ss -H -ltn "sport = :$route_port") ]] || fail "TCP $route_port 已占用"
next=$(mktemp "$base/.authorized_keys.XXXXXXXX")
trap 'rm -f -- "$next"' EXIT
cat "$keys" > "$next"
[[ -z $(tail -c1 "$next") ]] || echo >> "$next"
printf '%s\n' "${authorized%$'\n'}" >> "$next"
chmod 644 "$next"
mv -T "$next" "$keys"
