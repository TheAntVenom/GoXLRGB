# Builds GoXLRGB.exe with the C# compiler that comes with Windows, so nothing has to be installed.
#   powershell -ExecutionPolicy Bypass -File window\build.ps1
param([string]$Out = "$PSScriptRoot\..\GoXLRGB.exe")
$ErrorActionPreference = "Stop"
$net = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$libraries = "PresentationFramework", "PresentationCore", "WindowsBase", "UIAutomationProvider", "UIAutomationTypes" | ForEach-Object { "/r:$net\WPF\$_.dll" }
# An open app can't be overwritten, but it can be renamed. It carries on until it's closed.
$old = [IO.Path]::ChangeExtension($Out, ".old.exe")
if (Test-Path $old) { Remove-Item $old -ErrorAction SilentlyContinue }
if ((Test-Path $Out) -and -not (Test-Path $old)) { Move-Item $Out $old }
$sources = Get-ChildItem "$PSScriptRoot\*.cs" | ForEach-Object FullName
& "$net\csc.exe" /nologo /target:winexe /platform:anycpu /optimize+ /warn:4 /codepage:65001 "/out:$Out" "/resource:$PSScriptRoot\Window.xaml,Window.xaml" "/resource:$PSScriptRoot\icon.ico,icon.ico" "/win32icon:$PSScriptRoot\icon.ico" `
    $libraries /r:System.Xaml.dll /r:System.Core.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll $sources
if ($LASTEXITCODE) { throw "The window didn't build" }
Remove-Item $old -ErrorAction SilentlyContinue
exit 0
