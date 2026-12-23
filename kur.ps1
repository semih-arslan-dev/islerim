# Islerim'i bu kullanici icin kurar; guncellemek icin de ayni dosya calistirilir. Kayitlara dokunmaz.
$ErrorActionPreference = 'Stop'
$ad = [string][char]0x130 + [char]0x15F + 'lerim'
$hedef = Join-Path $env:LOCALAPPDATA 'Programs\Islerim'
$exe = Join-Path $hedef 'Islerim.exe'
function Test-Acik { [bool](Get-Process Islerim -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe }) }
$yeni = Join-Path $hedef 'Islerim.yeni.exe'
New-Item -ItemType Directory -Force $hedef | Out-Null
$ac = $true
if (Test-Acik) {
    Copy-Item (Join-Path $PSScriptRoot 'Islerim.exe') "$yeni.kopya" -Force
    Move-Item -LiteralPath "$yeni.kopya" $yeni -Force
    Write-Output 'Islerim su an acik. Uygulamadaki Guncelle dugmesine basin ya da pencereyi kapatin; guncelleme kendiliginden yapilir. Bekleniyor...'
    while (Test-Acik) { Start-Sleep -Seconds 1 }
    Start-Sleep -Seconds 4
    # Guncelle dugmesi kullanildiysa uygulama dosyayi kendisi yerine koymustur
    if (Test-Path -LiteralPath $yeni) { Move-Item -LiteralPath $yeni $exe -Force } else { $ac = $false }
} else {
    Copy-Item (Join-Path $PSScriptRoot 'Islerim.exe') $exe -Force
    Remove-Item -LiteralPath $yeni -Force -ErrorAction SilentlyContinue
}
$sh = New-Object -ComObject WScript.Shell
foreach ($k in 'Desktop', 'Programs') {
    # WScript.Shell dosya adindaki Turkce harfi bozabilir: once ASCII adla kaydet, sonra adlandir
    $klasor = [Environment]::GetFolderPath($k)
    $gecici = Join-Path $klasor 'Islerim-yeni.lnk'
    $l = $sh.CreateShortcut($gecici)
    $l.TargetPath = $exe; $l.WorkingDirectory = $hedef; $l.IconLocation = "$exe,0"
    $l.Description = 'Haftalik ve aylik is raporu'
    $l.Save()
    Move-Item -LiteralPath $gecici (Join-Path $klasor "$ad.lnk") -Force
}
Write-Output "KURULDU: $exe"
if ($ac) { Start-Process explorer.exe "`"$(Join-Path ([Environment]::GetFolderPath('Desktop')) "$ad.lnk")`"" }
