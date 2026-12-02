using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("CampusNet Setup")]
[assembly: AssemblyProduct("CampusNet")]
[assembly: AssemblyFileVersion("1.0.0.0")]

internal static class Setup
{
    private const string RegistryPath = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\SZCUCampusNet";

    [STAThread]
    private static int Main(string[] args)
    {
        bool test = args.Length == 2 && args[0] == "--smoke-test";
        string destination = test ? Path.GetFullPath(args[1]) : Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "SZCUCampusNet");
        string shortcut = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "CampusNet.lnk");
        if (!test && MessageBox.Show("将 CampusNet 安装到当前 Windows 帐户？\n\n" + destination,
                "CampusNet 安装", MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK)
            return 0;

        string staging = destination + ".setup-" + Guid.NewGuid().ToString("N");
        bool installed = false, shortcutCreated = false, registered = false;
        try
        {
            if (Directory.Exists(destination) || File.Exists(destination))
                throw new InvalidOperationException("安装目录已存在，请先卸载旧版。");
            if (!test)
                using (RegistryKey key = Registry.CurrentUser.OpenSubKey(RegistryPath))
                    if (key != null || File.Exists(shortcut))
                        throw new InvalidOperationException("已存在 CampusNet 的桌面应用记录，请先卸载旧版。");

            Directory.CreateDirectory(staging);
            using (Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
            using (var archive = new ZipArchive(payload, ZipArchiveMode.Read))
                archive.ExtractToDirectory(staging);

            string app = Path.Combine(staging, "CampusNet");
            string executable = Path.Combine(destination, "CampusNet.exe");
            if (!File.Exists(Path.Combine(app, "CampusNet.exe")))
                throw new InvalidDataException("安装包中缺少 CampusNet.exe。");
            using (Stream script = Assembly.GetExecutingAssembly().GetManifestResourceStream("uninstall.ps1"))
            using (Stream output = File.Create(Path.Combine(app, "Uninstall.ps1")))
                script.CopyTo(output);
            string[] files = Directory.GetFiles(app, "*", SearchOption.AllDirectories);
            for (int i = 0; i < files.Length; i++)
                files[i] = files[i].Substring(app.Length + 1);
            File.WriteAllLines(Path.Combine(app, "installed-files.txt"), files);
            Directory.Move(app, destination);
            installed = true;
            if (test) return 0;

            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
            dynamic link = shell.CreateShortcut(shortcut);
            link.TargetPath = executable;
            link.WorkingDirectory = destination;
            link.Save();
            shortcutCreated = true;
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(RegistryPath))
            {
                registered = true;
                key.SetValue("DisplayName", "CampusNet 校园网自动联网");
                key.SetValue("DisplayVersion", "1.0.0");
                key.SetValue("InstallLocation", destination);
                key.SetValue("DisplayIcon", executable);
                string powershell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
                key.SetValue("UninstallString", Quote(powershell) + " -NoProfile -ExecutionPolicy Bypass -File " +
                    Quote(Path.Combine(destination, "Uninstall.ps1")));
                key.SetValue("NoModify", 1);
                key.SetValue("NoRepair", 1);
            }
            if (MessageBox.Show("安装完成。现在打开 CampusNet？", "CampusNet 安装",
                    MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes)
                Process.Start(new ProcessStartInfo(executable) { WorkingDirectory = destination });
            return 0;
        }
        catch (Exception error)
        {
            if (registered) Registry.CurrentUser.DeleteSubKeyTree(RegistryPath, false);
            if (shortcutCreated) File.Delete(shortcut);
            if (installed) Directory.Delete(destination, true);
            if (!test) MessageBox.Show(error.Message, "CampusNet 安装未完成", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        finally
        {
            if (Directory.Exists(staging)) Directory.Delete(staging, true);
        }
    }

    private static string Quote(string value) { return "\"" + value + "\""; }
}
