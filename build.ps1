param([string]$Bin=$env:EPLAN_BIN)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!$Bin) {
    $Bin = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*','HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*' -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match '^EPLAN (Pro Panel|Electric P8) 2025$' -and $_.InstallLocation } |
        ForEach-Object { $_.InstallLocation -replace '\\(Pro Panel|Electric P8)\\','\Platform\' } |
        ForEach-Object { Join-Path $_ 'Bin' } | Where-Object {Test-Path "$_\EPLAN.exe"} | Select-Object -First 1
}
if (!$Bin -or !(Test-Path "$Bin\Eplan.EplApi.RemoteClientu.dll") -or (Get-Item "$Bin\Eplan.exe").VersionInfo.ProductVersion -notlike '*2025*') {
    throw 'Set -Bin to EPLAN Platform 2025 Bin'
}
$Bin = (Resolve-Path -LiteralPath $Bin).Path
$out = 'local\bin'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$common = @('/nologo','/platform:x64','/optimize+','/codepage:65001','/r:System.Web.Extensions.dll')
foreach ($lib in 'Eplan.EplApi.RemoteClientu','Eplan.EplApi.Remotingu','Google.Protobuf','Grpc.Core.Api','Grpc.Core','grpc_csharp_ext.x64','System.Runtime.CompilerServices.Unsafe','System.Memory','System.Buffers','System.Numerics.Vectors','System.Threading.Tasks.Extensions') {
    $file = @("$Bin\$lib.dll", "$env:ProgramFiles\EPLAN\Common\IdentityClient\$lib.dll") | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (!$file) {throw "Cannot locate $lib.dll"}
    Copy-Item -LiteralPath $file -Destination $out -Force
}
$rules = Get-ChildItem "$out\System.*.dll" | ForEach-Object {
    $id = [Reflection.AssemblyName]::GetAssemblyName($_.FullName)
    $token = [BitConverter]::ToString($id.GetPublicKeyToken()).Replace('-','').ToLowerInvariant()
    '<dependentAssembly><assemblyIdentity name="{0}" publicKeyToken="{1}" culture="neutral"/><bindingRedirect oldVersion="0.0.0.0-{2}" newVersion="{2}"/></dependentAssembly>' -f $id.Name,$token,$id.Version
}
'<configuration><runtime><assemblyBinding xmlns="urn:schemas-microsoft-com:asm.v1">' + ($rules -join '') + '</assemblyBinding></runtime></configuration>' | Set-Content "$out\Remote.exe.config" -Encoding UTF8
& $csc @common "/out:$out\Remote.exe" "/r:$out\Eplan.EplApi.RemoteClientu.dll" "/r:$out\Eplan.EplApi.Remotingu.dll" "/r:$out\Grpc.Core.Api.dll" src\Remote.cs
if ($LASTEXITCODE) { throw 'Remote build failed' }
$refs = 'Base','AF','DataModel','HEServices','Gui' | ForEach-Object { "/r:$Bin\Eplan.EplApi.$($_)u.dll" }
& $csc @common @refs /target:library "/out:$out\Drawing.dll" src\Drawing.cs
if ($LASTEXITCODE) { throw 'Drawing build failed' }
[IO.File]::WriteAllText("$PSScriptRoot\local\bin\platform.txt",$Bin)
Write-Host "Built for $Bin"
