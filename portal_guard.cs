using System;
using System.Diagnostics;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;

public static class PortalGuard
{
    private delegate bool WindowCallback(IntPtr hwnd, IntPtr parameter);
    [DllImport("user32.dll")] private static extern bool EnumWindows(WindowCallback callback, IntPtr parameter);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool IsWindow(IntPtr hwnd);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] private static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int length);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("user32.dll")] private static extern bool ShowWindowAsync(IntPtr hwnd, int command);
    [DllImport("user32.dll")] private static extern bool PostMessage(IntPtr hwnd, uint message, IntPtr wparam, IntPtr lparam);

    public static bool AllowedAddress(string value)
    {
        if (String.IsNullOrWhiteSpace(value)) return false;
        value = value.Trim();
        if (!value.Contains("://")) value = "http://" + value;
        Uri address;
        if (!Uri.TryCreate(value, UriKind.Absolute, out address)
            || (address.Scheme != "http" && address.Scheme != "https")
            || !address.IsDefaultPort || !String.IsNullOrEmpty(address.UserInfo)) return false;
        bool microsoftProbe = address.Host.Equals("www.msftconnecttest.com", StringComparison.OrdinalIgnoreCase)
            && address.AbsolutePath == "/redirect";
        bool campusLogin = address.Host == "172.16.8.22"
            && (address.AbsolutePath == "/" || address.AbsolutePath == "/0.htm");
        return microsoftProbe || campusLogin;
    }

    private static void Log(string path, string message)
    {
        try { File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + " " + message + Environment.NewLine, Encoding.UTF8); }
        catch { }
    }

    public static void Run(string logPath, int lifetimeSeconds = 30)
    {
        Log(logPath, "Detection-page guard started; no Windows network settings changed.");
        var clock = Stopwatch.StartNew();
        var reported = new HashSet<string>();
        bool handled = false;
        // Parent owns this process and stops it at most 10 seconds after
        // Internet success. Allow enough lifetime for slower authentication.
        while (clock.Elapsed.TotalSeconds < lifetimeSeconds)
        {
            EnumWindows(delegate(IntPtr hwnd, IntPtr unused)
            {
                try
                {
                    if (!IsWindowVisible(hwnd)) return true;
                    var title = new StringBuilder(1024);
                    GetWindowText(hwnd, title, title.Capacity);
                    uint pid;
                    GetWindowThreadProcessId(hwnd, out pid);
                    if (Process.GetProcessById((int)pid).ProcessName != "msedge") return true;
                    var window = AutomationElement.FromHandle(hwnd);
                    var tabs = window.FindAll(TreeScope.Descendants,
                        new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TabItem));
                    var edits = window.FindAll(TreeScope.Descendants,
                        new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit));
                    bool verified = false;
                    foreach (AutomationElement edit in edits)
                    {
                        object pattern;
                        if (edit.TryGetCurrentPattern(ValuePattern.Pattern, out pattern)
                            && AllowedAddress(((ValuePattern)pattern).Current.Value))
                        { verified = true; break; }
                    }
                    if (!verified)
                    {
                        if ((title.ToString().IndexOf("msftconnecttest.com", StringComparison.OrdinalIgnoreCase) >= 0 || title.ToString().IndexOf("上网登录页", StringComparison.Ordinal) >= 0)
                            && reported.Add(hwnd + ":address"))
                            Log(logPath, "Candidate login window; address not yet verified; PID=" + pid);
                        return true;
                    }
                    if (tabs.Count != 1)
                    {
                        foreach (AutomationElement tab in tabs)
                        {
                            object selection;
                            if (!tab.TryGetCurrentPattern(SelectionItemPattern.Pattern, out selection)
                                || !((SelectionItemPattern)selection).Current.IsSelected) continue;
                            var buttons = tab.FindAll(TreeScope.Descendants,
                                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button));
                            foreach (AutomationElement button in buttons)
                            {
                                string name = button.Current.Name;
                                object invoke;
                                if ((name.IndexOf("Close tab", StringComparison.OrdinalIgnoreCase) >= 0
                                    || name.IndexOf("\u5173\u95ed\u6807\u7b7e", StringComparison.Ordinal) >= 0)
                                    && button.TryGetCurrentPattern(InvokePattern.Pattern, out invoke))
                                {
                                    ((InvokePattern)invoke).Invoke();
                                    Log(logPath, "Verified detection page in multi-tab window; requested closing only selected detection tab; PID=" + pid);
                                    handled = true;
                                    return false;
                                }
                            }
                        }
                        if (reported.Add(hwnd + ":tabs"))
                            Log(logPath, "Verified address but safe tab close unavailable; left window untouched; tab count=" + tabs.Count);
                        return true;
                    }
                    // Hide only after verifying the address and single-tab window.
                    ShowWindowAsync(hwnd, 0);
                    bool sent = PostMessage(hwnd, 0x0010, IntPtr.Zero, IntPtr.Zero);
                    Log(logPath, "Verified single-tab detection page; hidden; close requested=" + sent + "; PID=" + pid);
                    Thread.Sleep(120);
                    if (IsWindow(hwnd))
                    {
                        // Restore visibility if closing failed or requires user input.
                        ShowWindowAsync(hwnd, 7);
                        Log(logPath, "Window still exists; restored minimized instead of leaving it hidden.");
                    }
                    else
                    {
                        Log(logPath, "Detection window closed.");
                        handled = true;
                        return false;
                    }
                }
                catch (Exception error)
                {
                    if (reported.Add(hwnd + ":" + error.GetType().Name))
                        Log(logPath, "Window inspection unavailable: " + error.GetType().Name);
                }
                return true;
            }, IntPtr.Zero);
            if (handled) break;
            // Scan promptly at startup, then reduce idle work on slower PCs.
            Thread.Sleep(clock.Elapsed.TotalSeconds < 2 ? 80 :
                         clock.Elapsed.TotalSeconds < 5 ? 150 : 250);
        }
        Log(logPath, "Detection-page guard ended.");
    }
}
