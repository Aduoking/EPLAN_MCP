using System;
using System.IO;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using Eplan.EplApi.RemoteClient;

class Remote {
    static int Main(string[] args) {
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        try {
            var c = new EplanRemoteClient();
            if (args.Length == 0) {
                var instances = new List<EplanServerData>();
                c.GetActiveEplanServersOnLocalMachine(out instances);
                var found = new List<object>();
                foreach (var s in instances)
                    found.Add(new { pid=s.EplanProcessID, port=s.ServerPort, version=s.EplanVersion, variant=s.EplanVariant });
                Console.WriteLine(new JavaScriptSerializer().Serialize(found));
                return 0;
            }
            c.Connect(args[0],args[1],TimeSpan.FromSeconds(5));
            if (!c.Connected || !c.Ping())
                throw new Exception("EPLAN did not respond to Ping");
            try {
                c.SynchronousMode = true;
                if (args.Length == 3 && !c.ExecuteAction("ExecuteScript /ScriptFile:\"" + Path.GetFullPath(args[2]) + "\""))
                    throw new Exception("ExecuteScript failed");
                Console.WriteLine("OK");
            } finally { c.Disconnect(); }
            return 0;
        } catch (Exception ex) { Console.Error.WriteLine(ex.ToString()); return 1; }
    }
}
