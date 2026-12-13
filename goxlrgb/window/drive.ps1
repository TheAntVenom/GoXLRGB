# Works the window like a person would, for test_window.py. It only ever touches the process it's given.
param([int]$Id, [string]$Pictures)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System; using System.Drawing; using System.Runtime.InteropServices;
public static class Shot {
  [StructLayout(LayoutKind.Sequential)] struct R { public int l, t, r, b; }
  [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr w, out R r);
  [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr w, IntPtr dc, int flags);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr w, int m, IntPtr a, IntPtr b);
  [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr w, int m, IntPtr a, IntPtr b);
  public static void SaveIcon(IntPtr w, int big, string path) {
    using (var b = Icon.FromHandle(SendMessage(w, 0x7F, (IntPtr)big, IntPtr.Zero)).ToBitmap()) b.Save(path);
  }
  public static void Save(IntPtr w, string path) {
    R r; GetWindowRect(w, out r);
    using (var b = new Bitmap(r.r - r.l, r.b - r.t)) { using (var g = Graphics.FromImage(b)) { var dc = g.GetHdc(); PrintWindow(w, dc, 2); g.ReleaseHdc(dc); } b.Save(path); }
  }
}
'@
$A = [System.Windows.Automation.AutomationElement]
$root = $null
for ($i = 0; $i -lt 100 -and -not $root; $i++) {
    Start-Sleep -Milliseconds 100
    $root = $A::RootElement.FindFirst("Children", (New-Object System.Windows.Automation.PropertyCondition($A::ProcessIdProperty, $Id)))
}
$handle = [IntPtr]$root.Current.NativeWindowHandle
function Find-Part($name) {
    for ($i = 0; $i -lt 50; $i++) {
        foreach ($property in $A::AutomationIdProperty, $A::NameProperty) {
            $found = $root.FindFirst("Descendants", (New-Object System.Windows.Automation.PropertyCondition($property, $name)))
            if ($found) { return $found }
        }
        Start-Sleep -Milliseconds 100
    }
    throw "Not found: $name"
}
function Get-Pattern($name, $type) { (Find-Part $name).GetCurrentPattern($type::Pattern) }
function Push-Part($name) { (Get-Pattern $name ([System.Windows.Automation.InvokePattern])).Invoke() }

# Commands come in on stdin, one per line, and each gets one line back.
while ($line = [Console]::In.ReadLine()) {
    $verb, $name, $value = $line.Split("|")
    try {
        $answer = "ok"
        switch ($verb) {
            "click" { Push-Part $name }
            "slide" { (Get-Pattern $name ([System.Windows.Automation.RangeValuePattern])).SetValue([double]$value) }
            "choose" { (Get-Pattern $name ([System.Windows.Automation.SelectionItemPattern])).Select() }
            "toggle" { (Get-Pattern $name ([System.Windows.Automation.TogglePattern])).Toggle() }
            "type" { (Get-Pattern $name ([System.Windows.Automation.ValuePattern])).SetValue($value) }
            "where" { $answer = [string](Find-Part $name).Current.BoundingRectangle }
            "status" { $answer = "[" + (Find-Part $name).Current.ItemStatus + "]" }
            "press" { [void][Shot]::PostMessage($handle, 0x8001, [IntPtr][int]$name, [IntPtr][int]$value) }
            "drag" { [void][Shot]::PostMessage($handle, 0x8002, [IntPtr][int]$name, [IntPtr][int]$value) }
            "read" { $answer = (Find-Part $name).Current.Name }
            "shows" { $answer = [string](-not (Find-Part $name).Current.IsOffscreen) }
            "enabled" { $answer = [string](Find-Part $name).Current.IsEnabled }
            "checked" { $answer = [string](Get-Pattern $name ([System.Windows.Automation.TogglePattern])).Current.ToggleState }
            "picture" { [Shot]::Save($handle, "$Pictures\$name.png") }
            "popup" {
                $type = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Window)
                $popup = $root.FindFirst("Children", $type)
                # The picture is only for looking at, and can't be taken while the popup is opening or closing.
                if ($popup) { try { [Shot]::Save([IntPtr]$popup.Current.NativeWindowHandle, "$Pictures\popup.png") } catch {} }
                $answer = [string][bool]$popup
            }
            "icons" { [Shot]::SaveIcon($handle, 0, "$Pictures\icon-title.png"); [Shot]::SaveIcon($handle, 1, "$Pictures\icon-taskbar.png") }
            "key" { [void][Shot]::PostMessage($handle, 0x100, [IntPtr][int]$name, [IntPtr]0) }
            "close" { $root.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close() }
        }
    } catch { $answer = "failed: $($_.Exception.Message)" }
    [Console]::Out.WriteLine($answer)
}
