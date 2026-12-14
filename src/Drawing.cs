using System;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using Eplan.EplApi.Base;
using Eplan.EplApi.DataModel;
using Eplan.EplApi.DataModel.MasterData;
using Eplan.EplApi.HEServices;
using Text = Eplan.EplApi.DataModel.Graphics.Text;

public class Item {
    public string symbol, tag, text, file;
    public int variant;
    public double x, y;
}
public class Request {
    public string op, scratch, template, project, library, query, page, output;
    public Item[] items;
    public bool apply;
}
public class Drawing {
    static bool Same(string a, string b) {
        return String.Equals(a, b, StringComparison.OrdinalIgnoreCase);
    }
    static object Info(Project p) {
        return new { path=p.ProjectLinkFilePath, pages=p.Pages.Length,
                     libraries=p.SymbolLibraries.Select(s=>s.Name).ToArray() };
    }
    static object ReadPage(Project p, Page pg) {
        var wires = new DMObjectsFinder(p).GetConnections(null)
            .Where(w=>w.Page!=null && Same(w.Page.Name,pg.Name)).ToArray();
        return new { page=pg.Name, placements=pg.AllPlacements.Length,
            functions=pg.Functions.Select(f=>new { tag=f.VisibleName, symbol=f.SymbolVariant==null ? null : f.SymbolVariant.SymbolName,
                x=f.Location.X, y=f.Location.Y }).ToArray(),
            connections=wires.Select(w=>new {
                from=(w.StartSymbolReference as Function)==null ? "" : ((Function)w.StartSymbolReference).VisibleName,
                to=(w.EndSymbolReference as Function)==null ? "" : ((Function)w.EndSymbolReference).VisibleName
            }).ToArray() };
    }
    static SymbolLibrary Library(Project p, string library) {
        return p.SymbolLibraries.Single(s=>Same(s.Name,library));
    }
    static object Dispatch(Request q) {
        var pm = new ProjectManager();
        if(q.op=="projects") return pm.OpenProjects.Select(Info).ToArray();
        if(q.op=="create") {
            if(!q.apply || !File.Exists(q.template) || !Same(Path.GetExtension(q.template),".zw9"))
                throw new Exception("Need apply and an existing .zw9 template");
            if(File.Exists(q.scratch) || Directory.Exists(Path.ChangeExtension(q.scratch,"edb")))
                throw new Exception("Scratch project already exists. Open it instead.");
            Directory.CreateDirectory(Path.GetDirectoryName(q.scratch));
            return Info(pm.CreateProject(q.scratch,q.template));
        }
        string path = String.IsNullOrEmpty(q.project) ? q.scratch : q.project;
        var p = pm.OpenProjects.SingleOrDefault(x=>Same(x.ProjectLinkFilePath,path));
        if(p==null && q.op=="open" && Same(path,q.scratch) && File.Exists(path))
            p=pm.OpenProject(path);
        if(p==null) throw new Exception("Project not open. Check projects and exact .elk path.");
        if(q.op=="open") return Info(p);
        if(q.op=="pages") return p.Pages.Select(pg=>pg.Name).ToArray();
        if(q.op=="inspect") return ReadPage(p,p.Pages.Single(pg=>Same(pg.Name,q.page)));
        if(q.op=="symbols") return Library(p,q.library).Symbols
            .Where(s=>s.Name.IndexOf(q.query??"",StringComparison.OrdinalIgnoreCase)>=0)
            .OrderBy(s=>s.Name.Length).Take(60)
            .Select(s=>new { name=s.Name, variants=s.Variants.Select(v=>new {
                index=v.VariantNr, pins=v.ConnectionPoints.Length }).ToArray() }).ToArray();
        if(!Same(p.ProjectLinkFilePath,q.scratch)) throw new Exception("Scratch only");
        if(q.op=="pdf") {
            if(File.Exists(q.output)) throw new Exception("Output already exists");
            var exporter = new Export();
            if(String.IsNullOrEmpty(q.page))
                exporter.PdfProject(p,"",q.output,Export.DegreeOfColor.Color,false,"",false);
            else {
                var chosen=p.Pages.Single(pg=>Same(pg.Name,q.page));
                exporter.PdfPages(new System.Collections.ArrayList { chosen },"",q.output,
                                  Export.DegreeOfColor.Color,false,"",false,"");
            }
            if(!File.Exists(q.output)) throw new Exception("Check PDF scheme and output folder");
            return q.output;
        }
        if(q.op!="draw") throw new Exception("Unknown command");
        if(q.items==null || q.items.Length<1 || q.items.Length>100) throw new Exception("Invalid item count");
        if(p.Pages.Any(pg=>Same(pg.Name,"/"+q.page)))
            throw new Exception("Page already exists");
        var tags = q.items.Where(a=>a.symbol!=null).Select(a=>a.tag).ToArray();
        if(p.Pages.Any(pg=>pg.Functions.Any(fn=>tags.Contains(fn.VisibleName,StringComparer.OrdinalIgnoreCase))))
            throw new Exception("Device tag already in use in the test project");
        var prepared=q.items.Select(a=>{
            if(a.symbol==null) return null;
            var sym=new Symbol();
            sym.Initialize(Library(p,q.library),a.symbol);
            var v=new SymbolVariant();
            v.Initialize(sym,a.variant);
            if(!v.IsValid) throw new Exception("Invalid symbol: "+a.symbol);
            return v;
        }).ToArray();
        if(!q.apply) return new { preview=true, project=path, page=q.page, items=q.items };
        var pgNew = new Page();
        using(var tx = new TransactionManager().CreateTransaction()) {
            var parts = new PagePropertyList();
            parts.PAGE_COUNTER = Int32.Parse(q.page);
            pgNew.Create(p,DocumentTypeManager.DocumentType.Circuit,parts);
            for(int i=0;i<q.items.Length;i++) {
                var a=q.items[i];
                var pt=new PointD(a.x,a.y);
                if(a.text!=null) {
                    var t=new Text();
                    t.Create(pgNew,a.text,3.5);
                    t.Location=pt;
                } else if(a.file!=null) {
                    new Insert().WindowMacro(a.file,a.variant,pgNew,pt,Insert.MoveKind.Absolute);
                } else {
                    var f=new Function();
                    f.Create(pgNew,prepared[i]);
                    f.Location=pt;
                    f.VisibleName=a.tag;
                }
            }
            if(!Same(pgNew.Name,"/"+q.page)) throw new Exception("Unexpected EPLAN page name");
            tx.Commit();
        }
        new Generate().Connections(p,true);
        return ReadPage(p,pgNew);
    }
    public static string Run(string request) {
        var json = new JavaScriptSerializer();
        using (var step = new LockingStep()) {
            return json.Serialize(Dispatch(json.Deserialize<Request>(request)));
        }
    }
}
