param(
    [Parameter(Mandatory)][ipaddress]$Address,
    [Parameter(Mandatory)][string]$Program,
    [switch]$Preview,
    [switch]$Remove
)
$ErrorActionPreference = 'Stop'
$rule = 'DeskHelm-Android-LAN-8767'
if (-not $Preview) { $existing = Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
if ($Remove) {
    if ($existing) { $existing | Remove-NetFirewallRule }
    exit 0
}
$ip = Get-NetIPAddress -IPAddress $Address.IPAddressToString -AddressFamily IPv4
if ($ip.PrefixLength -lt 8) { throw 'Invalid LAN prefix' }
$bytes = $Address.GetAddressBytes()
for ($i = 0; $i -lt 4; $i++) {
    $keep = [Math]::Max(0, [Math]::Min(8, [int]$ip.PrefixLength - 8 * $i))
    $bytes[$i] = $bytes[$i] -band (255 -shl (8 - $keep))
}
$subnet = "$([ipaddress]::new($bytes))/$($ip.PrefixLength)"
if ($Preview) { Write-Output "$($ip.InterfaceAlias) $subnet $Program"; exit 0 }
if ($existing) { $existing | Remove-NetFirewallRule }
New-NetFirewallRule -Name $rule -DisplayName 'DeskHelm Android LAN (HTTPS 8767)' -Direction Inbound -Action Allow -Program $Program -Protocol TCP -LocalPort 8767 -LocalAddress $Address.IPAddressToString -RemoteAddress $subnet -InterfaceAlias $ip.InterfaceAlias -Profile Any -EdgeTraversalPolicy Block | Out-Null
