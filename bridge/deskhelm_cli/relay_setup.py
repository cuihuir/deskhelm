"""通过工作站已信任的管理 SSH 安装并验证专用中继。"""

import argparse
import base64
from contextlib import closing
from deskhelm_protocol.language import tr
import hashlib
import http.client
import os
from pathlib import Path
import re
import shlex
import socket
import ssl
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

from deskhelm_web.lan import LanSurface, normalize_public_host, normalize_public_port
from .relay_invite import Invitation
from .link import RELAY_NAME, SshTunnel, relay_launcher

_FILES = Path(__file__).resolve().parents[2] / 'deploy/relay'
_BASE = '/etc/deskhelm-relay'


def named_launcher(name: str) -> Path:
    if not RELAY_NAME.fullmatch(name):
        raise ValueError(tr("网关名须为 1–40 位字母、数字、下划线或短横线，以字母或数字开头"))
    return relay_launcher().parent / name / 'connect'


def _save(path: Path, data: str, mode: int = 0o600) -> None:
    if not os.path.lexists(path):
        with TemporaryDirectory(dir=path.parent) as scratch:
            temp = Path(scratch) / 'new'
            temp.write_text(data)
            temp.chmod(mode)
            os.link(temp, path)
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != mode or path.read_text() != data):
        raise RuntimeError(tr("已有配置或身份不匹配，不覆盖 {name}", name=path.name))


def _output(*command) -> str:
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True, timeout=60).stdout


def _admin(target, admin_port):
    ssh = ['ssh', '-o', 'StrictHostKeyChecking=yes', '-o', 'ForwardAgent=no', '-o',
           'ClearAllForwardings=yes', '-o', 'ConnectTimeout=10', '-p', str(admin_port)]
    return ssh, [] if target.startswith('root@') else ['sudo', '--']


def _host_key(ssh, target):
    key = _output(*ssh, '-T', '--', target, f'cut -d" " -f1,2 {_BASE}/ssh_host_ed25519_key.pub').strip()
    if not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/]{68}', key):
        raise RuntimeError(tr("管理 SSH 未返回唯一的网关 Ed25519 公钥"))
    return key


def _install(target, admin_port, ssh_port, port, identity):
    config = _output(_FILES / 'render-config', str(ssh_port), f'{_BASE}/ssh_host_ed25519_key',
                     f'{_BASE}/authorized_keys')
    authorized = _output(_FILES / 'authorized-key', str(port), identity.with_suffix('.pub'))
    service = (_FILES / 'deskhelm-relay.service').read_text()
    script = (_FILES / 'setup.sh').read_text()
    ssh, prefix = _admin(target, admin_port)
    command = shlex.join([*prefix, '/bin/bash', '-c', script, 'deskhelm-setup',
                          str(ssh_port), str(port), config, authorized, service])
    subprocess.run([*ssh, '-tt', '--', target, command], check=True, timeout=180)
    return _host_key(ssh, target)


def _probe(web, root):
    host, port = web.pairing_address
    identity, = root.glob('*/identity.pem')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_verify_locations(cafile=str(identity))
    with socket.create_connection((host, port), timeout=6) as raw, context.wrap_socket(raw, server_hostname=host) as tls:
        if hashlib.sha256(tls.getpeercert(True)).hexdigest() != web._pin:
            raise RuntimeError(tr("工作站证书不匹配"))
        with closing(http.client.HTTPConnection(host, port)) as connection:
            connection.sock = tls
            connection.request('GET', '/api/snapshot')
            if connection.getresponse().status != 401:
                raise RuntimeError(tr("未认证请求没有返回 401"))


def _check(host, ssh_port, port, identity, known):
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        with closing(LanSurface(root / 'bridge.sock', host=host, port=port, public=True, state_dir=root)) as web:
            web.start()
            with closing(SshTunnel(host, ssh_port, port, web.port, identity, known)) as tunnel:
                if not tunnel.connect():
                    raise RuntimeError(tr("专用 SSH 或转发未获确认：检查 TCP {ssh_port}、公钥和 TCP {port} 占用", ssh_port=ssh_port, port=port))
                print(tr("转发已确认，检查公网 TCP {port}、TLS 1.3、证书和认证…", port=port), file=sys.stderr, flush=True)
                _probe(web, root)


def _setup(args):
    user, _, ip = args.target.partition('@')
    if not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_-]*', user):
        raise ValueError(tr("需要 USER@公网IPv4"))
    host = normalize_public_host(ip)
    ssh_port, port = normalize_public_port(args.ssh_port), normalize_public_port(args.port)
    if not 1 <= args.admin_port <= 65535 or len({args.admin_port, ssh_port, port}) != 3:
        raise ValueError(tr("管理 SSH、网关 SSH 和公网路由需要三个不同的有效端口"))
    launcher = named_launcher(args.name) if args.name else relay_launcher()
    directory = launcher.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise RuntimeError(tr("请检查本地中继目录的权限和所有者"))
    identity, known = directory / 'workstation', directory / 'known_hosts'
    command = shlex.join(['deskhelm', 'link', '--relay', host, '--ssh-port', str(ssh_port),
                          '--port', str(port), '--identity', str(identity), '--known-hosts', str(known)])
    script = f'#!/bin/sh\nexec {command}\n'
    marker = directory / '.setup-v1'
    if not os.path.lexists(marker) and any(directory.iterdir()):
        raise RuntimeError(tr("已有本地配置，不覆盖。请用 --name 另选空目录"))
    _save(marker, script)
    if os.path.lexists(launcher):
        _save(launcher, script, 0o700)
    if not os.path.lexists(identity):
        if any(os.path.lexists(p) for p in (identity.with_suffix('.pub'), known, launcher)):
            raise RuntimeError(tr("工作站私钥丢失，拒绝替换"))
        with TemporaryDirectory(dir=directory) as scratch:
            key = Path(scratch) / 'key'
            _output('ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'deskhelm', '-f', key)
            os.link(key, identity)
    info = identity.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise RuntimeError(tr("请检查专用私钥的权限和所有者"))
    _save(identity.with_suffix('.pub'), _output('ssh-keygen', '-y', '-P', '', '-f', identity))
    print(tr("通过已信任的管理 SSH 检查并安装独立网关…"), flush=True)
    public = _install(args.target, args.admin_port, ssh_port, port, identity)
    _save(known, f'[{host}]:{ssh_port} {public}\n')
    print(tr("网关服务已启动，检查 TCP {ssh_port} 和转发授权…", ssh_port=ssh_port), flush=True)
    _check(host, ssh_port, port, identity, known)
    _save(launcher, script, 0o700)
    suffix = f' --name {args.name}' if args.name else ''
    print(tr("验证通过：临时隧道已关闭。运行 deskhelm，输入 3 启用并配对，或用 deskhelm relay{suffix} 单独连接。", suffix=suffix))


def main(argv):
    parser = argparse.ArgumentParser(prog='deskhelm relay setup', description=tr("从工作站部署并验证独立 OpenSSH 网关"))
    parser.add_argument('target', metavar='USER@IPv4')
    parser.add_argument('--admin-port', type=int, default=22, help=tr("管理 SSH 端口（22）"))
    parser.add_argument('--ssh-port', type=int, default=28767, help=tr("专用 SSH 端口（28767）"))
    parser.add_argument('--port', type=int, default=28768, help=tr("公网 HTTPS 端口（28768）"))
    parser.add_argument('--name', help=tr("另存为独立网关，不改变默认连接"))
    args = parser.parse_args(argv)
    try:
        _setup(args)
    except subprocess.SubprocessError:
        print(tr("部署失败，请检查上方提示、管理 SSH 主机信任和 sudo 权限。"), file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
        print(tr("部署检查失败：{error}", error=error), file=sys.stderr)
        print(tr("公网不通时请检查安全组和防火墙 TCP {ssh_port}/{port}，修复后重跑。", ssh_port=args.ssh_port, port=args.port), file=sys.stderr)
        return 1
    return 0


def _seed(identity: Path) -> bytes:
    """The private seed of an unencrypted Ed25519 key that ssh-keygen wrote."""
    lines = identity.read_text().split()
    data = base64.b64decode(''.join(lines[4:-4]))
    marker = b'\0\0\0\x0bssh-ed25519\0\0\0 '
    head, first, rest = data.partition(marker)
    public, private = rest[:32], rest[32:].partition(marker)[2]
    if (not head.startswith(b'openssh-key-v1\0\0\0\0\x04none') or not first or private[:32] != public
            or private[32:36] != b'\0\0\0@' or private[68:100] != public):
        raise RuntimeError(tr("无法读取新生成的密钥"))
    return private[36:68]


def _invite(args):
    user, _, ip = args.target.partition('@')
    if not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_-]*', user) or not RELAY_NAME.fullmatch(args.name):
        raise ValueError(tr("需要 USER@公网IPv4，名称须为 1–40 位字母、数字、下划线或短横线"))
    host = normalize_public_host(ip)
    ssh_port, port = normalize_public_port(args.ssh_port), normalize_public_port(args.port)
    if not 1 <= args.admin_port <= 65535 or len({args.admin_port, ssh_port, port}) != 3:
        raise ValueError(tr("管理 SSH、网关 SSH 和公网路由需要三个不同的有效端口"))
    with TemporaryDirectory() as scratch:
        identity, known = Path(scratch) / 'key', Path(scratch) / 'known_hosts'
        _output('ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'deskhelm', '-f', identity)
        authorized = _output(_FILES / 'authorized-key', str(port), identity.with_suffix('.pub'))
        ssh, prefix = _admin(args.target, args.admin_port)
        host_key = _host_key(ssh, args.target)
        print(tr("通过已信任的管理 SSH 为这份邀请授权一个端口…"), file=sys.stderr, flush=True)
        script = (_FILES / 'invite.sh').read_text()
        command = shlex.join([*prefix, '/bin/bash', '-c', script, 'deskhelm-invite', str(ssh_port), str(port), authorized])
        subprocess.run([*ssh, '-tt', '--', args.target, command], check=True, timeout=180, stdout=sys.stderr)
        known.write_text(f'[{host}]:{ssh_port} {host_key}\n')
        invitation = Invitation(host, ssh_port, port, _seed(identity),
                                base64.b64decode(host_key.split()[1])[-32:], args.name)
        try:
            _check(host, ssh_port, port, identity, known)
        except (OSError, RuntimeError, http.client.HTTPException) as error:
            print(tr("授权已添加，但公网检查未通过：{error}\n请放行 TCP {ssh_port} 和 {port}，邀请仍然有效。", error=error, ssh_port=ssh_port, port=port), file=sys.stderr)
    print(tr("把下面整段粘贴到 Windows 上 DeskHelm 的「连接」页。它等同于密码，只给一台电脑使用，不要公开。\n"), file=sys.stderr)
    print(invitation.encode())


def invite(argv):
    parser = argparse.ArgumentParser(prog='deskhelm relay invite', description=tr("在已有网关上为另一台电脑授权一个公网端口"))
    parser.add_argument('target', metavar='USER@IPv4')
    parser.add_argument('--port', type=int, required=True, help=tr("分配给这台电脑的公网 HTTPS 端口，不能与其他电脑共用"))
    parser.add_argument('--admin-port', type=int, default=22, help=tr("管理 SSH 端口（22）"))
    parser.add_argument('--ssh-port', type=int, default=28767, help=tr("专用 SSH 端口（28767）"))
    parser.add_argument('--name', default='gateway', help=tr("在对方电脑上显示的名称"))
    args = parser.parse_args(argv)
    try:
        _invite(args)
    except subprocess.SubprocessError:
        print(tr("未能授权，请检查上方提示、管理 SSH 主机信任和 sudo 权限。"), file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError) as error:
        print(tr("未能生成邀请：{error}", error=error), file=sys.stderr)
        return 1
    return 0
