# 輸出 Inno Setup ISCC.exe 完整路徑（stdout 一行），找不到則 exit 1
$roots = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
$props = Get-ItemProperty $roots -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -like 'Inno Setup 7*' -and $_.InstallLocation }
$first = $props | Select-Object -First 1
if (-not $first) { exit 1 }
$dir = $first.InstallLocation.TrimEnd('\', '/')
$iscc = Join-Path $dir 'ISCC.exe'
if (-not (Test-Path -LiteralPath $iscc)) { exit 1 }
Write-Output $iscc
exit 0
