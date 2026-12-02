using System;
using System.IO;

public static class PortalGuardEntry
{
    [MTAThread]
    public static int Main(string[] args)
    {
        if (args.Length == 1 && args[0] == "--validate")
        {
            string[] allowed = { "http://www.msftconnecttest.com/redirect", "www.msftconnecttest.com/redirect", "http://172.16.8.22/", "172.16.8.22", "http://172.16.8.22/0.htm" };
            string[] rejected = { "http://www.msftconnecttest.com.evil/redirect", "http://example.com/redirect",
                "http://www.msftconnecttest.com:8080/redirect", "http://www.msftconnecttest.com/other",
                "http://user@www.msftconnecttest.com/redirect", "http://172.16.8.22.evil/", "http://172.16.8.22:801/", "http://172.16.8.22/3.htm", "http://user@172.16.8.22/" };
            foreach (string address in allowed) if (!PortalGuard.AllowedAddress(address)) return 2;
            foreach (string address in rejected) if (PortalGuard.AllowedAddress(address)) return 3;
            return 0;
        }
        if (args.Length < 1 || args.Length > 2) return 4;
        int lifetime = 30;
        if (args.Length == 2 && (!Int32.TryParse(args[1], out lifetime) || lifetime < 5 || lifetime > 90)) return 4;
        try { PortalGuard.Run(args[0], lifetime); return 0; }
        catch (Exception error)
        {
            try { File.AppendAllText(args[0], "Guard failure: " + error.GetType().Name + Environment.NewLine); }
            catch { }
            return 1;
        }
    }
}
